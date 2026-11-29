/*
 * Host harness for the SAE core (sae/sae.c, sae/sae_p256.c), driven by tests/test_sae.py.
 * Reads one command per line with hexadecimal arguments ("-" for an empty one) and prints the results.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "sae.h"
#include "sae_p256.h"

static int
hex(const char *s, uint8_t *o, size_t max, size_t *n)
{
	size_t len = strlen(s), i;

	if (!strcmp(s, "-")) {
		*n = 0;
		return 0;
	}
	if (len % 2 || len / 2 > max)
		return -1;
	for (i = 0; i < len / 2; i++) {
		unsigned v;

		if (sscanf(s + 2 * i, "%2x", &v) != 1)
			return -1;
		o[i] = (uint8_t)v;
	}
	*n = len / 2;
	return 0;
}

static void
put(const char *name, const uint8_t *b, size_t n)
{
	size_t i;

	printf("%s=", name);
	for (i = 0; i < n; i++)
		printf("%02x", b[i]);
	printf(" ");
}

int
main(void)
{
	static char line[8192], cmd[32], a[8][2048];
	static uint8_t b[8][1024];
	size_t n[8];

	while (fgets(line, sizeof line, stdin)) {
		int argc, i, bad = 0;

		for (i = 0; i < 8; i++)
			a[i][0] = 0;
		argc = sscanf(line, "%31s %2047s %2047s %2047s %2047s %2047s %2047s %2047s %2047s", cmd,
		    a[0], a[1], a[2], a[3], a[4], a[5], a[6], a[7]) - 1;
		if (argc < 0)
			continue;
		for (i = 0; i < argc; i++)
			bad |= hex(a[i], b[i], sizeof b[i], &n[i]);
		if (bad) {
			puts("BAD");
			fflush(stdout);
			continue;
		}
		if (!strcmp(cmd, "hnp") && argc == 3) {			/* addr1 addr2 password */
			uint8_t pwe[64];
			int r = sae_pwe_hunt_and_peck(pwe, b[0], b[1], b[2], n[2]);

			printf("rc=%d ", r);
			if (r == 0)
				put("pwe", pwe, 64);
		} else if (!strcmp(cmd, "pt") && argc == 3) {		/* ssid password identifier */
			uint8_t pt[64];
			int r = sae_pt_derive(pt, b[0], n[0], b[1], n[1], n[2] ? b[2] : NULL, n[2]);

			printf("rc=%d ", r);
			if (r == 0)
				put("pt", pt, 64);
		} else if (!strcmp(cmd, "pwept") && argc == 3) {	/* pt addr1 addr2 */
			uint8_t pwe[64];
			int r = sae_pwe_from_pt(pwe, b[0], b[1], b[2]);

			printf("rc=%d ", r);
			if (r == 0)
				put("pwe", pwe, 64);
		} else if (!strcmp(cmd, "run") && argc == 7) {
			/* pwe h2e(00/01) rand mask token peer-commit peer-confirm */
			struct sae_ctx s;
			uint8_t own[6] = { 2, 0, 0, 0, 0, 1 }, peer[6] = { 2, 0, 0, 0, 0, 2 }, buf[SAE_COMMIT_MAX_LEN];
			int r, len;

			sae_init(&s, own, peer);
			r = sae_set_pwe(&s, b[0], n[1] && b[1][0]);
			printf("pwe_rc=%d ", r);
			if (r == 0) {
				r = sae_commit_set_private(&s, b[2], b[3]);
				printf("commit_rc=%d ", r);
			}
			if (r == 0) {
				len = sae_commit_write(&s, buf, sizeof buf, n[4] ? b[4] : NULL, n[4]);
				printf("write_rc=%d ", len < 0 ? len : 0);
				if (len > 0)
					put("commit", buf, (size_t)len);
				if (n[5]) {
					r = sae_commit_parse(&s, b[5], n[5]);
					printf("parse_rc=%d ", r);
					if (r == 0) {
						r = sae_derive_keys(&s);
						printf("keys_rc=%d ", r);
					}
					if (r == 0) {
						put("kck", s.kck, 32);
						put("pmk", s.pmk, 32);
						put("pmkid", s.pmkid, 16);
						len = sae_confirm_write(&s, buf, sizeof buf);
						put("confirm", buf, len > 0 ? (size_t)len : 0);
						len = sae_confirm_write(&s, buf, sizeof buf);
						put("confirm2", buf, len > 0 ? (size_t)len : 0);
						if (n[6])
							printf("verify_rc=%d ", sae_confirm_verify(&s, b[6], n[6]));
					}
				}
			}
			sae_clear(&s);
		} else if (!strcmp(cmd, "loop") && argc == 3) {		/* pwe-a pwe-b h2e: a full exchange between two fresh sides */
			struct sae_ctx x, y;
			uint8_t ax[6] = { 2, 0, 0, 0, 0, 1 }, ay[6] = { 2, 0, 0, 0, 0, 2 };
			uint8_t cx[SAE_COMMIT_MAX_LEN], cy[SAE_COMMIT_MAX_LEN], fx[SAE_CONFIRM_LEN], fy[SAE_CONFIRM_LEN];
			int h2e = n[2] && b[2][0], lx, ly, r;

			sae_init(&x, ax, ay);
			sae_init(&y, ay, ax);
			r = sae_set_pwe(&x, b[0], h2e) | sae_set_pwe(&y, b[1], h2e) | sae_commit_generate(&x) |
			    sae_commit_generate(&y);
			lx = sae_commit_write(&x, cx, sizeof cx, NULL, 0);
			ly = sae_commit_write(&y, cy, sizeof cy, NULL, 0);
			if (r == 0 && lx > 0 && ly > 0)
				r = sae_commit_parse(&x, cy, (size_t)ly) | sae_commit_parse(&y, cx, (size_t)lx);
			if (r == 0)
				r = sae_derive_keys(&x) | sae_derive_keys(&y);
			printf("setup_rc=%d ", r);
			if (r == 0) {
				sae_confirm_write(&x, fx, sizeof fx);
				sae_confirm_write(&y, fy, sizeof fy);
				printf("x_verifies_y=%d y_verifies_x=%d same_pmk=%d same_pmkid=%d fresh=%d ",
				    sae_confirm_verify(&x, fy, sizeof fy), sae_confirm_verify(&y, fx, sizeof fx),
				    !memcmp(x.pmk, y.pmk, 32), !memcmp(x.pmkid, y.pmkid, 16),
				    memcmp(x.own_scalar, y.own_scalar, 32) != 0);
				put("scalar", x.own_scalar, 32);
			}
			sae_clear(&x);
			sae_clear(&y);
		} else if (!strcmp(cmd, "mul") && argc == 2 && n[0] == 32 && n[1] == 64) {
			uint8_t r[64];

			if (sae_ec_mul(r, b[0], b[1]))
				printf("err=1 ");
			else
				put("r", r, 64);
		} else if (!strcmp(cmd, "add") && argc == 2 && n[0] == 64 && n[1] == 64) {
			uint8_t r[64];

			if (sae_ec_add(r, b[0], b[1]))
				printf("err=1 ");
			else
				put("r", r, 64);
		} else if (!strcmp(cmd, "neg") && argc == 1 && n[0] == 64) {
			uint8_t r[64];

			if (sae_ec_neg(r, b[0]))
				printf("err=1 ");
			else
				put("r", r, 64);
		} else if (!strcmp(cmd, "valid") && argc == 1 && n[0] == 64) {
			printf("v=%d ", sae_ec_point_valid(b[0]) ? 1 : 0);
		} else if (!strcmp(cmd, "solve") && argc == 1 && n[0] == 32) {
			uint8_t y[32];
			uint32_t m = sae_ec_solve_y(y, b[0]);

			printf("mask=%08x ", m);
			put("y", y, 32);
		} else if (!strcmp(cmd, "sswu") && argc == 1 && n[0] == 48) {
			uint8_t r[64];

			sae_ec_sswu(r, b[0]);
			put("r", r, 64);
		} else if (!strcmp(cmd, "scadd") && argc == 2 && n[0] == 32 && n[1] == 32) {
			uint8_t r[32];

			sae_sc_add(r, b[0], b[1]);
			put("r", r, 32);
		} else if (!strcmp(cmd, "scvalid") && argc == 1 && n[0] == 32) {
			printf("v=%d ", sae_sc_valid(b[0]) ? 1 : 0);
		} else if (!strcmp(cmd, "schash") && argc == 1 && n[0] == 32) {
			uint8_t r[32];

			sae_sc_from_hash(r, b[0]);
			put("r", r, 32);
		} else {
			printf("BAD");
		}
		printf("\n");
		fflush(stdout);
	}
	return 0;
}
