#!/usr/bin/env python3
"""The SAE code the kext runs for WPA3-Personal (itl80211/openbsd/net80211/ieee80211_sae.c on BearSSL's P-256,
crypto/i31.c and crypto/ec_p256_m31.c), checked on the build machine.

The production files are built unchanged, as C++ like the kext builds them, against stand-in headers
(tests/sae_ported_shim) and a small harness (tests/sae_ported_host.cpp), sanitizers on. They are checked against:
- the test vector of IEEE Std 802.11-2020 Annex J.10: the hash-to-element password element, and KCK, PMK and PMKID
  for the standard's commit exchange;
- an independent model in plain Python integers (tests/sae_ref.py): the password token and password element for
  random passwords, network names and addresses, the commit we generate, the keys and the confirm;
- the refusals: another group, scalars out of range, points off the curve, our own values reflected, truncated
  messages, a wrong confirm;
- the pairing the kext uses toward an AP without hash-to-element: the password element by hunting-and-pecking
  (sae/sae.c, this project's own code) fed into the same exchange, on the standard's vector and against the model.
"""
import json
from pathlib import Path
import random
import re
import struct
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / 'tests'))
import sae_ref as R  # noqa: E402

PASSWORD = b'mekmitasdigoat'                 # IEEE Std 802.11-2020, Annex J.10; the values are in tests/sae_vectors.json
n80211 = root / 'itl80211/openbsd/net80211'

# ---- the stand-in headers must agree with the real ones ----
shim = (root / 'tests/sae_ported_shim/shim.h').read_text()
real = ''.join((n80211 / f).read_text() for f in ('ieee80211.h', 'ieee80211_crypto.h', 'ieee80211_priv.h', 'ieee80211_var.h',
                                                  'ieee80211_proto.h', 'ieee80211_node.h'))


def define(text, name):
    m = re.search(r'^#define\s+' + name + r'\s+(.+?)\s*(?:/\*.*)?$', text, re.M)
    assert m, name
    return re.sub(r'\s+', '', m.group(1))


for name in ('IEEE80211_ADDR_LEN', 'IEEE80211_PMK_LEN', 'IEEE80211_PMKID_LEN', 'IEEE80211_SAE_MAX_ECC_PRIME_LEN',
             'IEEE80211_SAE_COMMIT_MIN_LEN'):
    assert define(shim, name) == define(real, name), name
for name in ('IEEE80211_STATUS_SUCCESS', 'IEEE80211_STATUS_UNSPECIFIED', 'IEEE80211_STATUS_BAD_FC_GROUP'):
    m = re.search(name + r'\s*=\s*(\d+)', real)
    assert m and m.group(1) == define(shim, name), name
priv = (n80211 / 'ieee80211_priv.h').read_text()
for fn in re.findall(r'^(?:int|uint16_t)\s+(ieee80211_sae_\w+)\(', shim, re.M):
    def proto(text):
        m = re.search(r'(?:int|uint16_t)\s+' + fn + r'\((.*?)\);', text, re.S)
        assert m, fn
        return re.sub(r'\s+', '', m.group(1))
    assert proto(shim) == proto(priv), fn + ': the stand-in prototype differs from ieee80211_priv.h'
# the key derivation function is cut out of ieee80211_crypto.c and compiled into the harness as it stands
crypto_c = (n80211 / 'ieee80211_crypto.c').read_text()
m = re.search(r'^void\nieee80211_kdf\(.*?^}\n', crypto_c, re.S | re.M)
assert m and 'HMAC_SHA256_Init' in m.group(0), 'ieee80211_kdf not found in ieee80211_crypto.c'
KDF_TEXT = m.group(0)


# ieee80211_sae_verify_confirm reads 2 + 32 bytes without looking at the length it is given: every caller has to check
proto_c = (n80211 / 'ieee80211_proto.c').read_text()
assert define(real, 'IEEE80211_SAE_CONFIRM_MIN_LEN') in ('(2+SHA256_DIGEST_LENGTH)', '(2+32)', '34'), 'confirm length changed'
calls = [m.start() for m in re.finditer(r'ieee80211_sae_verify_confirm\(', proto_c)]
assert calls, 'no caller of ieee80211_sae_verify_confirm found'
for at in calls:
    before = proto_c[max(0, at - 400):at]
    assert re.search(r'sae_len\s*(>=|<)\s*IEEE80211_SAE_CONFIRM_MIN_LEN', before), 'a confirm is verified without a length check'
