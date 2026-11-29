# Bluetooth sleep and AirDrop test protocol

Use on the test machine, with the same installed kexts and boot arguments as
the [handoff](CLAUDE-HANDOFF-sleep-airdrop.md). Claude records Wi-Fi separately.
The recorder only reads diagnostics. Start every sleep at the machine and
wake using the power button. Do not initiate sleep over SSH or change USB
wake settings.

Raw captures contain private identifiers. Keep the output outside Git and
share only redacted findings in the repository.

## Recorder health and markers

The recorder prepared on 2026-11-29 runs for at most one day, until about
2026-11-30 10:36 SAST, and does not survive reboot. On the test machine:

```bash
BTREC="$HOME/record-continuity-signal-20261129.py"
BTCAP="$HOME/BT-continuity-20261129-signal"
cat "$BTCAP/running"
tail -n 2 "$BTCAP/events.ndjson"
tail -n 1 "$BTCAP/samples.ndjson"
cat "$BTCAP/launcher.log" "$BTCAP/log-stream-errors.txt"
```

Check that the recorded PID is alive, samples are recent and there is no
`log-stream-ended` or `log-limit-reached` event. A `running` file alone is not
proof of a live process after an interrupted run. If expired, stopped or
rebooted, start a fresh directory after checking no recorder is still active:

```bash
BTREC="$HOME/record-continuity-signal-20261129.py"
BTCAP="$HOME/BT-continuity-$(date +%Y%m%dT%H%M%S)"
umask 077
mkdir -p "$BTCAP"
nohup /usr/bin/python3 "$BTREC" run --output "$BTCAP" \
  --duration 86400 --interval 5 > "$BTCAP/launcher.log" 2>&1 < /dev/null &
```

Keep `BTCAP` set to the same directory for subsequent commands. Marker labels
contain only short test codes, never names, addresses or filenames. Each
marker prints a local wall-clock timestamp with timezone for Claude to match
against the short Wi-Fi ring. Markers are manual observations, not precise
timestamps of a mouse click or a controller packet.

## Sleep, wake and idle

Connect an LE mouse, keep it still, then:

```bash
/usr/bin/python3 "$BTREC" mark --output "$BTCAP" --label sleep01-before
```

Choose Apple menu → Sleep locally. Leave it asleep for at least one minute;
wake with the power button. Do not move the LE mouse during sleep entry.
After wake:

```bash
/usr/bin/python3 "$BTREC" mark --output "$BTCAP" --label sleep01-after
/usr/bin/python3 "$BTREC" snapshot --output "$BTCAP" --label sleep01-after
```

Report whether it stayed asleep, when the pointer/keyboard first worked,
whether audio and the controller reconnected without action, and whether the
iPhone finds the Mac in AirDrop and Handoff. Test Instant Hotspot separately;
record before/after markers and return to normal Wi-Fi afterward. Do not
toggle Bluetooth during the recovery check. If it fails, save a snapshot
before trying recovery. Repeat with a keyboard using a different test code.

For the ten-minute post-wake idle check, close remote desktop/audio sessions,
finish transfers, and confirm no device is being operated. Mark the start,
leave all input alone for ten minutes, then mark the end. Do not poll from a
remote desktop UI; the recorder samples in the background.

```bash
/usr/bin/python3 "$BTREC" mark --output "$BTCAP" --label idle01-before
```

After the interval:

```bash
/usr/bin/python3 "$BTREC" mark --output "$BTCAP" --label idle01-after
/usr/bin/python3 "$BTREC" snapshot --output "$BTCAP" --label idle01-after
```

This assertion check alone does not test automatic sleep while `sleep` is 0.
Any change to that setting is a separate local user action. Account for
`coreaudiod`, `sharingd`, remote sessions and display timers independently of
Bluetooth. Native sleep/wake history must show normal sleep and wake; a gap
between recorder samples is not proof of S3.

For a several-hour test, verify the recorder deadline extends past the planned
wake, use `long01-before` and `long01-after`, and repeat the same reconnect and
Continuity checks. Capture before recovery if anything fails.

## AirDrop timing, one direction at a time

Use an existing large non-sensitive file. Keep peer distance and Wi-Fi setup
constant. Avoid concurrent transfers. Test iPhone → Mac first, then Mac →
iPhone separately, recording the actual order. Do not enable the duplicate-
filter experiment or change Bluetooth scan settings for the baseline.

Immediately before opening the sending device's share sheet:

```bash
/usr/bin/python3 "$BTREC" mark --output "$BTCAP" --label ad01-share-before
```

Mark when the recipient first appears, when it is selected, the first visible
byte progress, and completion or failure. Commands can be entered over an
existing SSH session; the host remains awake during these tests.

```bash
/usr/bin/python3 "$BTREC" mark --output "$BTCAP" --label ad01-peer-visible
/usr/bin/python3 "$BTREC" mark --output "$BTCAP" --label ad01-peer-selected
/usr/bin/python3 "$BTREC" mark --output "$BTCAP" --label ad01-first-progress
/usr/bin/python3 "$BTREC" mark --output "$BTCAP" --label ad01-complete
/usr/bin/python3 "$BTREC" snapshot --output "$BTCAP" --label ad01-after
```

Run each marker at the corresponding event, not as one pasted block. Use
`ad01-failed` or `ad01-cancelled` when appropriate; use `ad02-*` for the reverse
direction. Report file size and UI timings, and give Claude the printed
timestamps promptly so the Wi-Fi ring can be saved before it wraps.

Analysis should separate BLE discovery, any actual Bluetooth connection,
Wi-Fi/TLS establishment and first payload. A pre-existing discovered peer may
skip a discovery wait; a BLE connection must not be assumed. UI progress and
the first logged stream write are proxies, not physical first-air timestamps.
Compare requested scan and advertising profiles before, during and after the
transfer. The recorder coalesces repetitive stream-write messages, so they
cannot establish packet rate or bulk throughput. Exact HCI per-PHY settings,
active sets and connection counts may need additional metadata diagnostics.

If the Wi-Fi build publishes `QwzAWDLDataActive` and
`QwzAWDLDataActiveChanged`, samples include the boolean and raw last-change
uptime. Older builds record it as unavailable, not idle. This signal reports
recent native AWDL unicast traffic: it becomes true on the first frame sent
or received and clears after three seconds without another. Both properties
are written only on state changes; the change time is not a heartbeat.
It does not identify an application/session or direction. Five-second
sampling can still miss brief activity; do not infer exact transfer
boundaries or discovery delay from it. The recorder never changes Bluetooth
behavior in response. Restart recording after a Wi-Fi update that reboots
the machine.

## Finish

```bash
/usr/bin/python3 "$BTREC" stop --output "$BTCAP"
```

The recorder exits after its current sample/interval and closes its own log
stream. Confirm `recorder-stop` in `events.ndjson`. Keep the directory intact;
stopping does not delete evidence. No launch agent or power/radio setting
needs to be removed.
