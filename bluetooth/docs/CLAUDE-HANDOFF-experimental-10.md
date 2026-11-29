# Bluetooth handoff: experimental.10

Prepared 2026-11-29. Scope: Bluetooth only. Wi-Fi 6, WPA3 and Wi-Fi sleep
recovery remain with Claude. No Wi-Fi file, shared release file, NVRAM identity,
OpenCore setting or firmware wake setting was edited by this change.

## What changes

Only `IntelBTPatcher.kext` is rebuilt. Its bundle version stays at the pinned
upstream 2.5.0; its diagnostic revision becomes `1.1.0-experimental.10`.
Keep the installed BlueToolFixup experimental.9, including its tested sleep
guards, and BluetoothWCN7850 firmware loader.

- Retry a set's random advertising address before its first enable. Use the
  existing asynchronous USB chain; retain caller buffer ownership, callback
  identity, original status/length and exactly-once completion.
- Retain failed retries, isolate per-set addresses, validate full enable lists
  and stop a pending chain after reset, removal or advertising-state changes.
- Add an opt-in comparison that disables the duplicate filter in valid extended
  scan-enable requests. Preserve duration/period, legacy scans, disabled scans
  and the caller's original buffer. No native-page or event-input hook is added.
- Add configuration/counter diagnostics. No payloads or device addresses are
  published. Counters describe USB completion, not HCI acceptance or airtime.
- Strip debug metadata from the release binary so it carries no build-machine
  home paths; preserve runtime imports and symbols.

The scan comparison is experimental because the motivating report concerns
Intel's address-based filter. Qualcomm behavior and power impact are unmeasured.
Neither change is claimed to increase bulk AirDrop throughput.

## New boot arguments

| Argument | Behavior |
|---|---|
| `-qcaadvretryoff` | Turn off the new pre-enable retry |
| `-qcanodupfilter` | Enable the discovery comparison; absent by default |
| `-qcadupfilteroff` | Force that comparison off, overriding its opt-in flag |

All require existing `-qcaadv` and the existing controller/kernel/build gates.
The firmware loader, supported OS builds and experimental.9 sleep policy do
not change. The installer does not edit boot arguments.

For a later combined release, add these three rows to `docs/boot-arguments.md`
and an accurate Bluetooth entry to `CHANGELOG.md`. Those shared files are left
for the combined Wi-Fi/Bluetooth review. Do not mark hardware validation done
until results arrive.

## Files to review

Runtime:

- `bluetooth/compat/QcaBluetoothHci.hpp`: policy, bounds, per-set retry state.
- `bluetooth/compat/QcaBluetoothAsync.inc`: before-enable async phase and lifecycle.
- `bluetooth/compat/QcaBluetoothHooks.inc`: controls, sync path, diagnostics.

Validation and delivery:

- `bluetooth/tests/qca_advertising.cpp`: policy and exhaustive filter combinations.
- `bluetooth/tests/qca_advertising_hooks.cpp`: actual hook fault/lifecycle tests.
- `bluetooth/tests/qca_kernel_mock.hpp`: configurable boot flags and allocation faults.
- `bluetooth/tests/handoff_exp10.py`: one-bundle installer/rollback failures.
- `bluetooth/scripts/test-continuity.sh`: runs old and new checks.
- `bluetooth/scripts/build-intelbtpatcher.sh`: release debug-metadata stripping.
- `bluetooth/scripts/package-advertising.py`: exact Bluetooth-only worktree snapshot.
- `bluetooth/tools/install-exp10.sh`: local, checksum-verified single-bundle swap.
- `bluetooth/docs/experimental-10-advertising.md` and `bluetooth/README.md`: behavior,
  controls and hardware test procedure.

## Validation completed

- The existing HCI/async/page-verifier and experimental.9 installer suite passes.
- New tests pass with AddressSanitizer and UndefinedBehaviorSanitizer: all 65,536
  scan-enable/filter pairs, valid full-length lists and 32 tracked sets, malformed
  counts, duplicate/reserved handles, address isolation/rotation, native address
  confirmation, and reset/remove/clear behavior.
- Actual hooks pass ordering, original status/length preservation, partial
  failures, closing/removed providers, stale reset/rotation, inline callbacks,
  allocation/submission failures, switches and synchronous-copy checks.
- Experimental.10 installer tests pass install/rollback, source/plist/copy
  corruption, full EFI, failed original moves and failed replacement swaps.
  They verify the other kexts and OpenCore config remain intact.
- Release and debug IntelBTPatcher build successfully for x86_64. Release imports
  match the sealed experimental.6 binary. Existing upstream debug log-format
  warnings remain outside the new code.

## Package and hardware status

The local test package is `WCN7850-bt-exp10-20261129`; it contains the new
IntelBTPatcher, the exact sealed experimental.6 rollback, checksums, source
snapshot, Bluetooth-only patch and this handoff. Its manifest records the
source base and exact current contents, including uncommitted changes.
Its source archive excludes Wi-Fi, build products, private logs and Apple
executables; tar entries do not carry build-machine usernames.

Hardware results are pending. First test the new retry with the discovery
comparison off. Then optionally compare discovery with `-qcanodupfilter`.
Both passes need the same paired devices, AirDrop, Instant Hotspot, Handoff,
LE mouse/keyboard sleep/wake and `pair-mouse` checks. No claim of measured
improvement or regression-free hardware operation is made yet.

Nothing has been committed, pushed or published by this task. The user installs
and reboots locally. Keep Claude's concurrent Wi-Fi changes separate when
reviewing the patch and preparing any later combined release.

## Sources

- [Advertising retry](https://github.com/retropineaple/ForbiddenItlwm/commit/636db707e33aaccd5460c88b73875215c56b93b2)
- [Discovery comparison](https://github.com/retropineaple/ForbiddenItlwm/commit/4d65bffb02acd470aabfc14012a9f548645344be)
- [Reviewed release](https://github.com/retropineaple/ForbiddenItlwm/releases/tag/v0.7.0-alpha.4)

Our verified original-page ledger already covers the relevant APFS and native
page-revalidation fixes added in that release. BlueToolFixup is not replaced.
