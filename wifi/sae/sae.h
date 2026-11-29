/*
 * SAE (Simultaneous Authentication of Equals), the WPA3-Personal login, for group 19 (NIST P-256).
 * IEEE 802.11-2020 12.4. This file is the protocol core only: deriving the password element, building and
 * checking the commit and confirm messages, and deriving the keys. It knows nothing about frames beyond the
 * message bodies, so it builds and is tested on the build machine as well as in the kext.
 *
 * Copyright (c) 2026 Marc051297
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef SAE_H
#define SAE_H

#include <sys/types.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define SAE_GROUP			19
#define SAE_SCALAR_LEN			32
#define SAE_ELEMENT_LEN			64
#define SAE_KCK_LEN			32
#define SAE_PMK_LEN			32
#define SAE_PMKID_LEN			16
#define SAE_MAX_PASSWORD_LEN		128
#define SAE_MAX_TOKEN_LEN		253
#define SAE_COMMIT_MIN_LEN		(2 + SAE_SCALAR_LEN + SAE_ELEMENT_LEN)
#define SAE_COMMIT_MAX_LEN		(SAE_COMMIT_MIN_LEN + 3 + SAE_MAX_TOKEN_LEN)
#define SAE_CONFIRM_LEN			(2 + 32)

/* Authentication algorithm number and the status codes SAE uses (IEEE 802.11-2020 Table 9-50). */
#define SAE_AUTH_ALG			3
#define SAE_STATUS_SUCCESS		0
#define SAE_STATUS_ANTI_CLOGGING	76
#define SAE_STATUS_UNSUPPORTED_GROUP	77
#define SAE_STATUS_UNKNOWN_PASSWORD_ID	123
#define SAE_STATUS_HASH_TO_ELEMENT	126

/* Results. Zero is success; everything else is a refusal. */
#define SAE_OK				0
#define SAE_ERR_ARG			(-1)	/* a length or state the caller got wrong */
#define SAE_ERR_GROUP			(-2)	/* the peer asked for a group other than 19 */
#define SAE_ERR_FORMAT			(-3)	/* a message that is too short or malformed */
#define SAE_ERR_VALUE			(-4)	/* a scalar out of range, a point off the curve, or the identity */
#define SAE_ERR_REFLECTION		(-5)	/* the peer sent our own values back */
#define SAE_ERR_CONFIRM			(-6)	/* the confirm does not verify: wrong password, or tampering */

struct sae_ctx {
	uint8_t		own_addr[6];
	uint8_t		peer_addr[6];
	int		h2e;				/* the password element came from hash-to-element */
	int		have_pwe, have_commit, have_peer, have_keys;
	uint8_t		pwe[SAE_ELEMENT_LEN];
	uint8_t		rand[SAE_SCALAR_LEN];		/* private */
	uint8_t		own_scalar[SAE_SCALAR_LEN];
	uint8_t		own_element[SAE_ELEMENT_LEN];
	uint8_t		peer_scalar[SAE_SCALAR_LEN];
	uint8_t		peer_element[SAE_ELEMENT_LEN];
	uint8_t		kck[SAE_KCK_LEN];		/* private */
	uint8_t		pmk[SAE_PMK_LEN];		/* private */
	uint8_t		pmkid[SAE_PMKID_LEN];
	uint16_t	send_confirm;
};

/*
 * The password element by hunting and pecking (12.4.4.2.2): for access points that do not offer
 * hash-to-element. Always performs at least 40 rounds of the same work.
 */
int	sae_pwe_hunt_and_peck(uint8_t pwe[SAE_ELEMENT_LEN], const uint8_t addr1[6], const uint8_t addr2[6],
	    const uint8_t *password, size_t password_len);

/*
 * Hash-to-element (12.4.4.2.3). The first step depends only on the network name and the password and can be
 * kept; the second binds the result to the two addresses.
 */
int	sae_pt_derive(uint8_t pt[SAE_ELEMENT_LEN], const uint8_t *ssid, size_t ssid_len,
	    const uint8_t *password, size_t password_len, const uint8_t *identifier, size_t identifier_len);
int	sae_pwe_from_pt(uint8_t pwe[SAE_ELEMENT_LEN], const uint8_t pt[SAE_ELEMENT_LEN],
	    const uint8_t addr1[6], const uint8_t addr2[6]);

void	sae_init(struct sae_ctx *, const uint8_t own_addr[6], const uint8_t peer_addr[6]);
int	sae_set_pwe(struct sae_ctx *, const uint8_t pwe[SAE_ELEMENT_LEN], int h2e);

/* Choose fresh private values and compute our scalar and element. */
int	sae_commit_generate(struct sae_ctx *);
/* The same with given private values; for known-answer tests only. */
int	sae_commit_set_private(struct sae_ctx *, const uint8_t rand[32], const uint8_t mask[32]);

/*
 * Write the body of our commit (everything after the algorithm, sequence and status fields). The token is the
 * access point's anti-clogging token, or NULL. Returns the length written, or a negative SAE_ERR value.
 */
int	sae_commit_write(const struct sae_ctx *, uint8_t *buf, size_t max, const uint8_t *token, size_t token_len);

/* Check and take over the peer's commit body. */
int	sae_commit_parse(struct sae_ctx *, const uint8_t *body, size_t len);

/* After both commits: the shared keys. */
int	sae_derive_keys(struct sae_ctx *);

/* Write the body of our confirm; each call uses the next send-confirm counter. Returns the length or an error. */
int	sae_confirm_write(struct sae_ctx *, uint8_t *buf, size_t max);

/* Verify the peer's confirm body. SAE_OK, or SAE_ERR_CONFIRM. */
int	sae_confirm_verify(const struct sae_ctx *, const uint8_t *body, size_t len);

/* Erase everything, the keys included. */
void	sae_clear(struct sae_ctx *);

#ifdef __cplusplus
}
#endif

#endif /* SAE_H */
