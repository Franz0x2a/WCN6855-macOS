/*
 * SAE (Simultaneous Authentication of Equals), the WPA3-Personal login, for group 19 (NIST P-256).
 * IEEE 802.11-2020 12.4; checked against the test vector of Annex J.10 (tests/test_sae.py).
 *
 * Copyright (c) 2026 Marc051297
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "sae.h"
#include "sae_p256.h"

#ifdef SAE_HOST
#include <CommonCrypto/CommonHMAC.h>
#include <stdlib.h>
#include <string.h>

typedef CCHmacContext sae_hmac_ctx;
#define sae_hmac_init(c, k, n)		CCHmacInit((c), kCCHmacAlgSHA256, (k), (n))
#define sae_hmac_update(c, d, n)	CCHmacUpdate((c), (d), (n))
#define sae_hmac_final(o, c)		CCHmacFinal((c), (o))
#define sae_random(b, n)		arc4random_buf((b), (n))
#else
#include <sys/param.h>
#include <sys/systm.h>
#include <sys/_arc4random.h>
#include <crypto/md5.h>
#include <crypto/sha1.h>
#include <crypto/sha2.h>
#include <crypto/hmac.h>

typedef HMAC_SHA256_CTX sae_hmac_ctx;
#define sae_hmac_init(c, k, n)		HMAC_SHA256_Init((c), (const u_int8_t *)(k), (u_int)(n))
#define sae_hmac_update(c, d, n)	HMAC_SHA256_Update((c), (const u_int8_t *)(d), (u_int)(n))
#define sae_hmac_final(o, c)		HMAC_SHA256_Final((o), (c))
#define sae_random(b, n)		arc4random_buf((b), (n))
#endif

#define SAE_HP_ROUNDS		40		/* k of 12.4.4.2.2 */
#define SAE_EID_EXTENSION	255
#define SAE_EID_EXT_AC_TOKEN	93		/* anti-clogging token container */

/* Erase without the compiler being allowed to drop the write. */
static void
sae_wipe(void *p, size_t n)
{
	volatile uint8_t *v = (volatile uint8_t *)p;

	while (n--)
		*v++ = 0;
}

/* All-ones mask when the two strings are equal; the time does not depend on where they differ. */
static uint32_t
sae_equal(const uint8_t *a, const uint8_t *b, size_t n)
{
	uint32_t d = 0;
	size_t i;

	for (i = 0; i < n; i++)
		d |= (uint32_t)(a[i] ^ b[i]);
	return (uint32_t)0 - (uint32_t)(((d - 1) >> 31) & 1);
}

/* r = mask ? a : b, byte by byte */
static void
sae_select(uint8_t *r, uint32_t mask, const uint8_t *a, const uint8_t *b, size_t n)
{
	uint8_t m = (uint8_t)mask;
	size_t i;

	for (i = 0; i < n; i++)
		r[i] = (uint8_t)((a[i] & m) | (b[i] & (uint8_t)~m));
}

static int
sae_addr_less(const uint8_t a[6], const uint8_t b[6])
{
	int i;

	for (i = 0; i < 6; i++) {
		if (a[i] != b[i])
			return a[i] < b[i];
	}
	return 0;
}

/* MAX(addr1, addr2) || MIN(addr1, addr2): the addresses are public */
static void
sae_addr_pair(uint8_t out[12], const uint8_t addr1[6], const uint8_t addr2[6])
{
	const uint8_t *hi = sae_addr_less(addr1, addr2) ? addr2 : addr1;
	const uint8_t *lo = sae_addr_less(addr1, addr2) ? addr1 : addr2;
	int i;

	for (i = 0; i < 6; i++) {
		out[i] = hi[i];
		out[6 + i] = lo[i];
	}
}

static void
sae_hmac2(uint8_t out[32], const uint8_t *key, size_t key_len, const uint8_t *a, size_t a_len,
    const uint8_t *b, size_t b_len)
{
	sae_hmac_ctx ctx;

	sae_hmac_init(&ctx, key, key_len);
	if (a_len)
		sae_hmac_update(&ctx, a, a_len);
	if (b_len)
		sae_hmac_update(&ctx, b, b_len);
	sae_hmac_final(out, &ctx);
	sae_wipe(&ctx, sizeof(ctx));
}

