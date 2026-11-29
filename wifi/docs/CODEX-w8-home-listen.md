# w8: passive listens on the Wi-Fi home channel

2026-11-29, SAST (UTC+02:00). This is an opt-in hardware test, not a validated
AirDrop speed or Watch-unlock fix. No commit, push or release.

**Status: user declined installation.** The package remains uninstalled;
the source experiment stays default-off. It is not the next installation
request. The subsequent source comparison and repair basis are in
[the repository audit](CODEX-AWDL-repository-audit-20261129.md).

## Reason

w7 reproduced the discovery loss immediately after a real Wi-Fi scan on
channel 44, despite explicitly requesting promiscuous management reception
in that scan. Both user transfers failed. The exact evidence and timestamps
are in `CODEX-w7-scan-receive.md`. The working infrastructure link remained
at 160 MHz, and previously established unicast traffic continued briefly.

The existing channel-149 listener requests passive promiscuous single-channel
listens through the firmware scan engine. Those requests are normally skipped
when the listener is on the station's own frequency. w8 optionally permits
them there too, so broadcast reception no longer relies on a normal scan
leaving its receive mode enabled after completion.

## Change

- `debug.qwz.nativehomelisten=1` enables home-channel listens for a running,
  native-owned listener sharing the associated station's primary frequency.
  Default **0** keeps w7 scheduling. Boot opt-in: `qwzawdlhomelisten=1`;
  removing it or setting it to 0 restores the default.
- A home listen uses the existing `moncoexdwell`, `moncoexrest` and
  `moncoexdwellflags` settings, unchanged passive-scan command, distinct
  request/scan IDs, real firmware completion events, and station-scan drain.
- Home listens do not wait for a queued receiver's calibrated schedule:
  receive-only discovery must continue even with an empty transmit queue.
- A real station scan or pending native scan request prevents new listens.
  Once it releases ownership, the ordinary timer can resume listening.
- Turning the switch off prevents subsequent home listens; it does not
  fabricate a completion or reclaim an in-flight firmware operation.
- Other-channel visit planning remains unchanged. No data-path probe, new
  firmware command, vdev restart, RXDMA filter swap, rate change, authentication
  bypass or ranging result is added by this feature.

Bluetooth, WPA3/HE160, NVRAM identity and power settings are untouched. The
default AirDrop listener still starts on 149. w7's scan flag and off switch
remain available; its hardware failure is recorded, not treated as a pass.

## Validation and limits

The production timer/admission code is executed under ASan/UBSan for the
default-off case, disconnected/unavailable/legacy listeners, pending and
running real scans, a scan request awaiting admission, a submitting or
in-flight listen, configured rest, receive-only operation, scan completion
and resumption, and switching off without declaring a completion. The
existing tests exercise the unchanged scan drain, worker, request IDs and
other-channel alignment. All **33 Python checks and 19 host units pass**.

The Airport kext builds and has the same **1,141 kernel imports** as w7.
Build marker **w8-20261129**, UUID
`57B06288-7639-330B-B751-31EE7130D41E`, MD5
`96d662c31ca46e5bb69782582e4cf684`, SHA-256
`2eebc22b5592a4ed1aa09d47aa20046b8d273b3f369f955710738fc797ee63cd`.
The focused shell script passes syntax and isolated restoration checks for
normal completion, a failed write after taking effect and SIGTERM, with
original channels 149 and 44 and nondefault listen settings. Installer and
rollback are checked on a mock EFI before transfer.

Hardware is **pending**. The firmware may still decline to deliver broadcast
frames in a passive listen on its home channel. Effects on real Wi-Fi
latency/throughput, idle power, sleep recovery, and sustained AirDrop speed
are not established. Do not change startup channel or enable the option
persistently until the focused test passes.

## Focused test

After user installation/reboot, `airdrop-home-test.sh` temporarily moves the
listener to the joined Wi-Fi primary, uses **100 ms listens / 20 ms rest**,
requests promiscuous reception, deliberately scans, checks that the
infrastructure channel/width are unchanged, and asks for a small transfer in
each direction. Other transfers should be idle. It saves private raw samples
and timestamped counters outside the repository.

On completion/interruption it disables subsequent home listens, allows the
last 100 ms operation to end, and restores the original cell/form and all
four listen settings. No script setting survives a reboot. The supplied
rollback is the exact **w7** kext used for the preceding test.

No Watch-unlock success is claimed. Its Bluetooth connection/token exchange
already completed in the earlier capture; native AWDL peer discovery failed
before any established secure-ranging attempt. Watch approval and screen
unlock remain distinct tests.
