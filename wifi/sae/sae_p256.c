/*
 * NIST P-256 arithmetic for SAE (WPA3-Personal), group 19.
 *
 * Only what SAE needs: field arithmetic modulo the curve prime, point addition and multiplication,
 * the square-root and simplified-SWU maps used to derive the password element, and a few scalar helpers.
 * Field elements are held in Montgomery form inside this file; every interface takes and returns
 * big-endian byte strings.
 *
 * The code avoids secret-dependent branches and table lookups: selections are made with masks, the scalar
 * multiplication always performs the same sequence of operations, and exponents that drive loops are public.
 *
 * Copyright (c) 2026 Marc051297
 * SPDX-License-Identifier: GPL-2.0-or-later
 */

#include "sae_p256.h"

typedef unsigned __int128 u128;
typedef struct { uint64_t v[4]; } fe;
typedef struct { fe x, y, z; } pt;                /* Jacobian; z = 0 is the identity */

static const fe P_ = {{ 0xffffffffffffffffULL, 0x00000000ffffffffULL, 0x0000000000000000ULL, 0xffffffff00000001ULL }};
static const fe N_ = {{ 0xf3b9cac2fc632551ULL, 0xbce6faada7179e84ULL, 0xffffffffffffffffULL, 0xffffffff00000000ULL }};
static const fe NM1 = {{ 0xf3b9cac2fc632550ULL, 0xbce6faada7179e84ULL, 0xffffffffffffffffULL, 0xffffffff00000000ULL }};
static const fe R2 = {{ 0x0000000000000003ULL, 0xfffffffbffffffffULL, 0xfffffffffffffffeULL, 0x00000004fffffffdULL }};
static const fe ONE_M = {{ 0x0000000000000001ULL, 0xffffffff00000000ULL, 0xffffffffffffffffULL, 0x00000000fffffffeULL }};
static const fe B_M = {{ 0xd89cdf6229c4bddfULL, 0xacf005cd78843090ULL, 0xe5a220abf7212ed6ULL, 0xdc30061d04874834ULL }};
static const fe THREE_M = {{ 0x0000000000000003ULL, 0xfffffffd00000000ULL, 0xffffffffffffffffULL, 0x00000002fffffffcULL }};
static const fe Z_M = {{ 0xfffffffffffffff5ULL, 0x0000000affffffffULL, 0x0000000000000000ULL, 0xfffffff50000000bULL }};      /* -10 */
static const fe SSWU_C1 = {{ 0x5c8dc32df0535ba9ULL, 0xc17f77a98c8cf08dULL, 0x7696788e43f892a0ULL, 0x9868003399c03e24ULL }}; /* b / (z a) */
static const fe SSWU_C2 = {{ 0x9d899fcb6341949fULL, 0x8efaac9a7d816585ULL, 0xa1e0b58ea7b5ba47ULL, 0xf410020901826d67ULL }}; /* -b / a */
static const fe EXP_INV = {{ 0xfffffffffffffffdULL, 0x00000000ffffffffULL, 0x0000000000000000ULL, 0xffffffff00000001ULL }};  /* p - 2 */
static const fe EXP_SQRT = {{ 0x0000000000000000ULL, 0x0000000040000000ULL, 0x4000000000000000ULL, 0x3fffffffc0000000ULL }}; /* (p + 1) / 4 */
static const fe EXP_LEG = {{ 0xffffffffffffffffULL, 0x000000007fffffffULL, 0x8000000000000000ULL, 0x7fffffff80000000ULL }};  /* (p - 1) / 2 */

/* ---- masks: all ones for true, zero for false ---- */

static uint64_t
mask_nonzero(uint64_t x)
{
	return (uint64_t)0 - ((x | ((uint64_t)0 - x)) >> 63);
}

static uint64_t
fe_is_zero(const fe *a)
{
	return ~mask_nonzero(a->v[0] | a->v[1] | a->v[2] | a->v[3]);
}

static uint64_t
fe_equal(const fe *a, const fe *b)
{
	return ~mask_nonzero((a->v[0] ^ b->v[0]) | (a->v[1] ^ b->v[1]) | (a->v[2] ^ b->v[2]) | (a->v[3] ^ b->v[3]));
}

/* r = mask ? a : b */
static void
fe_select(fe *r, uint64_t mask, const fe *a, const fe *b)
{
	int i;

	for (i = 0; i < 4; i++)
		r->v[i] = (a->v[i] & mask) | (b->v[i] & ~mask);
}

