# Experimental.10: advertising retries and scan discovery

This is a Bluetooth hardware-test build dated 2026-11-29. It changes only
IntelBTPatcher, whose `QcaContinuityRevision` becomes
`1.1.0-experimental.10`. Keep the tested BlueToolFixup experimental.9 sleep
guards, BluetoothWCN7850 firmware loader and current Wi-Fi kext installed.
Hardware results for these additions are pending.

## Advertising retry

After the existing workaround supplies a random address for an advertising
set, resend that address immediately before the first enable of that set.
An unsuccessful setup submission also leaves this retry available. A native
address command to an existing set cancels the extra retry. Addresses remain
separate for each set; only the general random address can be a fallback.
The fixed legacy-scan address is never reused for advertising.

The existing asynchronous USB request chain sends these commands in order,
then submits the original enable and completes the original caller exactly
once. Failed extra submissions leave their sets pending for a later enable;
successful extra submissions are retired only after the original enable's
full USB completion. USB success is not an HCI acknowledgement or proof of
radio advertising. An abort, removal, reset or concurrent advertising change
prevents the chain from queuing a stale enable. The synchronous path applies
the same policy.

Enable lists are length-checked before use, reject duplicate/reserved handles
and preserve the original command. Up to 32 known sets can be addressed in a
valid full-length HCI command. Public-address sets, unknown sets and disable
commands do not receive extra address commands.

This follows the purpose of ForbiddenItlwm's
[address retry change](https://github.com/retropineaple/ForbiddenItlwm/commit/636db707e33aaccd5460c88b73875215c56b93b2).
Our implementation uses the existing Qualcomm USB hook and its owned buffers.
It adds no native executable patch, event-pipe hook or synthetic event.

## Optional discovery comparison

`-qcanodupfilter` changes only `Filter_Duplicates` in a valid, enabled
LE Set Extended Scan Enable command (`0x2042`). It changes 1 or 2 to 0 in an
owned outgoing copy. The caller's buffer, scan duration, period and all other
fields remain unchanged. Disabled scans, legacy scan commands, reserved
values and invalid timing combinations pass through unchanged.

This is off by default. Intel's address-based duplicate filtering can delay
changed iPhone advertisements; Qualcomm's behavior and the effect on its
power consumption still need measurement. Test the address retry with this
comparison off first. No advertising report is discarded, invented or logged.

References:

- [Upstream discovery experiment](https://github.com/retropineaple/ForbiddenItlwm/commit/4d65bffb02acd470aabfc14012a9f548645344be)
- [Bluetooth HCI specification, LE Set Extended Scan Enable](https://www.bluetooth.com/wp-content/uploads/Files/Specification/HTML/Core-54/out/en/host-controller-interface/host-controller-interface-functional-specification.html)

## Controls

All controls are boot arguments and take effect after reboot. They require
the existing `-qcaadv` path and its verified kernel/build and controller gates.
The tested controller remains USB `0489:e10a`; supported HCI build gates
remain 25G332 and 25G342. This test package's installer targets 25G342.

| Argument | Default | Effect |
|---|---|---|
| `-qcaadvretryoff` | Absent | Disable the new pre-enable address retry; keep the earlier parameters workaround |
| `-qcanodupfilter` | Absent | Opt in to the extended-scan duplicate-filter comparison |
| `-qcadupfilteroff` | Absent | Force the discovery comparison off, even if its opt-in argument is present |

Existing `-qcaadvoff` disables the advertising path. Experimental.9's sleep
switches continue to belong to the installed BlueToolFixup; none changes here.
The installer does not edit boot arguments, NVRAM identity or wake settings.

## Diagnostics

Read the root properties after a reboot and an AirDrop discovery/send attempt:

```sh
ioreg -l -w0 -d 1 | grep -E 'QcaSleep|QcaContinuity(Revision|HciEnabled|Enable|NoDuplicate|Duplicate|ExtendedScan|LastScan|AsyncFailures|LastAsync)'
```

| Property | Meaning |
|---|---|
| `QcaContinuityEnableRetryRequested` | New address policy requested at boot |
| `QcaContinuityNoDuplicateFilterRequested` | Discovery comparison requested at boot |
| `QcaContinuityEnableAddressSubmissions` | Extra pre-enable addresses with full successful USB completion |
| `QcaContinuityEnableAddressFailures` | Extra addresses rejected, failed or completed short |
| `QcaContinuityEnableRetryStale` | Retry chains prevented from continuing after a state change |
| `QcaContinuityExtendedScanEnableCommands` | Outgoing `0x2042` requests observed |
| `QcaContinuityDuplicateFilterSubmissions` | Changed scan commands with full successful USB completion |
| `QcaContinuityLastScanEnable` | Sampled requested scan-enable value |
| `QcaContinuityLastScanFilterRequested` | Sampled original duplicate-filter value |
| `QcaContinuityLastScanDuration`, `QcaContinuityLastScanPeriod` | Sampled original HCI timing values |

Counters publish initial values, the first few occurrences and powers of two;
registry values can lag an internal count. They describe USB activity and
configuration, not received advertising payloads, HCI acceptance or faster
discovery. Existing page-verifier and sleep diagnostics remain in BlueToolFixup.

## Test and rollback

The versioned package replaces only IntelBTPatcher and includes the sealed
experimental.6 bundle for rollback. Its manifest identifies the source base,
exact source-file hashes, executable hashes, pinned dependencies and pending
hardware status. Its source archive and review patch contain Bluetooth only.
Uncommitted Bluetooth sources are captured explicitly; a source commit is
not implied. The packager builds from that snapshot and rejects source changes
during the build. Claude's Wi-Fi files are outside the snapshot.

On the target, from the transferred package directory:

```sh
shasum -a 256 -c SHA256SUMS
bash install.sh && sudo reboot
```

Start with the existing boot arguments. Check paired devices, send by AirDrop
to the iPhone before receiving anything, try Instant Hotspot and Handoff,
then verify mouse/keyboard reconnect, AirPods playback and controller input.
Keep the connected LE mouse still during manual sleep, wait at least 30 s,
then wake with the power button. Check `pmset -g log` for normal sleep and
`pmset -g assertions` for idle Bluetooth sleep assertions. Keep `pair-mouse`
in the regression checklist.

Then, if the baseline passes, compare discovery after adding
`-qcanodupfilter` locally and rebooting. Repeat the same discovery and sleep
checks. Remove that argument or add `-qcadupfilteroff` to end the comparison.

Rollback from the same package directory:

```sh
bash install.sh --rollback && sudo reboot
```

Both operations verify checksums and EFI space, back up the current bundle on
the main disk, stage a replacement, and restore the previous bundle if a swap
fails. Neither operation changes BlueToolFixup, the firmware loader, Wi-Fi or
OpenCore configuration. Installation and reboot remain local user actions.

Build-machine checks: `bash scripts/test-continuity.sh` includes the existing
HCI/page/sleep-installer tests, 65,536 scan/filter combinations, multi-set
retry policy, actual asynchronous/synchronous hooks, reset/rotation/removal,
short transfers, allocation/submission failures, inline callbacks, independent
switches and the new single-bundle installer failure/rollback tests.
These checks do not establish a hardware improvement.