/* KDF-Hash-Length of 12.7.1.6.2 with HMAC-SHA-256; bits is 256 or 512. */
static void
sae_kdf(uint8_t *out, size_t bits, const uint8_t key[32], const char *label, size_t label_len,
    const uint8_t *context, size_t context_len)
{
	uint8_t len_le[2], iter_le[2];
	uint16_t i;

	len_le[0] = (uint8_t)(bits & 0xff);
	len_le[1] = (uint8_t)(bits >> 8);
	for (i = 1; (size_t)(i - 1) * 256 < bits; i++) {
		sae_hmac_ctx ctx;

		iter_le[0] = (uint8_t)(i & 0xff);
		iter_le[1] = (uint8_t)(i >> 8);
		sae_hmac_init(&ctx, key, 32);
		sae_hmac_update(&ctx, iter_le, 2);
		sae_hmac_update(&ctx, label, label_len);
		sae_hmac_update(&ctx, context, context_len);
		sae_hmac_update(&ctx, len_le, 2);
		sae_hmac_final(out + (size_t)(i - 1) * 32, &ctx);
		sae_wipe(&ctx, sizeof(ctx));
	}
}

static const uint8_t sae_prime[32] = {
	0xff, 0xff, 0xff, 0xff, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
	0x00, 0x00, 0x00, 0x00, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff, 0xff
};

int
sae_pwe_hunt_and_peck(uint8_t pwe[SAE_ELEMENT_LEN], const uint8_t addr1[6], const uint8_t addr2[6],
    const uint8_t *password, size_t password_len)
{
	static const char label[] = "SAE Hunting and Pecking";
	uint8_t key[12], dummy[SAE_MAX_PASSWORD_LEN], base[SAE_MAX_PASSWORD_LEN];
	uint8_t seed[32], value[32], y[32], x_found[32], y_found[32];
	uint32_t found = 0, seed_odd = 0;
	unsigned int counter;

	if (password == NULL || password_len == 0 || password_len > SAE_MAX_PASSWORD_LEN)
		return SAE_ERR_ARG;
	sae_addr_pair(key, addr1, addr2);
	sae_random(dummy, password_len);
	sae_wipe(x_found, sizeof(x_found));
	sae_wipe(y_found, sizeof(y_found));

	/*
	 * Every round does the same work whether or not the element has been found: once it has, the rounds go on
	 * with an unrelated value in place of the password and their results are discarded.
	 */
	for (counter = 1; counter <= SAE_HP_ROUNDS || (!found && counter < 256); counter++) {
		uint8_t c = (uint8_t)counter;
		uint32_t square, take;
		sae_hmac_ctx ctx;

		sae_select(base, found, dummy, password, password_len);
		sae_hmac_init(&ctx, key, sizeof(key));
		sae_hmac_update(&ctx, base, password_len);
		sae_hmac_update(&ctx, &c, 1);
		sae_hmac_final(seed, &ctx);
		sae_wipe(&ctx, sizeof(ctx));
		sae_kdf(value, 256, seed, label, sizeof(label) - 1, sae_prime, sizeof(sae_prime));
		square = sae_ec_solve_y(y, value);
		take = square & ~found;
		sae_select(x_found, take, value, x_found, 32);
		sae_select(y_found, take, y, y_found, 32);
		seed_odd = (take & (uint32_t)(seed[31] & 1)) | (~take & seed_odd);
		found |= square;
	}
	if (found) {
		/* the parity of y follows the parity of the seed that produced x */
		sae_ec_negate_y_if(y_found, (uint32_t)((y_found[31] ^ seed_odd) & 1));
		sae_select(pwe, 0xffffffffu, x_found, x_found, 32);
		sae_select(pwe + 32, 0xffffffffu, y_found, y_found, 32);
	}
	sae_wipe(dummy, sizeof(dummy));
	sae_wipe(base, sizeof(base));
	sae_wipe(seed, sizeof(seed));
	sae_wipe(value, sizeof(value));
	sae_wipe(y, sizeof(y));
	sae_wipe(x_found, sizeof(x_found));
	sae_wipe(y_found, sizeof(y_found));
	if (!found)
		return SAE_ERR_VALUE;
	return sae_ec_point_valid(pwe) ? SAE_OK : SAE_ERR_VALUE;
}