/* r = a - b; returns the borrow (0 or 1) */
static uint64_t
raw_sub(fe *r, const fe *a, const fe *b)
{
	uint64_t borrow = 0;
	int i;

	for (i = 0; i < 4; i++) {
		u128 d = (u128)a->v[i] - b->v[i] - borrow;

		r->v[i] = (uint64_t)d;
		borrow = (uint64_t)(d >> 64) & 1;
	}
	return borrow;
}

/* r = a + b; returns the carry (0 or 1) */
static uint64_t
raw_add(fe *r, const fe *a, const fe *b)
{
	uint64_t carry = 0;
	int i;

	for (i = 0; i < 4; i++) {
		u128 s = (u128)a->v[i] + b->v[i] + carry;

		r->v[i] = (uint64_t)s;
		carry = (uint64_t)(s >> 64);
	}
	return carry;
}

/* mask: a < b */
static uint64_t
raw_less(const fe *a, const fe *b)
{
	fe t;

	return (uint64_t)0 - raw_sub(&t, a, b);
}

/* ---- arithmetic modulo m (the prime p, or the group order n for additions) ---- */

static void
mod_add(fe *r, const fe *a, const fe *b, const fe *m)
{
	fe s, d;
	uint64_t carry = raw_add(&s, a, b);
	uint64_t borrow = raw_sub(&d, &s, m);

	/* take s - m when the sum overflowed or did not borrow */
	fe_select(r, ((uint64_t)0 - carry) | ~((uint64_t)0 - borrow), &d, &s);
}

static void
mod_sub(fe *r, const fe *a, const fe *b, const fe *m)
{
	fe d, e;
	uint64_t borrow = raw_sub(&d, a, b);

	raw_add(&e, &d, m);
	fe_select(r, (uint64_t)0 - borrow, &e, &d);
}

/* Montgomery product modulo p: r = a * b / 2^256. For p, -p^-1 mod 2^64 is 1. */
static void
fe_mul(fe *r, const fe *a, const fe *b)
{
	uint64_t t[6] = { 0, 0, 0, 0, 0, 0 };
	fe s, d;
	uint64_t borrow;
	int i, j;

	for (i = 0; i < 4; i++) {
		u128 c = 0;
		uint64_t m;

		for (j = 0; j < 4; j++) {
			c += (u128)a->v[j] * b->v[i] + t[j];
			t[j] = (uint64_t)c;
			c >>= 64;
		}
		c += t[4];
		t[4] = (uint64_t)c;
		t[5] = (uint64_t)(c >> 64);

		m = t[0];
		c = (u128)m * P_.v[0] + t[0];
		c >>= 64;
		for (j = 1; j < 4; j++) {
			c += (u128)m * P_.v[j] + t[j];
			t[j - 1] = (uint64_t)c;
			c >>= 64;
		}
		c += t[4];
		t[3] = (uint64_t)c;
		t[4] = t[5] + (uint64_t)(c >> 64);
	}
	for (i = 0; i < 4; i++)
		s.v[i] = t[i];
	borrow = raw_sub(&d, &s, &P_);
	fe_select(r, mask_nonzero(t[4]) | ~((uint64_t)0 - borrow), &d, &s);
}

static void
fe_sqr(fe *r, const fe *a)
{
	fe_mul(r, a, a);
}

static void
fe_add(fe *r, const fe *a, const fe *b)
{
	mod_add(r, a, b, &P_);
}

static void
fe_sub(fe *r, const fe *a, const fe *b)
{
	mod_sub(r, a, b, &P_);
}

/* r = a ^ e for a public exponent e */
static void
fe_pow(fe *r, const fe *a, const fe *e)
{
	fe acc = ONE_M, base = *a;
	int i;

	for (i = 255; i >= 0; i--) {
		fe_sqr(&acc, &acc);
		if ((e->v[i / 64] >> (i % 64)) & 1)
			fe_mul(&acc, &acc, &base);
	}
	*r = acc;
}

static void
fe_to_mont(fe *r, const fe *a)
{
	fe_mul(r, a, &R2);
}

static void
fe_from_mont(fe *r, const fe *a)
{
	fe one = {{ 1, 0, 0, 0 }};

	fe_mul(r, a, &one);
}

static void
fe_from_bytes(fe *r, const uint8_t b[32])
{
	int i, j;

	for (i = 0; i < 4; i++) {
		uint64_t w = 0;

		for (j = 0; j < 8; j++)
			w = (w << 8) | b[(3 - i) * 8 + j];
		r->v[i] = w;
	}
}

