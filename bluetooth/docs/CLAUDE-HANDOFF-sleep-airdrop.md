# Bluetooth handoff: sleep and AirDrop

Updated 2026-11-29. All times below are **SAST (UTC+02:00)** on the test
machine. Claude owns Wi-Fi, including its sleep recovery and AWDL throughput.
This work changes Bluetooth diagnostic tooling and documentation only. It does
not change a kext, boot argument, power setting, USB map or wake setting.

Later update: a reboot at **11:07:08** ended the recorders from this boot.
The [Watch investigation](CLAUDE-HANDOFF-apple-watch.md) records the subsequent
w4 boot and the separate Watch diagnostic session. Earlier capture files
remain valid historical evidence, not live recorder health checks.

**Experimental.10 is partly validated, not signed off.** The user deferred
sleep and controlled AirDrop timing tests. Instant Hotspot remains untested on
this boot. The recorder and [test protocol](sleep-airdrop-test-protocol.md) are
ready for those tests; no new install or reboot is required.

## Boot and configuration

Read-only checks at **10:05:54** verified build `25G342`, booted **09:22:58**:

| Component | Running version | UUID |
|---|---|---|
| BlueToolFixup | experimental.9 | `35F4D0A2-C61B-3C65-B587-A1159F2F2DBE` |
| IntelBTPatcher | experimental.10 | `A9125B4D-1AD2-3EE9-8DA2-9CA633EF3C42` |
| BluetoothWCN7850 | 1.1.0, firmware 34151 | `574C0CFA-5FA5-330E-9A23-0A7D6B53780F` |
| Wi-Fi | w3 | `29D64523-521F-3383-B21A-4F2D87897FD5` |

Bluetooth boot arguments include `-btlfxboardid -btlfxlemask -qcaadv`.
`-qcaadvretryoff`, `-qcanodupfilter` and `-qcadupfilteroff` are absent: the new
advertising-address retry is enabled, and the duplicate-filter experiment is
off. No boot-argument change was made for this investigation. The Wi-Fi flags
reported in the handoff remain Claude's configuration.

The baseline has `QcaSleepPatchMask=7`, both sleep policies requested and the
target seen; page revision is `experimental.9-sleep-guards`. Verifier state is
1 with zero failures. HCI revision is `1.1.0-experimental.10`; two pre-enable
address submissions and zero address failures, stale retries or asynchronous
failures were published. These are routing/completion diagnostics, not proof
of controller acceptance or successful sleep.

## Task 1: experimental.10 hardware validation

| Check on this boot | Result | Evidence limit |
|---|---|---|
| iPhone discovers the Mac for AirDrop | User-reported pass | No controlled discovery latency yet |
| Handoff | User-reported pass | A received Handoff advertisement was also successfully decrypted at 10:06:19.858 |
| Instant Hotspot | Pending | User explicitly has not tested it on this boot |
| LE mouse | User-reported pass | Sleep/reconnect and fresh pairing not tested in this session |
| Keyboard | User-reported pass | Sleep/reconnect and fresh pairing not tested in this session |
| Game controller | User-reported pass | No sleep/reconnect test in this session |
| Bluetooth audio | User-reported pass | No post-wake or concurrent-load comparison yet |
| `tools/pair-mouse` | Pending | No new test reported |

The report was acknowledged with marker `features-pass-hotspot-pending` at
**10:09:25.110**. That is the acknowledgement time, not the time of each
individual user test. Do not use it as an AirDrop start timestamp. The separate
[experimental.10 handoff](CLAUDE-HANDOFF-experimental-10.md) describes the
already-built package and its host tests. Its shared changelog and three new
boot-argument rows should not imply complete hardware validation yet.

## Task 2: sleep and wake

| Requested check | Current result |
|---|---|
| a. S3 with an LE mouse/keyboard; no Bluetooth cancellation | Pending: no sleep on this boot; user deferred it |
| b. Determine whether Bluetooth causes the XH00 PME wake | Unresolved: no new sleep/wake event to correlate |
| c. USB enumeration, firmware and device/Continuity recovery after wake | Pending: no wake occurred during the capture |
| d. Ten minutes idle after wake; Bluetooth sleep assertions | Pending: observations below are awake baseline activity, not the requested idle test |
| e. Several-hour sleep and the same recovery checks | Pending |

`pmset sleep` remains **0**, so automatic sleep is disabled. During the
baseline, NVIDIA HDMI audio held a `coreaudiod` idle-sleep assertion associated
with a remote desktop session; that session also held a display assertion.
Later, `sharingd` held an AirDrop assertion. These need separate accounting
before an idle-sleep test. Nothing here establishes that automatic sleep can
already be enabled without a Bluetooth blocker.

