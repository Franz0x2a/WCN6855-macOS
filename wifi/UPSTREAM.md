# Upstream sources

| Path | From | Revision |
|---|---|---|
| `qwz/qwz.c`, `qwz/qwzreg.h`, `qwz/qwzvar.h` | OpenBSD `sys/dev/ic/` | openbsd/src 0a0964b495419288cabfc55084d7a01338753141 |
| `qwz/if_qwz_pci.c` | OpenBSD `sys/dev/pci/` | openbsd/src 0a0964b495419288cabfc55084d7a01338753141 |
| `itl80211/`, `include/` | OpenIntelWireless/itlwm | 53c51c2cdd6e4b69beb91f310d74c53422b0f8bd |
| `controller/` | OpenIntelWireless/itlwm `itlwm/` | 53c51c2cdd6e4b69beb91f310d74c53422b0f8bd |
| Per-frame extension/presence RX correction in `include/AWDLDataPayload.hpp` | retropineaple/ForbiddenItlwm | ff4b4f3ea4fbcbdcb0b1aa7bd30c85d9cf4d185b |
| `itl80211/openbsd/net80211/ieee80211_sae.c`, `itl80211/openbsd/crypto/i31.c`, `i31.h`, `ec_p256_m31.c`, `ec_p256_m31.h`, `tests/wcl_sae.cpp`, `tests/wcl_transition.cpp`, and the WPA3-Personal changes in `itl80211/openbsd/net80211/` and `airport/WCL/WCL.hpp` | retropineaple/ForbiddenItlwm, tag v0.7.0-alpha.4 | 34d344ef3254b4ec45634bce69b5eded669732ce |

The first commit in this repository holds these files unmodified, so `git diff <first commit> -- <path>` shows every local change.

## WPA3-Personal (2026-11-29)

The SAE exchange was taken from ForbiddenItlwm 0.7.0-alpha.4: its pull request 82 ("Add opt-in WPA3-Personal (SAE) support", by ann0see) and the fixes that followed it up to the tag. `ieee80211_sae.c` is OpenBSD's (Stefan Sperling, ISC) and runs on BearSSL's `i31` and `ec_p256_m31` (Thomas Pornin, MIT); the three files are unchanged. The copyright notices are kept.

What differs from ForbiddenItlwm, marked "macOS (WCN7850)" or "WPA3" in the files:

- The Qualcomm side is new: the group management key in software, protected management frames to and from the firmware (`qwz/qwz.c`, after Linux `ath12k`), and the switch (`qwz/if_qwz_pci.c`, `debug.qwz.wpa3`).
- An access point without hash-to-element is joined by hunting-and-pecking, which ForbiddenItlwm leaves out. That derivation is this project's own code (`sae/`), and this station's RSN extension element is sent only to an access point that has one with hash-to-element.
- An access point whose only PSK form is the SHA-256 one is still joined with it when this station offers no management frame protection.
- Each step of the exchange writes a line to the driver's log ring (never a key, scalar, element or password).
- `ieee80211_derive_ptk` takes ForbiddenItlwm's correction for the SHA-256 key types (its `include/PTKDerivation.hpp`: 384 bits, label without the NUL), written into the function here; `tests/test_ptk_derivation.py` checks it against that project's known answers and an independent model.
- `tests/test_sae_ported.py` builds the three unchanged files on the build machine and checks them against the standard's test vectors and an independent model.