static void
fe_to_bytes(uint8_t b[32], const fe *a)
{
	int i, j;

	for (i = 0; i < 4; i++)
		for (j = 0; j < 8; j++)
			b[(3 - i) * 8 + j] = (uint8_t)(a->v[i] >> (56 - 8 * j));
}

/* y^2 = x^3 - 3x + b, in Montgomery form */
static void
curve_rhs(fe *r, const fe *x)
{
	fe t, u;

	fe_sqr(&t, x);
	fe_mul(&t, &t, x);
	fe_mul(&u, x, &THREE_M);
	fe_sub(&t, &t, &u);
	fe_add(r, &t, &B_M);
}

/* mask: v is a square modulo p (zero counts as a square) */
static uint64_t
fe_is_square(const fe *v)
{
	fe l;

	fe_pow(&l, v, &EXP_LEG);
	return fe_equal(&l, &ONE_M) | fe_is_zero(v);
}

/* ---- points ---- */

static void
pt_select(pt *r, uint64_t mask, const pt *a, const pt *b)
{
	fe_select(&r->x, mask, &a->x, &b->x);
	fe_select(&r->y, mask, &a->y, &b->y);
	fe_select(&r->z, mask, &a->z, &b->z);
}

static void
pt_double(pt *r, const pt *p)
{
	fe delta, gamma, beta, alpha, t, u;

	fe_sqr(&delta, &p->z);
	fe_sqr(&gamma, &p->y);
	fe_mul(&beta, &p->x, &gamma);
	fe_sub(&t, &p->x, &delta);
	fe_add(&u, &p->x, &delta);
	fe_mul(&t, &t, &u);
	fe_add(&alpha, &t, &t);
	fe_add(&alpha, &alpha, &t);			/* 3 (x - delta)(x + delta) */

	fe_add(&t, &p->y, &p->z);
	fe_sqr(&t, &t);
	fe_sub(&t, &t, &gamma);
	fe_sub(&u, &t, &delta);				/* z3 */

	fe_add(&beta, &beta, &beta);
	fe_add(&beta, &beta, &beta);			/* 4 beta */
	fe_sqr(&t, &alpha);
	fe_sub(&t, &t, &beta);
	fe_sub(&t, &t, &beta);				/* x3 = alpha^2 - 8 beta */

	fe_sqr(&gamma, &gamma);
	fe_add(&gamma, &gamma, &gamma);
	fe_add(&gamma, &gamma, &gamma);
	fe_add(&gamma, &gamma, &gamma);			/* 8 gamma^2 */

	r->z = u;
	fe_sub(&u, &beta, &t);
	fe_mul(&u, &alpha, &u);
	fe_sub(&r->y, &u, &gamma);
	r->x = t;
}

/* r = p + q for any two points, the identity and p = +-q included */
static void
pt_add(pt *r, const pt *p, const pt *q)
{
	fe z1z1, z2z2, u1, u2, s1, s2, h, i, j, rr, v, t;
	pt sum, dbl;
	uint64_t p_inf = fe_is_zero(&p->z), q_inf = fe_is_zero(&q->z), same;

	fe_sqr(&z1z1, &p->z);
	fe_sqr(&z2z2, &q->z);
	fe_mul(&u1, &p->x, &z2z2);
	fe_mul(&u2, &q->x, &z1z1);
	fe_mul(&s1, &p->y, &q->z);
	fe_mul(&s1, &s1, &z2z2);
	fe_mul(&s2, &q->y, &p->z);
	fe_mul(&s2, &s2, &z1z1);
	fe_sub(&h, &u2, &u1);
	fe_sub(&rr, &s2, &s1);
	same = fe_is_zero(&h) & fe_is_zero(&rr) & ~p_inf & ~q_inf;

	fe_add(&i, &h, &h);
	fe_sqr(&i, &i);
	fe_mul(&j, &h, &i);
	fe_add(&rr, &rr, &rr);
	fe_mul(&v, &u1, &i);

	fe_sqr(&sum.x, &rr);
	fe_sub(&sum.x, &sum.x, &j);
	fe_sub(&sum.x, &sum.x, &v);
	fe_sub(&sum.x, &sum.x, &v);

	fe_sub(&t, &v, &sum.x);
	fe_mul(&t, &rr, &t);
	fe_mul(&s1, &s1, &j);
	fe_add(&s1, &s1, &s1);
	fe_sub(&sum.y, &t, &s1);

	fe_add(&t, &p->z, &q->z);
	fe_sqr(&t, &t);
	fe_sub(&t, &t, &z1z1);
	fe_sub(&t, &t, &z2z2);
	fe_mul(&sum.z, &t, &h);				/* zero when p = -q: the identity */

	pt_double(&dbl, p);
	pt_select(&sum, same, &dbl, &sum);
	pt_select(&sum, q_inf, p, &sum);
	pt_select(r, p_inf, q, &sum);
}