The first capture, **10:09:04.284–10:15:23.170**, contains 76 five-second
samples. Bluetooth held no `PreventUserIdleSystemSleep` or `PreventSystemSleep`
assertion in 74 of them; `com.apple.BTStack` was present at **10:15:18.119**
and **10:15:23.170**. A second capture through **10:21:19.640** contains 71
samples, including 16 with that assertion. It clears between episodes:

| First sampled present | First sampled absent afterward |
|---|---|
| 10:15:18.119 | 10:15:31.088 |
| 10:16:01.397 | 10:16:36.765 |
| 10:17:07.078 | 10:17:22.235 |
| 10:18:17.800 | 10:18:22.850 |
| 10:18:38.000 | 10:18:53.156 |
| 10:19:18.414 | 10:19:23.465 |

These are sampling bounds, not exact assertion create/release times. There
was activity and AirDrop traffic in this period; it was not a controlled idle
test. Available daemon logs do not identify the cause of these assertions.
They neither demonstrate the old continuously refreshed type-21 bug nor rule
out a remaining idle issue. Do not suppress native connection/session
assertions on this evidence.

The awake `UserIsActive "Bluetooth LE HID Activity"` assertion is a different
assertion class. Its presence while the user operates a mouse does not show
that the experimental.9 sleep-entry guard failed. Patch mask 7 alone also
does not prove that guard ran during sleep.

All first-capture loader samples had stage 100, result 0, firmware 34151 and
`LastAttempt=match`. This is boot state, not a demonstrated wake reload. In
`kext/QcaBluetooth.cpp`, the loader queues wake work and may find firmware
already present; it can also fail to open a controller already owned by the
native stack. A previous result 0 must not be mistaken for a new successful
attempt. The recorder tracks attempt, stage, result, log and USB topology to
bound recovery time. Polling resolution is about five seconds, plus command
time; native control logs may provide finer timestamps.

Source inspection found no explicit remote-wake enable in this loader. That
does not establish whether the USB host stack arms wake. A PME from XH00 names
an ancestor with several USB devices and does not identify Bluetooth as the
source. No USB requests, firmware wake changes or USB-wake settings were
issued to investigate this. Every sleep must be started locally by the user;
the power button remains the wake method.

## Task 3: Bluetooth contribution to AirDrop

Controlled iPhone-to-Mac and Mac-to-iPhone timings are **pending**, as requested
by the user. There are no matched share-sheet, discovery, handover and first
payload markers from which to calculate those phases. Claude subsequently
identified one receive window in the existing capture, documented below;
it does not establish those discovery/connection timings.