/* HKDF-Expand (RFC 5869) with HMAC-SHA-256 to 48 bytes */
static void
sae_hkdf_expand48(uint8_t out[48], const uint8_t prk[32], const char *info, size_t info_len)
{
	uint8_t t1[32], t2[32], c;
	sae_hmac_ctx ctx;
	int i;

	c = 1;
	sae_hmac_init(&ctx, prk, 32);
	sae_hmac_update(&ctx, info, info_len);
	sae_hmac_update(&ctx, &c, 1);
	sae_hmac_final(t1, &ctx);
	c = 2;
	sae_hmac_init(&ctx, prk, 32);
	sae_hmac_update(&ctx, t1, 32);
	sae_hmac_update(&ctx, info, info_len);
	sae_hmac_update(&ctx, &c, 1);
	sae_hmac_final(t2, &ctx);
	for (i = 0; i < 32; i++)
		out[i] = t1[i];
	for (i = 0; i < 16; i++)
		out[32 + i] = t2[i];
	sae_wipe(&ctx, sizeof(ctx));
	sae_wipe(t1, sizeof(t1));
	sae_wipe(t2, sizeof(t2));
}

int
sae_pt_derive(uint8_t pt[SAE_ELEMENT_LEN], const uint8_t *ssid, size_t ssid_len,
    const uint8_t *password, size_t password_len, const uint8_t *identifier, size_t identifier_len)
{
	static const char info1[] = "SAE Hash to Element u1 P1";
	static const char info2[] = "SAE Hash to Element u2 P2";
	uint8_t seed[32], u[48], p1[64], p2[64];
	int ret;

	if (password == NULL || password_len == 0 || password_len > SAE_MAX_PASSWORD_LEN ||
	    ssid == NULL || ssid_len == 0 || ssid_len > 32 || (identifier == NULL && identifier_len != 0))
		return SAE_ERR_ARG;
	/* pwd-seed = HKDF-Extract(salt = ssid, password || identifier) */
	sae_hmac2(seed, ssid, ssid_len, password, password_len, identifier, identifier_len);
	sae_hkdf_expand48(u, seed, info1, sizeof(info1) - 1);
	sae_ec_sswu(p1, u);
	sae_hkdf_expand48(u, seed, info2, sizeof(info2) - 1);
	sae_ec_sswu(p2, u);
	ret = sae_ec_add(pt, p1, p2) == 0 ? SAE_OK : SAE_ERR_VALUE;
	sae_wipe(seed, sizeof(seed));
	sae_wipe(u, sizeof(u));
	sae_wipe(p1, sizeof(p1));
	sae_wipe(p2, sizeof(p2));
	return ret;
}

int
sae_pwe_from_pt(uint8_t pwe[SAE_ELEMENT_LEN], const uint8_t pt[SAE_ELEMENT_LEN],
    const uint8_t addr1[6], const uint8_t addr2[6])
{
	static const uint8_t zero[32] = { 0 };
	uint8_t pair[12], hash[32], val[32];

	sae_addr_pair(pair, addr1, addr2);
	sae_hmac2(hash, zero, sizeof(zero), pair, sizeof(pair), NULL, 0);
	sae_sc_from_hash(val, hash);
	return sae_ec_mul(pwe, val, pt) == 0 ? SAE_OK : SAE_ERR_VALUE;
}

void
sae_init(struct sae_ctx *sae, const uint8_t own_addr[6], const uint8_t peer_addr[6])
{
	int i;

	sae_wipe(sae, sizeof(*sae));
	for (i = 0; i < 6; i++) {
		sae->own_addr[i] = own_addr[i];
		sae->peer_addr[i] = peer_addr[i];
	}
}

int
sae_set_pwe(struct sae_ctx *sae, const uint8_t pwe[SAE_ELEMENT_LEN], int h2e)
{
	int i;

	if (!sae_ec_point_valid(pwe))
		return SAE_ERR_VALUE;
	for (i = 0; i < SAE_ELEMENT_LEN; i++)
		sae->pwe[i] = pwe[i];
	sae->h2e = h2e ? 1 : 0;
	sae->have_pwe = 1;
	sae->have_commit = sae->have_peer = sae->have_keys = 0;
	return SAE_OK;
}