/* r = k * p; k is 32 big-endian bytes, treated as secret */
static void
pt_mul(pt *r, const uint8_t k[32], const pt *p)
{
	pt acc, t;
	int i;

	acc.x = ONE_M;
	acc.y = ONE_M;
	acc.z.v[0] = acc.z.v[1] = acc.z.v[2] = acc.z.v[3] = 0;
	for (i = 0; i < 256; i++) {
		uint64_t bit = (uint64_t)((k[i / 8] >> (7 - i % 8)) & 1);

		pt_double(&acc, &acc);
		pt_add(&t, &acc, p);
		pt_select(&acc, (uint64_t)0 - bit, &t, &acc);
	}
	*r = acc;
}

/* Load an affine point. Returns 0, or -1 when a coordinate is not below p or the point is not on the curve. */
static int
pt_from_bytes(pt *r, const uint8_t xy[64])
{
	fe x, y, lhs, rhs;
	uint64_t ok;

	fe_from_bytes(&x, xy);
	fe_from_bytes(&y, xy + 32);
	ok = raw_less(&x, &P_) & raw_less(&y, &P_);
	fe_to_mont(&r->x, &x);
	fe_to_mont(&r->y, &y);
	r->z = ONE_M;
	fe_sqr(&lhs, &r->y);
	curve_rhs(&rhs, &r->x);
	ok &= fe_equal(&lhs, &rhs);
	return ok ? 0 : -1;
}

/* Store as affine coordinates. Returns 0, or -1 for the identity (the output is then all zero). */
static int
pt_to_bytes(uint8_t xy[64], const pt *p)
{
	fe zi, zi2, x, y;
	uint64_t inf = fe_is_zero(&p->z);

	fe_pow(&zi, &p->z, &EXP_INV);
	fe_sqr(&zi2, &zi);
	fe_mul(&x, &p->x, &zi2);
	fe_mul(&zi2, &zi2, &zi);
	fe_mul(&y, &p->y, &zi2);
	fe_from_mont(&x, &x);
	fe_from_mont(&y, &y);
	fe_to_bytes(xy, &x);
	fe_to_bytes(xy + 32, &y);
	return inf ? -1 : 0;
}

int
sae_ec_point_valid(const uint8_t xy[64])
{
	pt p;

	return pt_from_bytes(&p, xy) == 0;
}

int
sae_ec_mul(uint8_t r[64], const uint8_t k[32], const uint8_t xy[64])
{
	pt p, q;

	if (pt_from_bytes(&p, xy) != 0)
		return -1;
	pt_mul(&q, k, &p);
	return pt_to_bytes(r, &q);
}

int
sae_ec_add(uint8_t r[64], const uint8_t a[64], const uint8_t b[64])
{
	pt p, q, s;

	if (pt_from_bytes(&p, a) != 0 || pt_from_bytes(&q, b) != 0)
		return -1;
	pt_add(&s, &p, &q);
	return pt_to_bytes(r, &s);
}

int
sae_ec_neg(uint8_t r[64], const uint8_t xy[64])
{
	fe y, n;
	int i;

	if (!sae_ec_point_valid(xy))
		return -1;
	fe_from_bytes(&y, xy + 32);
	raw_sub(&n, &P_, &y);
	fe_select(&n, fe_is_zero(&y), &y, &n);
	for (i = 0; i < 32; i++)
		r[i] = xy[i];
	fe_to_bytes(r + 32, &n);
	return 0;
}

/*
 * For a candidate x coordinate: whether x is below p and x^3 - 3x + b is a square, and a square root of it.
 * Runs in the same time for every input. Returns an all-ones or all-zero mask; y is meaningful only for all ones.
 */
uint32_t
sae_ec_solve_y(uint8_t y[32], const uint8_t x[32])
{
	fe xv, xm, rhs, root, chk;
	uint64_t ok;

	fe_from_bytes(&xv, x);
	ok = raw_less(&xv, &P_);
	fe_to_mont(&xm, &xv);
	curve_rhs(&rhs, &xm);
	fe_pow(&root, &rhs, &EXP_SQRT);
	fe_sqr(&chk, &root);
	ok &= fe_equal(&chk, &rhs);
	fe_from_mont(&root, &root);
	fe_to_bytes(y, &root);
	return (uint32_t)ok;
}

