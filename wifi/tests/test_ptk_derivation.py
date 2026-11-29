#!/usr/bin/env python3
"""The pairwise key (PTK) of the four-way handshake: the production ieee80211_derive_ptk, ieee80211_kdf and
ieee80211_prf (ieee80211_crypto.c), cut out of the source and built on the build machine.

A SHA-256 AKM (SAE = WPA3-Personal, PSK-SHA256, 802.1X-SHA256) derives exactly 384 bits with KDF-SHA-256 and a
label without its NUL (IEEE Std 802.11-2020 12.7.1.3, 12.7.1.6.2); the older AKMs keep the SHA-1 PRF over 512
bits. The w1 hardware run of 2026-11-29 failed here: SAE was accepted, then the access point ignored message 2
of the handshake because the key was derived over 512 bits with the NUL in the label.

Checked against an independent model in Python (hmac) and against the known answers of ForbiddenItlwm's
tests/ptk_derive.cpp, where this fix comes from.
"""
import hashlib
import hmac
from pathlib import Path
import random
import re
import struct
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
n80211 = root / 'itl80211/openbsd/net80211'
crypto_c = (n80211 / 'ieee80211_crypto.c').read_text()
crypto_h = (n80211 / 'ieee80211_crypto.h').read_text()
ieee_h = (n80211 / 'ieee80211.h').read_text()


def cut(text, pattern, what):
    m = re.search(pattern, text, re.S | re.M)
    assert m, what
    return m.group(0)


parts = [
    cut(ieee_h, r'^struct ieee80211_ptk \{.*?^\} __packed;\n', 'struct ieee80211_ptk'),
    cut(crypto_h, r'^enum ieee80211_akm \{.*?^\};\n', 'enum ieee80211_akm'),
    cut(crypto_h, r'^static __inline int\nieee80211_is_sha256_akm\(.*?^\}\n', 'ieee80211_is_sha256_akm'),
    'void ieee80211_prf(const u_int8_t *, size_t, const u_int8_t *, size_t, const u_int8_t *, size_t, u_int8_t *, size_t);\n',
    cut(crypto_c, r'^void\nieee80211_prf\(.*?^\}\n', 'ieee80211_prf'),
    cut(crypto_c, r'^void\nieee80211_kdf\(.*?^\}\n', 'ieee80211_kdf'),
    cut(crypto_c, r'^#define IEEE80211_PTK_LEN_CCMP.*?^void\nieee80211_derive_ptk\(.*?^\}\n', 'ieee80211_derive_ptk'),
]
HARNESS = r'''
#include <stdio.h>
#include "sae_ported_shim/shim.h"
#include "ptk.inc"
static int hex(const char *s, uint8_t *o, size_t n) {
	if (strlen(s) != 2 * n) return -1;
	for (size_t i = 0; i < n; i++) { unsigned v; if (sscanf(s + 2 * i, "%2x", &v) != 1) return -1; o[i] = (uint8_t)v; }
	return 0;
}
int main(void) {
	static char line[1024], a[5][128]; unsigned akm;
	while (fgets(line, sizeof line, stdin)) {
		uint8_t pmk[32], aa[6], spa[6], an[32], sn[32]; struct ieee80211_ptk ptk;
		if (sscanf(line, "%x %127s %127s %127s %127s %127s", &akm, a[0], a[1], a[2], a[3], a[4]) != 6 || hex(a[0], pmk, 32) ||
		    hex(a[1], aa, 6) || hex(a[2], spa, 6) || hex(a[3], an, 32) || hex(a[4], sn, 32)) { puts("BAD"); fflush(stdout); continue; }
		memset(&ptk, 0xa5, sizeof ptk);
		ieee80211_derive_ptk((enum ieee80211_akm)akm, pmk, aa, spa, an, sn, &ptk);
		for (size_t i = 0; i < sizeof ptk; i++) printf("%02x", ((uint8_t *)&ptk)[i]);
		printf("\n"); fflush(stdout);
	}
	return 0;
}
'''


def context(aa, spa, an, sn):
    return min(aa, spa) + max(aa, spa) + min(an, sn) + max(an, sn)


def model_kdf384(pmk, aa, spa, an, sn):
    """KDF-SHA-256 for 384 bits: HMAC-SHA-256(K, i || label || context || length), i and length 16-bit little-endian."""
    out = b''
    for i in (1, 2):
        out += hmac.new(pmk, struct.pack('<H', i) + b'Pairwise key expansion' + context(aa, spa, an, sn) + struct.pack('<H', 384),
                        hashlib.sha256).digest()
    return out[:48]