Apple describes AirDrop discovery over BLE and peer-to-peer Wi-Fi, followed
by a TLS connection to the selected recipient. A transfer need not create a
new BLE connection to an already discovered device. Bluetooth connection
events and the Wi-Fi/TLS transfer connection therefore need separate
attribution. See [Apple Platform Security](https://support.apple.com/en-ie/guide/security-pdf/sec2261183f4/web).

Read-only daemon logs do establish these **requested profiles**:

| Observation | Native log time | Interpretation |
|---|---|---|
| Passive main scan: 30 ms / 300 ms, duplicate filter enabled | 09:23:30.459699; also seen repeatedly later | Nominal 10% scan window/interval |
| Passive main scan: 30 ms / 60 ms, duplicate filter enabled | 10:06:20.671 | Nominal 50% scan window/interval |
| Connectable advertising instance 0 at 30 ms | 10:08:10.213085 | A daemon advertising-instance setting |
| Nonconnectable instance 2 at 181.25 ms | 10:08:10.213089 | A daemon advertising-instance setting |
| Connectable instance 0 at 270 ms | 10:09:04.875520 | Native interval changes with demand |
| Nonconnectable instance 2 at 181.25 ms | 10:09:04.875531 | Same requested interval at this point |

Some native clients also request duplicate filtering disabled, while our
duplicate-filter experiment is off. Repeated configuration messages are not
time-weighted samples. Nominal duty cycle is not measured RF occupancy or the
amount of Wi-Fi airtime denied. Daemon advertising instances are not proven
simultaneous controller advertising sets. Repeated connection-complete log
messages also cannot be counted as unique active connections without matching
handles and disconnects.

The current diagnostics show extended-scan-enable traffic, but not a complete
HCI trace with all per-PHY parameters, advertising sets and live connection
handles. The prepared capture will correlate available native profiles with
transfer phases. If those details are absent, a later explicitly enabled,
metadata-only diagnostic build would be needed; the present logs cannot
answer them by inference.

Claude confirms that the Wi-Fi driver sends **no coexistence configuration**
to the firmware; firmware defaults apply. The priority selected by those
defaults is still **unknown**, including on 5 GHz. This agrees with the
earlier source inspection: the Intel-origin policy helper and WMI command/flag
declarations do not show active Qualcomm configuration or firmware readback.
Claude owns further coexistence investigation. No Wi-Fi source was changed.

There is not yet evidence to reduce scanning or advertising during a
transfer. Leave normal discovery and the duplicate-filter experiment as
configured. If a controlled capture establishes a benefit, the candidate
change should have its own off switch and use an authoritative transfer
start/end signal agreed with Claude, not merely the existence of `awdl0`.
It must preserve native requested parameters, restore them on completion,
abort, reset or sleep, and preserve HID/audio and connection handshakes.
That is a conditional proposal, not an implemented or validated fix.

## Correlation supplied by Claude

Claude reports one **iPhone → Mac** transfer from approximately
**10:16:02 to 10:22:22 SAST**, 48 MB at about 134 kB/s. There was **no Mac →
iPhone transfer** in this window. These are supplied approximate payload
times, not recorder/UI markers; no new hardware experiment was initiated by
the Bluetooth work.

In that window, the native requested passive scan profile alternates between
30/60 ms and 30/300 ms, with duplicate filtering enabled in the observed
requests. The following are native log times of observed profile changes,
not proof of the time settings reached the controller:

| SAST native log time | Requested window / interval | Nominal duty |
|---|---|---|
| 10:16:03.016391 | 30 / 60 ms | 50% |
| 10:16:18.517126 | 30 / 300 ms | 10% |
| 10:17:09.499607 | 30 / 60 ms | 50% |
| 10:17:24.502333 | 30 / 300 ms | 10% |
| 10:18:14.532860 | 30 / 60 ms | 50% |
| 10:18:29.536657 | 30 / 300 ms | 10% |
| 10:21:29.547000 | 30 / 60 ms | 50% |
| 10:21:45.046784 | 30 / 300 ms | 10% |
| 10:22:09.387058 | 30 / 60 ms | 50% |

Connectable advertising requests include 30 ms at **10:16:03.019688** and
181.25 ms at **10:16:18.407527**. Nonconnectable advertising at 181.25 ms is
also requested at **10:16:03.019699**. These are daemon settings, not measured
RF occupancy or confirmation of simultaneous HCI advertising sets.

The BTStack episode sampled at **10:16:01.397–10:16:36.765** overlaps the
reported receive start; the earlier **10:15:18.119–10:15:31.088** episode
precedes the nominal payload window. Several later episodes overlap ongoing
reception and clear between samples. This does not establish their cause or
show an idle-sleep regression. The scan trace does not show a continuously
high requested duty cycle, and does not establish that Bluetooth caused the
134 kB/s result. No scan/advertising reduction is justified yet.

Claude subsequently compared receive-rate dips at approximately
**10:16:27–10:16:32**, **10:19:07**, **10:19:27** and
**10:20:07–10:20:12 SAST** with the scan trace. None falls within an observed
50% scan episode, and the receive rate during those episodes was ordinary.
This comparison shows no correlation between the higher requested scan duty
and those dips. It gives no reason to reduce Bluetooth scanning for this
transfer; it does not measure firmware coexistence or exclude every possible
Bluetooth effect under other conditions.

The user declined the two extra Wi-Fi comparisons: 160 MHz disabled, and
longer channel visits with a 54 Mbit/s send profile. **160 MHz stays enabled.**
There are no additional transfer times or results pending from those runs.
The Bluetooth recorder does not alter any Wi-Fi test settings.

## Upcoming Wi-Fi activity signal

Claude has implemented these read-only properties in Wi-Fi source, but they
are **not yet in an installed build**. The revised contract on the
AirportWCN7850 service is:

| Property | Contract |
|---|---|
| `QwzAWDLDataActive` | Boolean: true from the first sent or received native AWDL unicast data frame until three seconds pass without one |
| `QwzAWDLDataActiveChanged` | Uptime in milliseconds of the last boolean change |

Both properties are written only when the state changes. An unchanged
last-change time is not a heartbeat failure and does not make the state
unavailable. The three-second hold replaces the earlier one-second proposal
and is intended to cover gaps while a peer is off channel.

They are **not present on the current build**. The updated Bluetooth recorder
queries by property key and records `awdlActivity.available=false` with
`reason=property-absent` in that case. It never substitutes `active=false`,
uses `awdl0` existence, or carries a previous value across missing telemetry.
A single provider with a real boolean and a nonnegative integer change time
is required before `available=true`; malformed/incomplete data, query errors
and multiple providers remain unavailable.

This is data activity, not an AirDrop session identifier or a definitive
transfer start/end signal. It does not identify an application, a discovery
phase or the direction of the traffic. Even the three-second hold can clear
during a longer gap in a transfer. The default five-second recorder polling
can still miss brief activity and transitions; the last-change value cannot
recover all intervening edges. No Bluetooth policy is driven by it. The
recorder reads the reported values without imposing its own inactivity
timeout, so this contract update requires no recorder code change or restart.

The native uptime value is stored unchanged alongside command start/end
wall-clock times. A boot-session snapshot is also saved. Converting the
uptime value to a precise wall time requires agreement on its clock source
and behavior across sleep; the recorder does not assume that contract.
Live `true`/`false` publication still needs validation after the Wi-Fi build
exists. Host tests cover both values and all unavailable cases.

Experimental.10 remains **not signed off**. Claude is correctly withholding
the three shared boot-argument rows and changelog entry until hardware
validation is complete. No Bluetooth boot argument changed in this update.

## Recorder, exact timeline and validation

New files: `tools/record-continuity.py`, `tests/continuity_recorder.py` and the
linked test protocol. `scripts/test-continuity.sh` runs the recorder test.
Only Bluetooth paths were edited. No commit, push or release was made.

| Event on 2026-11-29 | SAST time |
|---|---|
| Boot | 09:22:58 |
| Versions and initial state checked | 10:05:54 |
| Initial recorder started | 10:09:04.006 |
| Feature report acknowledged | 10:09:25.110 |
| Sleep deferred marker | 10:11:33.115 |
| First preparation recorder started | 10:15:25.745 |
| Initial recorder stopped | 10:15:28.225 |
| Locally filtered preparation recorder started | 10:21:23.084 |
| First preparation recorder stopped | 10:21:24.691 |
| Progress-coalescing recorder started | 10:23:40.520 |
| Previous preparation recorder stopped | 10:23:44.777 |
| Activity-signal-capable recorder started | 10:36:00.002 |
| Previous progress-coalescing recorder stopped | 10:36:08.375 |

The current recorder is running on the test machine with output directory
`$HOME/BT-continuity-20261129-signal`. Its copied script is
`$HOME/record-continuity-signal-20261129.py`, SHA-256
`375c01cdffb5465d6329e98f0974854abbf28e423c86dfbddfe88fe22b33dbb2`;
the target copy was verified. It is bounded to one day, nominally until
**2026-11-30 10:36:00.002 SAST**, and ends after resume if its deadline passes
during sleep. It does not survive reboot. It never initiates sleep.
The previous recorder was asked to stop at **10:36:06.781**, after the new
capture produced valid samples; the overlap preserves correlation. Earlier
capture directories remain intact. After the next Wi-Fi install/reboot,
start a fresh capture using the protocol before testing.

The recorder samples assertions, the optional AWDL activity signal and
selected registry properties, snapshots power history and USB topology, and
records native Bluetooth/power/sharing control logs. It removes unrelated
messages included by native `log stream` before saving. Identical AirDrop `Wrote`/`Streamed` progress
messages are retained at most once per five seconds per message; the first
is preserved and a coalesced count is saved on clean stop. They must not be
used as packet counts. Control-log output is capped at 512 MiB; after the cap,
registry/assertion sampling continues and a limit event is recorded. A log
stream failure is recorded but does not restart the stream automatically.
Check recorder health before a later test. Raw logs remain private, outside
Git. The recorder does not enable packet logging.

Passed on the build machine: recorder command-allowlist tests, private output
permissions, selected registry fields, local event filtering, progress
coalescing, output bounds, clean stop/stale-directory checks, Python
compilation and `git diff --check -- bluetooth`. Additional tests distinguish
missing activity telemetry from a real false value and reject incomplete,
mistyped, negative-time, ambiguous and unparsable properties. The remote
recorder started without launcher or stream errors, produced samples/control
events, and correctly recorded the current signal as absent at
**10:36:05.345** (registry read **10:36:05.394–10:36:05.406**).
The installed kexts were not rebuilt or replaced during this investigation;
host tests do not establish the deferred hardware results.