/* y = mask ? p - y : y */
void
sae_ec_negate_y_if(uint8_t y[32], uint32_t mask)
{
	fe v, n;
	uint64_t m = (uint64_t)0 - (uint64_t)(mask & 1);

	fe_from_bytes(&v, y);
	raw_sub(&n, &P_, &v);
	fe_select(&n, fe_is_zero(&v), &v, &n);
	fe_select(&v, m, &n, &v);
	fe_to_bytes(y, &v);
}

/* Simplified SWU map of IEEE 802.11-2020 12.4.4.2.3 for P-256 (z = -10). u is 48 big-endian bytes. */
void
sae_ec_sswu(uint8_t out[64], const uint8_t u48[48])
{
	uint8_t hi_b[32], lo_b[32];
	fe hi, lo, u, um, u2, m, t, x1, x2, gx1, gx2, v, x, y, yn, tmp;
	uint64_t m_zero, l;
	int i;

	/* u = (hi * 2^256 + lo) mod p, with hi the top 16 bytes */
	for (i = 0; i < 32; i++) {
		hi_b[i] = i < 16 ? 0 : u48[i - 16];
		lo_b[i] = u48[16 + i];
	}
	fe_from_bytes(&hi, hi_b);
	fe_from_bytes(&lo, lo_b);
	fe_to_mont(&hi, &hi);				/* hi * 2^256 mod p, as a plain number */
	raw_sub(&tmp, &lo, &P_);
	fe_select(&lo, raw_less(&lo, &P_), &lo, &tmp);
	fe_add(&u, &hi, &lo);
	fe_to_mont(&um, &u);

	fe_sqr(&u2, &um);				/* u^2 */
	fe_mul(&t, &Z_M, &u2);				/* z u^2 */
	fe_sqr(&m, &t);
	fe_add(&m, &m, &t);				/* z^2 u^4 + z u^2 */
	m_zero = fe_is_zero(&m);
	fe_pow(&tmp, &m, &EXP_INV);			/* 0 stays 0 */
	fe_add(&tmp, &tmp, &ONE_M);
	fe_mul(&x1, &SSWU_C2, &tmp);			/* (-b/a)(1 + 1/m) */
	fe_select(&x1, m_zero, &SSWU_C1, &x1);
	curve_rhs(&gx1, &x1);
	fe_mul(&x2, &t, &x1);				/* z u^2 x1 */
	curve_rhs(&gx2, &x2);
	l = fe_is_square(&gx1);
	fe_select(&v, l, &gx1, &gx2);
	fe_select(&x, l, &x1, &x2);
	fe_pow(&y, &v, &EXP_SQRT);
	fe_from_mont(&y, &y);
	raw_sub(&yn, &P_, &y);
	fe_select(&yn, fe_is_zero(&y), &y, &yn);
	l = (uint64_t)0 - ((u.v[0] ^ y.v[0]) & 1);	/* parities differ */
	fe_select(&y, l, &yn, &y);
	fe_from_mont(&x, &x);
	fe_to_bytes(out, &x);
	fe_to_bytes(out + 32, &y);
}

/* ---- scalars modulo the group order ---- */

int
sae_sc_valid(const uint8_t s[32])
{
	fe v, one = {{ 1, 0, 0, 0 }};

	fe_from_bytes(&v, s);
	return (raw_less(&one, &v) & raw_less(&v, &N_)) != 0;	/* 1 < s < n */
}

void
sae_sc_add(uint8_t r[32], const uint8_t a[32], const uint8_t b[32])
{
	fe x, y, s;

	fe_from_bytes(&x, a);
	fe_from_bytes(&y, b);
	mod_add(&s, &x, &y, &N_);
	fe_to_bytes(r, &s);
}

/* r = (h mod (n - 1)) + 1 */
void
sae_sc_from_hash(uint8_t r[32], const uint8_t h[32])
{
	fe v, d, one = {{ 1, 0, 0, 0 }};

	fe_from_bytes(&v, h);
	raw_sub(&d, &v, &NM1);
	fe_select(&v, raw_less(&v, &NM1), &v, &d);
	raw_add(&v, &v, &one);
	fe_to_bytes(r, &v);
}