def model_prf512(pmk, aa, spa, an, sn):
    """PRF-512: HMAC-SHA-1(K, label || 0 || context || i)."""
    out = b''
    for i in range(4):
        out += hmac.new(pmk, b'Pairwise key expansion\x00' + context(aa, spa, an, sn) + bytes([i]), hashlib.sha1).digest()
    return out[:64]


AKM = {'8021X': 1, 'PSK': 2, 'SHA256_8021X': 4, 'SHA256_PSK': 8, 'SAE': 0x10}
for name, value in AKM.items():
    assert re.search(r'IEEE80211_AKM_%s\s*=\s*0x%08x\b' % (name, value), crypto_h), name

with tempfile.TemporaryDirectory() as tmp:
    (Path(tmp) / 'ptk.inc').write_text(''.join(parts))
    (Path(tmp) / 'main.cpp').write_text(HARNESS)
    exe = Path(tmp) / 'ptk'
    subprocess.run(['xcrun', 'clang++', '-x', 'c++', '-std=gnu++14', '-O1', '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                    '-I', str(root / 'tests'), '-I', tmp, '-o', str(exe), str(Path(tmp) / 'main.cpp')], check=True)
    proc = subprocess.Popen([str(exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def derive(akm, pmk, aa, spa, an, sn):
        proc.stdin.write('%x %s %s %s %s %s\n' % (akm, pmk.hex(), aa.hex(), spa.hex(), an.hex(), sn.hex()))
        proc.stdin.flush()
        line = proc.stdout.readline().strip()
        assert line and line != 'BAD'
        return bytes.fromhex(line)

    # ---- the known answers of ForbiddenItlwm's tests/ptk_derive.cpp
    pmk, aa, spa = bytes(range(32)), bytes.fromhex('001122334455'), bytes.fromhex('66778899aabb')
    an, sn = bytes(0xa0 + i for i in range(32)), bytes(0xc0 + i for i in range(32))
    want256 = bytes.fromhex('8672b9d2abd893725b6c4cad873c0404ae83d3640a53dd9533f99b8f827b8a898e1fe852841e1a3d7d03e9399de3c20c')
    want1 = bytes.fromhex('df08e473c4aea977dceffa0cec8e8c93edde1c4b6c51ea7397168e7c7081d2e651ff5c73a878d4841549daaf46e73e65'
                          'd7c8deb955113769129e4d87a2ae5506')
    assert model_kdf384(pmk, aa, spa, an, sn) == want256 and model_prf512(pmk, aa, spa, an, sn) == want1, 'the model disagrees'
    for akm in ('SAE', 'SHA256_PSK', 'SHA256_8021X'):
        got = derive(AKM[akm], pmk, aa, spa, an, sn)
        assert got[:48] == want256, akm + ': the SHA-256 pairwise key differs from the known answer'
        assert got[48:] == bytes(16), akm + ': bytes past the 384-bit key must be zero'
        assert derive(AKM[akm], pmk, spa, aa, sn, an) == got, 'the order of addresses and nonces must not matter'
    for akm in ('PSK', '8021X'):
        assert derive(AKM[akm], pmk, aa, spa, an, sn) == want1, akm + ': the SHA-1 pairwise key differs from the known answer'
    # what w1 computed: 512 bits asked of the KDF with the NUL in the label; it must not come back
    w1 = b''
    for i in (1, 2):
        w1 += hmac.new(pmk, struct.pack('<H', i) + b'Pairwise key expansion\x00' + context(aa, spa, an, sn) + struct.pack('<H', 512),
                       hashlib.sha256).digest()
    assert derive(AKM['SAE'], pmk, aa, spa, an, sn)[:16] != w1[:16]

    # ---- random inputs against the model
    rnd = random.Random(20261129)
    for _ in range(40):
        pmk, an, sn = (bytes(rnd.randrange(256) for _ in range(32)) for _ in range(3))
        aa, spa = (bytes(rnd.randrange(256) for _ in range(6)) for _ in range(2))
        for akm in ('SAE', 'SHA256_PSK', 'SHA256_8021X'):
            assert derive(AKM[akm], pmk, aa, spa, an, sn) == model_kdf384(pmk, aa, spa, an, sn) + bytes(16), akm
        for akm in ('PSK', '8021X'):
            assert derive(AKM[akm], pmk, aa, spa, an, sn) == model_prf512(pmk, aa, spa, an, sn), akm
    proc.stdin.close()
    assert proc.wait() == 0
print('ok')
