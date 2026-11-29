#!/usr/bin/env python3
"""SAE, the WPA3-Personal login (sae/sae.c, sae/sae_p256.c), on the build machine.

Builds the production files with a small harness (tests/sae_host.c), sanitizers on, and checks them against:
- the test vector of IEEE Std 802.11-2020 Annex J.10 (hunting and pecking: the commit message, KCK, PMK and
  PMKID; hash-to-element: the password element);
- an independent model in plain Python integers (tests/sae_ref.py) on special and random inputs, for the curve
  arithmetic, both ways of deriving the password element, the commit, the keys and the confirm;
- complete exchanges between two sides, and the refusals: a wrong password, values out of range, points off the
  curve, our own values reflected, another group, truncated messages.
"""
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / 'tests'))
import sae_ref as R  # noqa: E402

PASSWORD = b'mekmitasdigoat'                 # IEEE Std 802.11-2020, Annex J.10; the values are in tests/sae_vectors.json

def hexs(b):
    return b.hex() if b else '-'


def p64(pt):
    return R.b32(pt[0]).hex() + R.b32(pt[1]).hex()


with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / 'sae_host'
    subprocess.run(['cc', '-O2', '-Wall', '-Wextra', '-Werror', '-DSAE_HOST', '-fsanitize=address,undefined',
                    '-fno-sanitize-recover=all', '-I', str(root / 'sae'), '-o', str(exe),
                    str(root / 'tests/sae_host.c'), str(root / 'sae/sae.c'), str(root / 'sae/sae_p256.c')], check=True)
    proc = subprocess.Popen([str(exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def ask(*args):
        proc.stdin.write(' '.join(args) + '\n')
        proc.stdin.flush()
        line = proc.stdout.readline()
        assert line and line.strip() != 'BAD', (args[0], line)
        return dict(kv.split('=', 1) for kv in line.split())

    rnd = random.Random(20261129)
    G = (R.GX, R.GY)

    # ---- the standard's vector ----
    vec = json.loads((root / 'tests/sae_vectors.json').read_text())
    pwe = ask('hnp', vec['addr1'], vec['addr2'], PASSWORD.hex())
    assert pwe['rc'] == '0'
    run = ask('run', pwe['pwe'], '00', vec['local_rand'], vec['local_mask'], '-', vec['peer_commit'], '-')
    assert run['commit'] == vec['local_commit'], 'commit message differs from the standard'
    assert run['kck'] == vec['kck'] and run['pmk'] == vec['pmk'] and run['pmkid'] == vec['pmkid']
    pt = ask('pt', b'byteme'.hex(), PASSWORD.hex(), b'psk4internet'.hex())
    pwe2 = ask('pwept', pt['pt'], vec['addr1b'], vec['addr2b'])
    assert pwe2['pwe'] == vec['pwe_19_x'] + vec['pwe_19_y'], 'hash-to-element password element differs'

    # ---- curve arithmetic against the model ----
    def expect_point(reply, want):
        if want is R.INF:
            assert reply.get('err') == '1', reply
        else:
            assert reply.get('r') == p64(want), (reply, p64(want))

    scalars = [0, 1, 2, 3, R.N - 1, R.N, R.N + 1, 2 ** 256 - 1, 2 ** 255, (R.N + 1) // 2, (R.N - 1) // 2]
    scalars += [rnd.getrandbits(256) for _ in range(60)] + [rnd.getrandbits(b) for b in (1, 8, 63, 64, 65, 128, 192, 255)]
    for k in scalars:
        expect_point(ask('mul', R.b32(k).hex(), p64(G)), R.mul(k % R.N, G))
    points = [R.mul(rnd.randrange(1, R.N), G) for _ in range(24)]
    for i, a in enumerate(points):
        b = points[(i * 7 + 3) % len(points)]
        k = rnd.getrandbits(256)
        expect_point(ask('mul', R.b32(k).hex(), p64(a)), R.mul(k % R.N, a))
        expect_point(ask('add', p64(a), p64(b)), R.add(a, b))
        expect_point(ask('add', p64(a), p64(a)), R.add(a, a))                 # doubling through the addition
        expect_point(ask('add', p64(a), p64(R.neg(a))), R.INF)                # a point and its inverse
        assert ask('neg', p64(a))['r'] == p64(R.neg(a))
        assert ask('valid', p64(a))['v'] == '1'
        off = (a[0], (a[1] + 1) % R.P)
        assert ask('valid', p64(off))['v'] == '0'
        assert ask('mul', R.b32(5).hex(), p64(off)).get('err') == '1'          # never compute on a point off the curve
    assert ask('valid', (R.b32(R.P) + R.b32(1)).hex())['v'] == '0'            # a coordinate not below the prime
    assert ask('valid', '00' * 64)['v'] == '0'
    squares = 0
    for i in range(160):
        x = rnd.getrandbits(256) if i else R.P
        reply = ask('solve', R.b32(x).hex())
        rhs = (pow(x, 3, R.P) + R.A * x + R.B) % R.P
        if x < R.P and R.is_qr(rhs):
            y = int(reply['y'], 16)
            assert reply['mask'] == 'ffffffff' and y < R.P and y * y % R.P == rhs
            squares += 1
        else:
            assert reply['mask'] == '00000000'
    assert 40 < squares < 120
    for i, u in enumerate([0, 1, R.P, R.P - 1, 2 ** 384 - 1, 2 ** 256, R.P * 3 + 5] + [rnd.getrandbits(384) for _ in range(80)]):
        assert ask('sswu', u.to_bytes(48, 'big').hex())['r'] == p64(R.sswu(u % R.P)), i
    for _ in range(80):
        a, b = rnd.randrange(R.N), rnd.randrange(R.N)
        assert ask('scadd', R.b32(a).hex(), R.b32(b).hex())['r'] == R.b32((a + b) % R.N).hex()
    for s, want in ((0, '0'), (1, '0'), (2, '1'), (R.N - 1, '1'), (R.N, '0'), (R.N + 1, '0'), (2 ** 256 - 1, '0')):
        assert ask('scvalid', R.b32(s).hex())['v'] == want, hex(s)
    for h in [0, 1, R.N - 2, R.N - 1, R.N, 2 ** 256 - 1] + [rnd.getrandbits(256) for _ in range(40)]:
        assert ask('schash', R.b32(h).hex())['r'] == R.b32(h % (R.N - 1) + 1).hex()

    # ---- the protocol against the model, random inputs ----
    own, peer = bytes([2, 0, 0, 0, 0, 1]), bytes([2, 0, 0, 0, 0, 2])            # the harness's two addresses
    for i in range(30):
        a1, a2 = rnd.randbytes(6), rnd.randbytes(6)
        pw = rnd.randbytes(rnd.choice([1, 8, 12, 31, 32, 33, 63, 64, 100, 128]))
        ssid = rnd.randbytes(rnd.randrange(1, 33))
        ident = rnd.randbytes(rnd.choice([0, 0, 5, 20]))
        want_hnp = R.pwe_hunt_and_peck(a1, a2, pw)
        got = ask('hnp', a1.hex(), a2.hex(), pw.hex())
        assert got['rc'] == '0' and got['pwe'] == p64(want_hnp), i
        assert ask('hnp', a2.hex(), a1.hex(), pw.hex())['pwe'] == p64(want_hnp)   # the order of the addresses does not matter
        want_pt = R.derive_pt(ssid, pw, ident)
        got_pt = ask('pt', ssid.hex(), pw.hex(), hexs(ident))
        assert got_pt['rc'] == '0' and got_pt['pt'] == p64(want_pt), i
        want_pwe = R.pwe_from_pt(want_pt, a1, a2)
        assert ask('pwept', got_pt['pt'], a1.hex(), a2.hex())['pwe'] == p64(want_pwe)

        for h2e, element in (('00', want_hnp), ('01', want_pwe)):
            rand, mask = rnd.randrange(2, R.N), rnd.randrange(2, R.N)
            prand, pmask = rnd.randrange(2, R.N), rnd.randrange(2, R.N)
            scalar, elem = R.commit(element, rand, mask)
            pscalar, pelem = R.commit(element, prand, pmask)
            if scalar < 2 or pscalar < 2:
                continue
            token = rnd.randbytes(rnd.choice([0, 0, 16, 32]))
            kck, pmk, pmkid = R.keys(element, rand, scalar, pscalar, pelem)
            peer_confirm = (7).to_bytes(2, 'little') + R.confirm(kck, 7, pscalar, pelem, scalar, elem)
            got = ask('run', p64(element), h2e, R.b32(rand).hex(), R.b32(mask).hex(), hexs(token),
                      R.commit_body(pscalar, pelem).hex(), peer_confirm.hex())
            if h2e == '00':
                want_commit = R.commit_body(scalar, elem, token)
            else:
                want_commit = R.commit_body(scalar, elem) + (bytes([255, 1 + len(token), 93]) + token if token else b'')
            assert got['commit'] == want_commit.hex(), (i, h2e)
            assert got['kck'] == kck.hex() and got['pmk'] == pmk.hex() and got['pmkid'] == pmkid.hex(), (i, h2e)
            assert got['confirm'] == ((1).to_bytes(2, 'little') + R.confirm(kck, 1, scalar, elem, pscalar, pelem)).hex()
            assert got['confirm2'] == ((2).to_bytes(2, 'little') + R.confirm(kck, 2, scalar, elem, pscalar, pelem)).hex()
            assert got['verify_rc'] == '0'
            # one bit wrong in the peer's confirm
            bad = bytearray(peer_confirm)
            bad[5] ^= 1
            got = ask('run', p64(element), h2e, R.b32(rand).hex(), R.b32(mask).hex(), '-',
                      R.commit_body(pscalar, pelem).hex(), bytes(bad).hex())
            assert got['verify_rc'] == '-6'

    # ---- two fresh sides ----
    element = R.pwe_hunt_and_peck(own, peer, b'correct horse')
    other = R.pwe_hunt_and_peck(own, peer, b'correct horsf')
    seen = set()
    for h2e in ('00', '01'):
        for _ in range(4):
            got = ask('loop', p64(element), p64(element), h2e)
            assert got['setup_rc'] == '0' and got['x_verifies_y'] == '0' and got['y_verifies_x'] == '0'
            assert got['same_pmk'] == '1' and got['same_pmkid'] == '1' and got['fresh'] == '1'
            seen.add(got['scalar'])
    assert len(seen) == 8                                                          # fresh private values every time
    got = ask('loop', p64(element), p64(other), '00')                              # the two sides hold different passwords
    assert got['setup_rc'] == '0' and got['x_verifies_y'] == '-6' and got['y_verifies_x'] == '-6' and got['same_pmk'] == '0'

    # ---- refusals ----
    rand, mask = R.b32(rnd.randrange(2, R.N)).hex(), R.b32(rnd.randrange(2, R.N)).hex()
    pscalar, pelem = R.commit(element, rnd.randrange(2, R.N), rnd.randrange(2, R.N))
    good = R.commit_body(pscalar, pelem)

    def parse(body):
        return ask('run', p64(element), '00', rand, mask, '-', body.hex(), '-').get('parse_rc')

    assert parse(good) == '0'
    assert parse(good + b'\xff\x02\x21\x41') == '0'                                 # trailing elements are tolerated
    assert parse(b'\x14\x00' + good[2:]) == '-2'                                    # group 20
    assert parse(good[:97]) == '-3' and parse(good[:1]) == '-3'                     # truncated
    for s in (0, 1, R.N, R.N + 5, 2 ** 256 - 1):
        assert parse(good[:2] + R.b32(s) + good[34:]) == '-4', hex(s)               # scalar out of range
    off = bytearray(good)
    off[97] ^= 1
    assert parse(bytes(off)) == '-4'                                                # element off the curve
    assert parse(good[:34] + R.b32(R.P) + good[66:]) == '-4'                        # coordinate not below the prime
    assert parse(good[:34] + bytes(64)) == '-4'
    mine = bytes.fromhex(ask('run', p64(element), '00', rand, mask, '-', '-', '-')['commit'])
    assert parse(mine) == '-5'                                                      # our own commit reflected
    assert parse(mine[:34] + good[34:]) == '-5' and parse(good[:34] + mine[34:]) == '-5'
    # private values out of range are refused, never used
    for bad in (0, 1, R.N, 2 ** 256 - 1):
        assert ask('run', p64(element), '00', R.b32(bad).hex(), mask, '-', '-', '-')['commit_rc'] == '-4'
        assert ask('run', p64(element), '00', rand, R.b32(bad).hex(), '-', '-', '-')['commit_rc'] == '-4'
    assert ask('run', '00' * 64, '00', rand, mask, '-', '-', '-')['pwe_rc'] == '-4'  # a password element off the curve
    assert ask('hnp', own.hex(), peer.hex(), '-')['rc'] == '-1'                     # empty password
    assert ask('hnp', own.hex(), peer.hex(), 'aa' * 129)['rc'] == '-1'              # password too long
    assert ask('pt', '-', b'pw'.hex(), '-')['rc'] == '-1'                           # no network name
    assert ask('pt', 'aa' * 33, b'pw'.hex(), '-')['rc'] == '-1'

    proc.stdin.close()
    assert proc.wait() == 0
print('ok')