int
sae_commit_set_private(struct sae_ctx *sae, const uint8_t rand[32], const uint8_t mask[32])
{
	uint8_t scalar[32], element[64];
	int i;

	if (!sae->have_pwe)
		return SAE_ERR_ARG;
	if (!sae_sc_valid(rand) || !sae_sc_valid(mask))
		return SAE_ERR_VALUE;
	sae_sc_add(scalar, rand, mask);
	if (!sae_sc_valid(scalar))
		return SAE_ERR_VALUE;
	/* element = inverse(mask * PWE) */
	if (sae_ec_mul(element, mask, sae->pwe) != 0 || sae_ec_neg(element, element) != 0) {
		sae_wipe(element, sizeof(element));
		return SAE_ERR_VALUE;
	}
	for (i = 0; i < 32; i++) {
		sae->rand[i] = rand[i];
		sae->own_scalar[i] = scalar[i];
	}
	for (i = 0; i < 64; i++)
		sae->own_element[i] = element[i];
	sae->have_commit = 1;
	sae->have_keys = 0;
	sae->send_confirm = 0;
	return SAE_OK;
}

int
sae_commit_generate(struct sae_ctx *sae)
{
	uint8_t rand[32], mask[32];
	int tries, ret = SAE_ERR_VALUE;

	if (!sae->have_pwe)
		return SAE_ERR_ARG;
	for (tries = 0; tries < 64 && ret != SAE_OK; tries++) {
		sae_random(rand, sizeof(rand));
		sae_random(mask, sizeof(mask));
		ret = sae_commit_set_private(sae, rand, mask);
	}
	sae_wipe(rand, sizeof(rand));
	sae_wipe(mask, sizeof(mask));
	return ret;
}

int
sae_commit_write(const struct sae_ctx *sae, uint8_t *buf, size_t max, const uint8_t *token, size_t token_len)
{
	size_t need = SAE_COMMIT_MIN_LEN, off = 0, i;

	if (!sae->have_commit || (token == NULL && token_len != 0) || token_len > SAE_MAX_TOKEN_LEN)
		return SAE_ERR_ARG;
	if (token_len)
		need += sae->h2e ? 3 + token_len : token_len;
	if (max < need)
		return SAE_ERR_ARG;
	buf[off++] = SAE_GROUP & 0xff;
	buf[off++] = SAE_GROUP >> 8;
	if (token_len && !sae->h2e) {
		for (i = 0; i < token_len; i++)
			buf[off++] = token[i];
	}
	for (i = 0; i < SAE_SCALAR_LEN; i++)
		buf[off++] = sae->own_scalar[i];
	for (i = 0; i < SAE_ELEMENT_LEN; i++)
		buf[off++] = sae->own_element[i];
	if (token_len && sae->h2e) {
		buf[off++] = SAE_EID_EXTENSION;
		buf[off++] = (uint8_t)(1 + token_len);
		buf[off++] = SAE_EID_EXT_AC_TOKEN;
		for (i = 0; i < token_len; i++)
			buf[off++] = token[i];
	}
	return (int)off;
}

int
sae_commit_parse(struct sae_ctx *sae, const uint8_t *body, size_t len)
{
	const uint8_t *scalar, *element;
	int i;

	if (!sae->have_commit)
		return SAE_ERR_ARG;
	if (body == NULL || len < 2)
		return SAE_ERR_FORMAT;
	if (body[0] != (SAE_GROUP & 0xff) || body[1] != (SAE_GROUP >> 8))
		return SAE_ERR_GROUP;
	if (len < SAE_COMMIT_MIN_LEN)
		return SAE_ERR_FORMAT;
	scalar = body + 2;
	element = scalar + SAE_SCALAR_LEN;
	if (!sae_sc_valid(scalar) || !sae_ec_point_valid(element))
		return SAE_ERR_VALUE;
	/* our own values coming back are a reflection, not a peer */
	if (sae_equal(scalar, sae->own_scalar, SAE_SCALAR_LEN) || sae_equal(element, sae->own_element, SAE_ELEMENT_LEN))
		return SAE_ERR_REFLECTION;
	for (i = 0; i < SAE_SCALAR_LEN; i++)
		sae->peer_scalar[i] = scalar[i];
	for (i = 0; i < SAE_ELEMENT_LEN; i++)
		sae->peer_element[i] = element[i];
	sae->have_peer = 1;
	sae->have_keys = 0;
	return SAE_OK;
}