assert len(re.findall(r'ieee80211_sae_verify_confirm\(', ''.join(p.read_text() for p in n80211.glob('*.c')))) == len(calls) + 1


def hexs(b):
    return b.hex() if b else '-'


def p64(pt):
    return R.b32(pt[0]).hex() + R.b32(pt[1]).hex()


def unp(h):
    return int(h[:64], 16), int(h[64:], 16)


with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / 'sae_ported_host'
    (Path(tmp) / 'ieee80211_kdf.inc').write_text(KDF_TEXT)
    san = ['-fsanitize=address,undefined', '-fno-sanitize-recover=all']
    ported = [n80211 / 'ieee80211_sae.c', root / 'itl80211/openbsd/crypto/i31.c', root / 'itl80211/openbsd/crypto/ec_p256_m31.c',
              root / 'tests/sae_ported_host.cpp']
    objs = []
    for src in ported:                                  # as the kext builds them: C++, against the stand-in headers
        obj = Path(tmp) / (src.name + '.o')
        subprocess.run(['xcrun', 'clang++', '-x', 'c++', '-std=gnu++14', '-O1', *san, '-I', str(root / 'tests/sae_ported_shim'),
                        '-I', str(root / 'itl80211/openbsd'), '-I', str(root / 'tests'), '-I', str(root / 'sae'), '-I', tmp,
                        '-c', str(src), '-o', str(obj)], check=True)
        objs.append(str(obj))
    for src in (root / 'sae/sae.c', root / 'sae/sae_p256.c'):   # this project's own SAE core, as tests/test_sae.py builds it
        obj = Path(tmp) / (src.name + '.o')
        subprocess.run(['cc', '-O2', '-Wall', '-Wextra', '-Werror', '-DSAE_HOST', *san, '-I', str(root / 'sae'), '-c', str(src),
                        '-o', str(obj)], check=True)
        objs.append(str(obj))
    subprocess.run(['xcrun', 'clang++', *san, '-o', str(exe), *objs], check=True)
    proc = subprocess.Popen([str(exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def ask(*args):
        proc.stdin.write(' '.join(args) + '\n')
        proc.stdin.flush()
        line = proc.stdout.readline()
        assert line and line.strip() != 'BAD', (args[0], line)
        return dict(kv.split('=', 1) for kv in line.split())

    rnd = random.Random(20261129)
    vec = json.loads((root / 'tests/sae_vectors.json').read_text())
    counts = {}

    def count(what):
        counts[what] = counts.get(what, 0) + 1

    # ---- the standard's hash-to-element vector (the password identifier is hashed after the password) ----
    pt = ask('pt', (PASSWORD + b'psk4internet').hex(), b'byteme'.hex())
    assert pt['rc'] == '0' and pt['pt'] == p64(R.derive_pt(b'byteme', PASSWORD, b'psk4internet')), 'password token differs'
    pwe = ask('pwe', pt['pt'], vec['addr1b'], vec['addr2b'])
    assert pwe['rc'] == '0' and pwe['pwe'] == vec['pwe_19_x'] + vec['pwe_19_y'], 'password element differs from the standard'
    assert ask('pwe', pt['pt'], vec['addr2b'], vec['addr1b'])['pwe'] == pwe['pwe'], 'the address order must not matter'
    count('standard vector: password element')

    # ---- the standard's commit exchange: KCK, PMK, PMKID ----
    a1, a2 = bytes.fromhex(vec['addr1']), bytes.fromhex(vec['addr2'])
    got = ask('hnp', vec['addr1'], vec['addr2'], PASSWORD.hex())
    assert got['rc'] == '0' and got['pwe'] == p64(R.pwe_hunt_and_peck(a1, a2, PASSWORD)), 'hunting-and-pecking differs from the model'
    assert ask('hnp', vec['addr2'], vec['addr1'], PASSWORD.hex())['pwe'] == got['pwe'], 'the address order must not matter'
    hnp = got['pwe']                                     # the element the kext would use for this pair
    local, peer = vec['local_commit'], vec['peer_commit']
    assert local[:4] == peer[:4] == '1300'
    ls, ps, pex, pey = local[4:68], peer[4:68], peer[68:132], peer[132:196]
    got = ask('keys', ps, pex, pey, hnp, vec['local_rand'], ls)
    assert got['secret_status'] == '0' and got['keys_rc'] == '0'
    assert (got['kck'], got['pmk'], got['pmkid']) == (vec['kck'], vec['pmk'], vec['pmkid']), 'keys differ from the standard'
    count('standard vector: keys')

    # ---- password token and element against the model ----
    cases = [(b'x', b's'), (b'p' * 63, b'n' * 32), (bytes(range(1, 64)), bytes(range(200, 232))), (b'\xff' * 8, b'\x00')]
    for _ in range(24):
        cases.append((bytes(rnd.randrange(1, 256) for _ in range(rnd.randrange(1, 64))),
                      bytes(rnd.randrange(256) for _ in range(rnd.randrange(1, 33)))))
    pwes = []
    for password, ssid in cases:
        want = R.derive_pt(ssid, password)
        got = ask('pt', password.hex(), ssid.hex())
        assert got['rc'] == '0' and got['pt'] == p64(want), ('pt', password, ssid)
        addr1, addr2 = bytes(rnd.randrange(256) for _ in range(6)), bytes(rnd.randrange(256) for _ in range(6))
        e = ask('pwe', got['pt'], addr1.hex(), addr2.hex())
        assert e['rc'] == '0' and e['pwe'] == p64(R.pwe_from_pt(want, addr1, addr2)), ('pwe', password, ssid)
        pwes.append(R.pwe_from_pt(want, addr1, addr2))
        count('password token and element')
    for password, ssid in ((b'', b'net'), (b'p' * 64, b'net'), (b'pass', b''), (b'pass', b'n' * 33)):
        assert ask('pt', hexs(password), hexs(ssid))['rc'] != '0', ('accepted', password, ssid)
        count('refused password or name length')

    # ---- hunting-and-pecking for other passwords and addresses; those elements join the exchanges below ----
    hnp_pwes = []
    for _ in range(6):
        password = bytes(rnd.randrange(1, 256) for _ in range(rnd.randrange(1, 64)))
        addr1, addr2 = bytes(rnd.randrange(256) for _ in range(6)), bytes(rnd.randrange(256) for _ in range(6))
        got = ask('hnp', addr1.hex(), addr2.hex(), password.hex())
        want = R.pwe_hunt_and_peck(addr1, addr2, password)
        assert got['rc'] == '0' and got['pwe'] == p64(want), ('hnp', password)
        hnp_pwes.append(want)
        count('hunting-and-pecking element')

    # ---- our commit, the keys and the confirm, against a peer played by the model ----
    seen = set()
    pwes = pwes[:10] + hnp_pwes
    for pwe_pt in pwes:
        c = ask('commit', p64(pwe_pt))
        assert c['rc'] == '0'
        scalar, rand = int(c['scalar'], 16), int(c['rand'], 16)
        element = (int(c['ex'], 16), int(c['ey'], 16))
        assert 1 < scalar < R.N and 1 < rand < R.N and R.on_curve(element)
        # element = -(mask * PWE) and scalar = rand + mask, so scalar * PWE + element = rand * PWE
        assert R.add(R.mul(scalar, pwe_pt), element) == R.mul(rand, pwe_pt), 'commit is not consistent'
        assert c['scalar'] not in seen and c['rand'] not in seen
        seen.update((c['scalar'], c['rand']))
        count('commit')

        prand, pmask = rnd.randrange(2, R.N), rnd.randrange(2, R.N)
        pscalar, pelement = R.commit(pwe_pt, prand, pmask)
        body = R.commit_body(pscalar, pelement)
        v = ask('verify', body.hex(), c['scalar'], c['ex'], c['ey'])
        assert v['status'] == '0' and v['scalar'] == R.b32(pscalar).hex() and v['ex'] + v['ey'] == p64(pelement)
        k = ask('keys', R.b32(pscalar).hex(), R.b32(pelement[0]).hex(), R.b32(pelement[1]).hex(), p64(pwe_pt), c['rand'],
                c['scalar'])
        want = R.keys(pwe_pt, rand, scalar, pscalar, pelement)
        assert k['secret_status'] == '0' and k['keys_rc'] == '0'
        assert (k['kck'], k['pmk'], k['pmkid']) == tuple(x.hex() for x in want), 'keys differ from the model'
        # the peer derives the same keys from its side
        assert R.keys(pwe_pt, prand, pscalar, scalar, element) == want
        count('keys')

        send_confirm = rnd.randrange(1, 0xffff)
        conf = struct.pack('<H', send_confirm) + R.confirm(want[0], send_confirm, pscalar, pelement, scalar, element)
        own = (c['scalar'], c['ex'], c['ey'])
        peer_h = (R.b32(pscalar).hex(), R.b32(pelement[0]).hex(), R.b32(pelement[1]).hex())
        assert ask('confirm', conf.hex(), want[0].hex(), *own, *peer_h)['rc'] == '0'
        for i in (2, 17, 33):
            bad = bytearray(conf)
            bad[i] ^= 0x01
            assert ask('confirm', bytes(bad).hex(), want[0].hex(), *own, *peer_h)['rc'] != '0', 'accepted a changed confirm'
        bad = bytearray(conf)
        bad[0] ^= 0x01                                                           # the counter is part of what is signed
        assert ask('confirm', bytes(bad).hex(), want[0].hex(), *own, *peer_h)['rc'] != '0'
        wrong_kck = bytes(b ^ 0x80 for b in want[0])
        assert ask('confirm', conf.hex(), wrong_kck.hex(), *own, *peer_h)['rc'] != '0', 'accepted a confirm under another key'
        # a confirm that the peer computed for the wrong password (another password element)
        other = pwes[(pwes.index(pwe_pt) + 1) % len(pwes)]
        okeys = R.keys(other, prand, pscalar, scalar, element)
        if okeys:
            oconf = struct.pack('<H', send_confirm) + R.confirm(okeys[0], send_confirm, pscalar, pelement, scalar, element)
            assert ask('confirm', oconf.hex(), want[0].hex(), *own, *peer_h)['rc'] != '0', 'accepted a wrong password'
        count('confirm')

        # ---- refusals of a peer commit ----
        def refused(b, why, status=None):
            r = ask('verify', hexs(b), c['scalar'], c['ex'], c['ey'])
            assert r['status'] != '0', 'accepted: ' + why
            if status is not None:
                assert r['status'] == str(status), (why, r)
            count('refused commit')

        x, y = pelement
        refused(struct.pack('<H', 20) + body[2:], 'another group', 77)
        refused(struct.pack('<H', 21) + body[2:], 'another group', 77)
        for s in (0, 1, R.N, R.N + 1, 2 ** 256 - 1):
            refused(struct.pack('<H', 19) + R.b32(s) + R.b32(x) + R.b32(y), 'scalar %x' % s)
        refused(struct.pack('<H', 19) + R.b32(pscalar) + R.b32(x) + R.b32((y + 1) % R.P), 'point off the curve')
        refused(struct.pack('<H', 19) + R.b32(pscalar) + R.b32((x + 1) % R.P) + R.b32(y), 'point off the curve')
        refused(struct.pack('<H', 19) + R.b32(pscalar) + R.b32(R.P) + R.b32(y), 'x not below the prime')
        refused(struct.pack('<H', 19) + R.b32(pscalar) + R.b32(x) + R.b32(R.P + y if R.P + y < 2 ** 256 else R.P), 'y not below the prime')
        refused(struct.pack('<H', 19) + R.b32(pscalar) + bytes(64), 'the zero point')
        refused(struct.pack('<H', 19) + bytes.fromhex(c['scalar'] + c['ex'] + c['ey']), 'our own values reflected')
        # each reflected value alone, the rest valid: our scalar with the peer's element, our element with the peer's
        # scalar, and the inverse of our element (the same x, another y)
        refused(struct.pack('<H', 19) + bytes.fromhex(c['scalar']) + R.b32(x) + R.b32(y), 'our own scalar reflected')
        refused(struct.pack('<H', 19) + R.b32(pscalar) + bytes.fromhex(c['ex'] + c['ey']), 'our own element reflected')
        refused(struct.pack('<H', 19) + R.b32(pscalar) + bytes.fromhex(c['ex']) + R.b32(R.P - element[1]),
                'the inverse of our own element')
        for cut in (0, 1, 2, 33, 34, 66, 97):
            refused(body[:cut], 'truncated to %d' % cut)

    proc.stdin.close()
    assert proc.wait() == 0, 'the harness ended with an error (sanitizer?)'

print('ported SAE: ' + ', '.join('%d %s' % (v, k) for k, v in counts.items()))
