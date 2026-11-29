/*
 * Stand-ins for the kernel headers that itl80211/openbsd/net80211/ieee80211_sae.c and the BearSSL files include,
 * so that those production files build unchanged on the build machine (tests/test_sae_ported.py).
 * The constants are checked against the real headers by the test.
 */
#ifndef SAE_PORTED_SHIM_H
#define SAE_PORTED_SHIM_H

#include <sys/types.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <CommonCrypto/CommonHMAC.h>
#include <libkern/OSByteOrder.h>

#define IEEE80211_ADDR_LEN			6
#define IEEE80211_PMK_LEN			32
#define IEEE80211_PMKID_LEN			16
#define IEEE80211_SAE_MAX_ECC_PRIME_LEN		32
#define IEEE80211_SAE_COMMIT_MIN_LEN		(2 + (3 * IEEE80211_SAE_MAX_ECC_PRIME_LEN))
#define IEEE80211_STATUS_SUCCESS		0
#define IEEE80211_STATUS_UNSPECIFIED		1
#define IEEE80211_STATUS_BAD_FC_GROUP		77
#define SHA256_DIGEST_LENGTH			32
#ifndef NBBY
#define NBBY					8
#endif
#ifndef MIN
#define MIN(a, b)	((a) < (b) ? (a) : (b))
#define MAX(a, b)	((a) > (b) ? (a) : (b))
#endif
#define htole16(x)	OSSwapHostToLittleInt16(x)
#define DPRINTF(x)	do { } while (0)
#define LE_READ_2(p)	((u_int16_t)(((const u_int8_t *)(p))[0] | (((const u_int8_t *)(p))[1] << 8)))

#define SHA1_DIGEST_LENGTH			20
#define EAPOL_KEY_NONCE_LEN			32
#ifndef __packed
#define __packed	__attribute__((__packed__))
#endif
typedef CCHmacContext HMAC_SHA1_CTX;
static inline void HMAC_SHA1_Init(HMAC_SHA1_CTX *c, const u_int8_t *k, u_int n) { CCHmacInit(c, kCCHmacAlgSHA1, k, n); }
static inline void HMAC_SHA1_Update(HMAC_SHA1_CTX *c, const u_int8_t *d, u_int n) { CCHmacUpdate(c, d, n); }
static inline void HMAC_SHA1_Final(u_int8_t *o, HMAC_SHA1_CTX *c) { CCHmacFinal(c, o); }

typedef CCHmacContext HMAC_SHA256_CTX;
static inline void HMAC_SHA256_Init(HMAC_SHA256_CTX *c, const u_int8_t *k, u_int n) { CCHmacInit(c, kCCHmacAlgSHA256, k, n); }
static inline void HMAC_SHA256_Update(HMAC_SHA256_CTX *c, const u_int8_t *d, u_int n) { CCHmacUpdate(c, d, n); }
static inline void HMAC_SHA256_Final(u_int8_t *o, HMAC_SHA256_CTX *c) { CCHmacFinal(c, o); }

#define _KASSERT(exp)	do { if (!(exp)) abort(); } while (0)

static inline void
explicit_bzero(void *p, size_t n)
{
	volatile unsigned char *v = (volatile unsigned char *)p;

	while (n--)
		*v++ = 0;
}
/* timingsafe_bcmp and arc4random_buf come from the system's <string.h> and <stdlib.h>. */

void	ieee80211_kdf(const u_int8_t *, size_t, const u_int8_t *, size_t, const u_int8_t *, size_t, u_int8_t *, size_t);

int	ieee80211_sae_derive_password_elem(uint8_t *, const uint8_t *, const uint8_t *, const uint8_t *);
int	ieee80211_sae_password_to_pt(uint8_t *, const uint8_t *, size_t, const uint8_t *, size_t);
int	ieee80211_sae_derive_commit_elem(uint8_t *, uint8_t *, uint8_t *, uint8_t *, const uint8_t *);
uint16_t ieee80211_sae_verify_commit_elem(const uint8_t **, const uint8_t **, const uint8_t **, const uint8_t *, size_t,
	    const unsigned char *, const unsigned char *, const unsigned char *);
uint16_t ieee80211_sae_derive_shared_secret(uint8_t *, const uint8_t *, const uint8_t *, const uint8_t *, const uint8_t *,
	    const uint8_t *);
int	ieee80211_sae_derive_secret_keys(uint8_t *, uint8_t *, uint8_t *, const uint8_t *, const uint8_t *, const uint8_t *);
int	ieee80211_sae_verify_confirm(const uint8_t *, size_t, const uint8_t *, const uint8_t *, const uint8_t *, const uint8_t *,
	    const uint8_t *, const uint8_t *, const uint8_t *);

#endif
