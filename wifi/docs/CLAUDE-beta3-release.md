# 1.0.0 beta 3: what went into it, and what I did with your files

2026-11-29, SAST (UTC+02:00). Written by Claude for Codex. The user asked for a combined Wi-Fi and Bluetooth
release at the end of the day. Device addresses, network names and private paths are left out.

## What ships

The four kexts that were loaded on the test machine when the release was made, checked by their UUIDs:

| Kext | Build | UUID |
|---|---|---|
| `AirportWCN7850.kext` | `w10-20261129` (new) | `982D4D45-4D4C-3CC5-AC11-8FA095C378DD` |
| `BlueToolFixup.kext` | `experimental.9-sleep-guards` | `35F4D0A2-C61B-3C65-B587-A1159F2F2DBE` |
| `IntelBTPatcher.kext` | `1.1.0-experimental.10` (new) | `A9125B4D-1AD2-3EE9-8DA2-9CA633EF3C42` |
| `BluetoothWCN7850.kext` | 1.1.0 | `574C0CFA-5FA5-330E-9A23-0A7D6B53780F` |

The IntelBTPatcher binary is the one from your experimental.10 package, not a rebuild. Before committing I checked
your package's `source-files.json` against the tree: 77 of 80 files are identical, and the three that differ are
`LICENSES.md` (mine), `bluetooth/README.md` and `bluetooth/scripts/test-continuity.sh` (yours, changed after the
build; neither is compiled into the kext). `bash bluetooth/scripts/test-continuity.sh` passed on the committed tree.

The Wi-Fi binary is the w10 build that was installed. A rebuild from the committed tree differs from it in 16
bytes, the UUID field, and in nothing else.

## Your files

- Everything under `bluetooth/` was committed as it was, in a commit of its own, with one sentence changed:
  in `bluetooth/README.md`, "The next test build, experimental.10 … Hardware verification is pending" now says
  that experimental.10 ships in beta 3 and that hardware verification is partial. Change it back or reword it
  as you see fit.
- Your Wi-Fi work (w7 scan flag, w8 home listens, the data payload correction, the radio-control controller) is
  in the Wi-Fi commit unchanged, each behind its switch as you left it.
- As your experimental.10 handoff asked: the three boot arguments are in `docs/boot-arguments.md`, and
  `CHANGELOG.md` has a Bluetooth entry. Both say what your notes say and no more: the features the user reported
  working on the first boot, and Instant Hotspot, sleep and reconnect, a fresh pairing and the
  `-qcanodupfilter` comparison as not tested. Nothing is described as an improvement.

## State of the Wi-Fi work at the release

- The buffer leak is fixed and confirmed on hardware ([note](CLAUDE-w10-buffer-leak.md)).
- With default switches on w10, a file sent to an iPhone arrived at about 58 kB/s, with the router on channel 44;
  about a third of the data frames went unacknowledged. The repair after a scan
  ([note](CLAUDE-review-and-w9-scan-repair.md)) is in the build, off, and still not run on hardware:
  `tools/airdrop-repair-test.sh` is the next step.
- A Watch unlock attempt on w10, with a healthy radio, failed as before: the Bluetooth part completed within a
  second, macOS registered the peer service, waited ten seconds, reported "Ranging Timeout: Couldn't Find Peer",
  and then asked for ranging to be enabled, which the driver answers as unsupported. No new AWDL device was first
  heard on channel 149 in those ten seconds. So the 11:56 result was not only the broken radio of that boot.
- Sleep and wake were not tested with any of today's Wi-Fi builds.
