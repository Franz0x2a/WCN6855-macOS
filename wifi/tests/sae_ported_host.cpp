/*
 * Host harness for the SAE code the kext runs (itl80211/openbsd/net80211/ieee80211_sae.c on BearSSL's P-256),
 * driven by tests/test_sae_ported.py. One command per line, hexadecimal arguments, "-" for an empty one.
 */
#include <stdio.h>
#include "sae_ported_shim/shim.h"
#include "sae.h"	/* sae/sae.c: sae_pwe_hunt_and_peck, as ieee80211_node_join_bss calls it */

/*
 * ieee80211_kdf, cut out of ieee80211_crypto.c by the test (that file as a whole needs the entire stack), so the
 * key derivation checked here is the driver's own text.
 */
#include "ieee80211_kdf.inc"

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

static uint8_t *
exact(const uint8_t *src, size_t n)
{
	uint8_t *p = (uint8_t *)malloc(n ? n : 1);

	if (p == NULL)
		abort();
	memcpy(p, src, n);
	return p;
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
	static char line[8192], cmd[32], a[8][1024];
	static uint8_t b[8][512];
	size_t n[8];

	while (fgets(line, sizeof line, stdin)) {
		int argc, i, bad = 0;

		argc = sscanf(line, "%31s %1023s %1023s %1023s %1023s %1023s %1023s %1023s %1023s", cmd, a[0], a[1], a[2],
		    a[3], a[4], a[5], a[6], a[7]) - 1;
		if (argc < 0)
			continue;
		for (i = 0; i < argc; i++)
			bad |= hex(a[i], b[i], sizeof b[i], &n[i]);
		if (bad) {
			puts("BAD");
			fflush(stdout);
			continue;
		}
		if (!strcmp(cmd, "pt") && argc == 2) {				/* password ssid */
			uint8_t pt[64];
			int r = ieee80211_sae_password_to_pt(pt, b[0], n[0], b[1], n[1]);

			printf("rc=%d ", r);
			if (r == 0)
				put("pt", pt, 64);
		} else if (!strcmp(cmd, "pwe") && argc == 3 && n[0] == 64) {	/* pt addr1 addr2 */
			uint8_t pwe[64];
			int r = ieee80211_sae_derive_password_elem(pwe, b[0], b[1], b[2]);

			printf("rc=%d ", r);
			if (r == 0)
				put("pwe", pwe, 64);
		} else if (!strcmp(cmd, "hnp") && argc == 3 && n[0] == 6 && n[1] == 6) {	/* addr1 addr2 password */
			uint8_t pwe[64];
			int r = sae_pwe_hunt_and_peck(pwe, b[0], b[1], b[2], n[2]);

			printf("rc=%d ", r);
			if (r == SAE_OK)
				put("pwe", pwe, 64);
		} else if (!strcmp(cmd, "commit") && argc == 1 && n[0] == 64) {	/* pwe */
			uint8_t scalar[32], ex[32], ey[32], rnd[32];
			int r = ieee80211_sae_derive_commit_elem(scalar, ex, ey, rnd, b[0]);

			printf("rc=%d ", r);
			if (r == 0) {
				put("scalar", scalar, 32);
				put("ex", ex, 32);
				put("ey", ey, 32);
				put("rand", rnd, 32);
			}
		} else if (!strcmp(cmd, "verify") && argc == 4) {		/* peer-commit-body own-scalar own-ex own-ey */
			const uint8_t *s = NULL, *x = NULL, *y = NULL;
			/* a copy of exactly the message's size, so that the sanitizer sees any read past its end */
			uint8_t *body = exact(b[0], n[0]);
			unsigned r = ieee80211_sae_verify_commit_elem(&s, &x, &y, body, n[0], b[1], b[2], b[3]);

			printf("status=%u ", r);
			if (r == 0 && s && x && y) {
				put("scalar", s, 32);
				put("ex", x, 32);
				put("ey", y, 32);
			}
			free(body);
		} else if (!strcmp(cmd, "keys") && argc == 6) {
			/* peer-scalar peer-ex peer-ey pwe rand own-scalar */
			uint8_t k[32], kck[32], pmk[32], pmkid[16];
			unsigned r = ieee80211_sae_derive_shared_secret(k, b[0], b[1], b[2], b[3], b[4]);

			printf("secret_status=%u ", r);
			if (r == 0) {
				int r2 = ieee80211_sae_derive_secret_keys(kck, pmk, pmkid, k, b[5], b[0]);

				printf("keys_rc=%d ", r2);
				if (r2 == 0) {
					put("kck", kck, 32);
					put("pmk", pmk, 32);
					put("pmkid", pmkid, 16);
				}
			}
		} else if (!strcmp(cmd, "confirm") && argc == 8) {
			/* confirm-body kck own-scalar own-ex own-ey peer-scalar peer-ex peer-ey */
			uint8_t *body = exact(b[0], n[0]);

			printf("rc=%d ", ieee80211_sae_verify_confirm(body, n[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7]));
			free(body);
		} else {
			printf("BAD");
		}
		printf("\n");
		fflush(stdout);
	}
	return 0;
}
