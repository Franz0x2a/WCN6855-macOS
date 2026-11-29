/*
 * NIST P-256 arithmetic for SAE (WPA3-Personal), group 19. See sae_p256.c.
 *
 * Points are 64 bytes: x then y, big-endian, affine. Scalars and field elements are 32 big-endian bytes.
 *
 * Copyright (c) 2026 Marc051297
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#ifndef SAE_P256_H
#define SAE_P256_H

#include <sys/types.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Non-zero when both coordinates are below the prime and the point is on the curve. */
int	sae_ec_point_valid(const uint8_t xy[64]);

/* r = k * p. Returns 0, or -1 when p is not a valid point or the result is the identity. */
int	sae_ec_mul(uint8_t r[64], const uint8_t k[32], const uint8_t xy[64]);

/* r = a + b. Returns 0, or -1 when an input is not a valid point or the result is the identity. */
int	sae_ec_add(uint8_t r[64], const uint8_t a[64], const uint8_t b[64]);

/* r = -p. Returns 0, or -1 when p is not a valid point. */
int	sae_ec_neg(uint8_t r[64], const uint8_t xy[64]);

/*
 * Whether x is the x coordinate of a curve point, as an all-ones or all-zero mask, and a matching y.
 * Takes the same time for every input.
 */
uint32_t sae_ec_solve_y(uint8_t y[32], const uint8_t x[32]);

/* y = p - y when the lowest bit of mask is set. */
void	sae_ec_negate_y_if(uint8_t y[32], uint32_t mask);

/* The simplified SWU map of IEEE 802.11-2020 12.4.4.2.3: 48 bytes of hash output to a curve point. */
void	sae_ec_sswu(uint8_t out[64], const uint8_t u48[48]);

/* Non-zero when 1 < s < n, n being the group order. */
int	sae_sc_valid(const uint8_t s[32]);

/* r = (a + b) mod n; a and b must be below n. */
void	sae_sc_add(uint8_t r[32], const uint8_t a[32], const uint8_t b[32]);

/* r = (h mod (n - 1)) + 1 */
void	sae_sc_from_hash(uint8_t r[32], const uint8_t h[32]);

#ifdef __cplusplus
}
#endif

#endif /* SAE_P256_H */
