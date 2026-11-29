#!/usr/bin/env python3
"""Reference model of SAE (IEEE 802.11-2020 12.4) for group 19, in plain Python integers.

Used only to check the C implementation: slow, not constant-time, never shipped in the driver.
"""
import hashlib
import hmac
import struct

P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
A = P - 3
B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
GX = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
GY = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5
INF = None


def inv(a, m=P):
    return pow(a, m - 2, m)


def on_curve(pt):
    if pt is INF:
        return False
    x, y = pt
    return 0 <= x < P and 0 <= y < P and (y * y - (x * x * x + A * x + B)) % P == 0


def add(p1, p2):
    if p1 is INF:
        return p2
    if p2 is INF:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2:
        if (y1 + y2) % P == 0:
            return INF
        lam = (3 * x1 * x1 + A) * inv(2 * y1) % P
    else:
        lam = (y2 - y1) * inv(x2 - x1) % P
    x3 = (lam * lam - x1 - x2) % P
    return x3, (lam * (x1 - x3) - y1) % P


def mul(k, pt):
    r = INF
    while k:
        if k & 1:
            r = add(r, pt)
        pt = add(pt, pt)
        k >>= 1
    return r


def neg(pt):
    return INF if pt is INF else (pt[0], (P - pt[1]) % P)


def sqrt_p(v):
    """A square root of v modulo P (P = 3 mod 4), or None."""
    r = pow(v, (P + 1) // 4, P)
    return r if r * r % P == v % P else None


def is_qr(v):
    return v % P == 0 or pow(v, (P - 1) // 2, P) == 1


def b32(x):
    return x.to_bytes(32, "big")


def hm(key, data):
    return hmac.new(key, data, hashlib.sha256).digest()


def kdf(key, label, context, bits):
    """KDF-Hash-Length of 12.7.1.6.2 with HMAC-SHA256 (hostap sha256_prf_bits)."""
    out = b""
    i = 1
    while len(out) * 8 < bits:
        out += hm(key, struct.pack("<H", i) + label + context + struct.pack("<H", bits))
        i += 1
    out = out[:(bits + 7) // 8]
    if bits % 8:
        out = out[:-1] + bytes([out[-1] & (0xFF << (8 - bits % 8)) & 0xFF])
    return out


def pwe_hunt_and_peck(addr1, addr2, password):
    """12.4.4.2.2. Returns the password element (x, y)."""
    key = max(addr1, addr2) + min(addr1, addr2)
    found = None
    for counter in range(1, 256):
        seed = hm(key, password + bytes([counter]))
        value = int.from_bytes(kdf(seed, b"SAE Hunting and Pecking", b32(P), 256), "big")
        if found is None and value < P and is_qr(value ** 3 + A * value + B):
            found = (value, seed)
        if counter >= 40 and found is not None:
            break
    x, seed = found
    y = sqrt_p((x ** 3 + A * x + B) % P)
    if (seed[-1] & 1) != (y & 1):
        y = P - y
    return x, y


def hkdf_extract(salt, ikm):
    return hm(salt, ikm)


def hkdf_expand(prk, info, length):
    out, t, i = b"", b"", 1
    while len(out) < length:
        t = hm(prk, t + info + bytes([i]))
        out += t
        i += 1
    return out[:length]


def sswu(u):
    """Simplified SWU of 12.4.4.2.3 for P-256, z = -10."""
    z = P - 10
    m = (z * z * pow(u, 4, P) + z * u * u) % P
    t = inv(m) if m else 0
    if m == 0:
        x1 = B * inv(z * A % P) % P
    else:
        x1 = (P - B) * inv(A) % P * (1 + t) % P
    gx1 = (pow(x1, 3, P) + A * x1 + B) % P
    x2 = z * u * u % P * x1 % P
    gx2 = (pow(x2, 3, P) + A * x2 + B) % P
    if is_qr(gx1):
        v, x = gx1, x1
    else:
        v, x = gx2, x2
    y = sqrt_p(v)
    if (u & 1) != (y & 1):
        y = P - y
    return x, y


def derive_pt(ssid, password, identifier=b""):
    seed = hkdf_extract(ssid, password + identifier)
    u1 = int.from_bytes(hkdf_expand(seed, b"SAE Hash to Element u1 P1", 48), "big") % P
    u2 = int.from_bytes(hkdf_expand(seed, b"SAE Hash to Element u2 P2", 48), "big") % P
    return add(sswu(u1), sswu(u2))


def pwe_from_pt(pt, addr1, addr2):
    val = int.from_bytes(hm(bytes(32), max(addr1, addr2) + min(addr1, addr2)), "big")
    val = val % (N - 1) + 1
    return mul(val, pt)


def commit(pwe, rand, mask):
    """Returns (scalar, element) for the given private values."""
    scalar = (rand + mask) % N
    return scalar, neg(mul(mask, pwe))


def commit_body(scalar, element, token=b""):
    return struct.pack("<H", 19) + token + b32(scalar) + b32(element[0]) + b32(element[1])


def keys(pwe, rand, scalar, peer_scalar, peer_element):
    """Returns (kck, pmk, pmkid) or None when the shared point is the identity."""
    k = mul(rand, add(mul(peer_scalar, pwe), peer_element))
    if k is INF:
        return None
    keyseed = hm(bytes(32), b32(k[0]))
    val = (scalar + peer_scalar) % N
    out = kdf(keyseed, b"SAE KCK and PMK", b32(val), 512)
    return out[:32], out[32:], b32(val)[:16]


def confirm(kck, send_confirm, scalar, element, peer_scalar, peer_element):
    return hm(kck, struct.pack("<H", send_confirm) + b32(scalar) + b32(element[0]) + b32(element[1]) +
              b32(peer_scalar) + b32(peer_element[0]) + b32(peer_element[1]))