int
sae_derive_keys(struct sae_ctx *sae)
{
	static const uint8_t zero[32] = { 0 };
	static const char label[] = "SAE KCK and PMK";
	uint8_t t[64], k[64], keyseed[32], val[32], keys[64];
	int i, ret = SAE_ERR_VALUE;

	if (!sae->have_commit || !sae->have_peer)
		return SAE_ERR_ARG;
	/* K = rand * (peer-scalar * PWE + peer-element); the identity at either step is a refusal */
	if (sae_ec_mul(t, sae->peer_scalar, sae->pwe) != 0)
		goto out;
	if (sae_ec_add(t, t, sae->peer_element) != 0)
		goto out;
	if (sae_ec_mul(k, sae->rand, t) != 0)
		goto out;
	sae_hmac2(keyseed, zero, sizeof(zero), k, 32, NULL, 0);
	sae_sc_add(val, sae->own_scalar, sae->peer_scalar);
	sae_kdf(keys, 512, keyseed, label, sizeof(label) - 1, val, sizeof(val));
	for (i = 0; i < 32; i++) {
		sae->kck[i] = keys[i];
		sae->pmk[i] = keys[32 + i];
	}
	for (i = 0; i < SAE_PMKID_LEN; i++)
		sae->pmkid[i] = val[i];
	sae->have_keys = 1;
	ret = SAE_OK;
out:
	sae_wipe(t, sizeof(t));
	sae_wipe(k, sizeof(k));
	sae_wipe(keyseed, sizeof(keyseed));
	sae_wipe(keys, sizeof(keys));
	return ret;
}

/* CN(KCK, send-confirm, scalar, element, scalar, element) of 12.4.5.5 and 12.4.5.6 */
static void
sae_confirm_value(uint8_t out[32], const uint8_t kck[32], const uint8_t sc[2], const uint8_t *scalar1,
    const uint8_t *element1, const uint8_t *scalar2, const uint8_t *element2)
{
	sae_hmac_ctx ctx;

	sae_hmac_init(&ctx, kck, SAE_KCK_LEN);
	sae_hmac_update(&ctx, sc, 2);
	sae_hmac_update(&ctx, scalar1, SAE_SCALAR_LEN);
	sae_hmac_update(&ctx, element1, SAE_ELEMENT_LEN);
	sae_hmac_update(&ctx, scalar2, SAE_SCALAR_LEN);
	sae_hmac_update(&ctx, element2, SAE_ELEMENT_LEN);
	sae_hmac_final(out, &ctx);
	sae_wipe(&ctx, sizeof(ctx));
}

int
sae_confirm_write(struct sae_ctx *sae, uint8_t *buf, size_t max)
{
	if (!sae->have_keys || max < SAE_CONFIRM_LEN)
		return SAE_ERR_ARG;
	if (sae->send_confirm < 0xffff)
		sae->send_confirm++;
	buf[0] = (uint8_t)(sae->send_confirm & 0xff);
	buf[1] = (uint8_t)(sae->send_confirm >> 8);
	sae_confirm_value(buf + 2, sae->kck, buf, sae->own_scalar, sae->own_element, sae->peer_scalar,
	    sae->peer_element);
	return SAE_CONFIRM_LEN;
}

int
sae_confirm_verify(const struct sae_ctx *sae, const uint8_t *body, size_t len)
{
	uint8_t expect[32];
	uint32_t same;

	if (!sae->have_keys)
		return SAE_ERR_ARG;
	if (body == NULL || len < SAE_CONFIRM_LEN)
		return SAE_ERR_FORMAT;
	sae_confirm_value(expect, sae->kck, body, sae->peer_scalar, sae->peer_element, sae->own_scalar,
	    sae->own_element);
	same = sae_equal(expect, body + 2, 32);
	sae_wipe(expect, sizeof(expect));
	return same ? SAE_OK : SAE_ERR_CONFIRM;
}

void
sae_clear(struct sae_ctx *sae)
{
	sae_wipe(sae, sizeof(*sae));
}
