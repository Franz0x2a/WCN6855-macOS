# Bluetooth handoff: Apple Watch unlock and approval

2026-11-29. Times are SAST (UTC+02:00). Initial scope: Bluetooth and native
authentication diagnostics, with Claude owning Wi-Fi. The user handed Wi-Fi
to Codex after the w6 test below; subsequent work is recorded in
`../../wifi/docs/CODEX-w7-scan-receive.md`. Bluetooth binaries, pairing
material, NVRAM identity and power/wake settings remain unchanged. No commit,
push or publication was made.

The later [AWDL repository audit](../../wifi/docs/CODEX-AWDL-repository-audit-20261129.md)
compares current Intel, Realtek and Qualcomm implementations. Neither
ForbiddenItlwm's ranging handlers nor BroadTek's reported prompt-approval
result supplies verified lock-screen ranging support. No further Bluetooth
change was justified by this audit. w8 was declined and remains uninstalled.

## Latest Watch test cycle: w6 boot and repeat completed

The machine has since rebooted at **12:46:55** with Wi-Fi **w6-20261129**,
UUID `021F5B56-4A46-337D-A80A-85450C398862`. The loaded marker and UUID match
the supplied w6 package; both its kext and rollback SHA-256 checks pass on
the test machine. No additional installation or reboot was performed by
Codex. The Bluetooth UUIDs in the table below are unchanged.

Claude's follow-up identifies the previous boot's AWDL radio as rejecting
its frames, with 43,471 rejections reported in the supplied handoff. This
count has not been independently recounted here. The **11:56** native
peer-not-found timeout below remains valid evidence of the failed stage,
but does not isolate a Watch-specific Wi-Fi defect while the underlying
AWDL radio was unusable. Repeat peer discovery on a working radio before
drawing that conclusion. The separate missing secure-ranging implementation
remains an open capability question, not a promised hardware feature.

The fresh read-only baseline at **12:49:01** reports:

- AirDrop radio on channel 149, experimental data path off, 160 MHz switch
  on, ranging-request dump still off before the guided test.
- Available radio counters: **521 management frames accepted, 0 rejected**;
  **121 data frames acknowledged, 0 not acknowledged**. The status script
  reports the radio sending normally. These counters do not establish
  completed file transfers or a healthy radio for the entire later test.
- Bluetooth sleep patch mask 7, HCI continuity enabled, revision
  `1.1.0-experimental.10`.
- Nonprompting native Watch-policy eligibility passes at **12:49:01.927**.
  Actual approval has not been repeated on this boot; the earlier hardware
  approval pass belongs to the morning boot.

A fresh Bluetooth/Watch recorder started at **12:48:32.733**, output
`$HOME/BT-watch-w6-20261129T124831`, with a one-hour limit and five-second
samples. Its installed diagnostic package checksums pass. It collects
native control events and baseline state without changing the radio.

The user completed the guided test and confirms the Watch displayed
"Unlocking with Apple Watch" before failing. Results follow. The guided
script owned the temporary Wi-Fi switches, including `debug.qwz.rangedump=1`
for the subsequent Watch attempt. No boot argument was changed. Secure
measurement must remain genuine; do not fabricate a range or skip native
authentication checks.

### w6 AirDrop results

These phase times are approximate wall-clock conversions of the script's
integer uptime markers, not exact share-sheet or first-data timestamps.
Durations include time spent answering the script and are not throughput
measurements.

| Phase | Approximate SAST interval | User result |
|---|---|---|
| Channel 149, iPhone to Mac | 12:49:36–12:50:22 | Failed |
| Channel 149, Mac to iPhone | 12:50:22–12:50:50 | Failed |
| Channel 44, iPhone to Mac | 12:51:06–12:51:33 | Failed |
| Channel 44, Mac to iPhone | 12:51:33–12:51:46 | Failed |
| Experimental data path | Not run | Skipped because both channel-44 attempts failed |

Channel 44 heard 285 action frames in the script's 12-second check and kept
the infrastructure link at 160 MHz. The script returned the cell to 149 and
left `celldata=0`; at **12:53:17**, `rangedump=1` and `he160=1`.

Native logs also show a completed send at **12:50:37** over a path explicitly
marked `Current path is not AWDL`. The user confirms another device was being
used alongside the iPhone tests. This separate flow must not be counted as
an iPhone/AWDL pass or included in an iPhone speed calculation.

### w6 Watch repeat

The following times are from the live Bluetooth/Watch recorder, except the
persistent kernel ioctl result identified separately:

| Event | SAST native log time |
|---|---|
| Auto Unlock attempt starts | 12:52:57.829385 |
| BLE connection requested | 12:52:57.848468 |
| Successful outgoing LE completion | 12:52:58.106735 |
| `SharingMacAutoUnlock` connection callback | 12:52:58.119767 |
| Bluetooth reports connection ready | 12:52:58.423761 |
| Peer AWDL information received | 12:52:58.576270 |
| Authentication token received | 12:52:58.621168 |
| Peer missing from AWDL state | 12:52:58.634882 |
| AWDL reported up; peer still missing | 12:52:58.639807–12:52:58.639823 |
| Native error 138, `Ranging Timeout: Couldn't Find Peer` | 12:53:08.640533 |
| Kernel rejects `RANGING_ENABLE` (persistent-log timestamp) | 12:53:08.648169 |
| BLE disconnects during cleanup, `encrypted:1` | 12:53:08.717800 |

BLE connection callback took about **0.271 seconds** after the request.
Session information/token exchange succeeded, then the native AWDL peer
lookup timed out after about ten seconds. The Wi-Fi ring records
`wifid-assisted-discovery` registration active, then inactive at cleanup,
followed by one unsupported `setRANGING_ENABLE` and its opt-in byte dump.
No START, CAPS or AUTHENTICATE ranging request appears in this capture.
Raw request bytes stay in private evidence; their layout has not been
established and must not be guessed from the operation name.

During this attempt, successive radio counter samples show management
acceptances increasing, with **0 management rejections**. Thus the fresh
failure reproduces without the previous "every frame rejected" condition.
This does not make AWDL healthy: all four guided file transfers failed and
unicast data has unacknowledged frames. The late unsupported ENABLE may
again be cleanup; it does not establish that actual secure ranging began.

The final Bluetooth snapshot/stop was requested at **12:57:34**. The user
then handed the Wi-Fi investigation to Codex as well. The tracked Wi-Fi diff
and all 31 then-untracked Wi-Fi files were preserved privately before any
source modification. The Bluetooth binaries remain unchanged; the next
investigation compares received radio frames with their delivery to awdl0.

## Morning boot and initial findings

The user confirms the Watch unlock/apps option is enabled. The test machine
has since rebooted: **11:07:08**, with Wi-Fi **w4-20261129**, UUID
`BF67ADB6-2F92-3348-9DE3-AE41F35D5145`. The earlier sleep/AirDrop handoff
describes a different boot. Bluetooth binaries remain:

| Component | UUID |
|---|---|
| BlueToolFixup experimental.9 | `35F4D0A2-C61B-3C65-B587-A1159F2F2DBE` |
| IntelBTPatcher experimental.10 | `A9125B4D-1AD2-3EE9-8DA2-9CA633EF3C42` |
| BluetoothWCN7850 1.1.0 | `574C0CFA-5FA5-330E-9A23-0A7D6B53780F` |

At **11:28:02**, the existing sleep patch mask is 7, verifier state 1,
verification failures 0, advertising pre-enable address submissions 2 and
failures 0. Duplicate-filter experimentation remains off. These values show
the installed routes and USB-completion diagnostics, not a successful Watch
connection or unlock.

Retrospective native logs show Auto Unlock-enabled BLE peer advertisements
reaching `coreauthd`'s approval discovery at **11:27:29.575942**. Auto Unlock
state/key-management activity is also present after the screen unlock at
**11:27:27.312382**. Device identities, payloads and keychain details remain
in private captures outside Git. These observations do not identify a
completed connection to the user's Watch or prove its cryptographic setup.

A new public-API probe returned **`available=true`** for native companion-only
authentication at **11:36:09.582** on the test machine. It ran in nonprompting
preflight mode over SSH; no actual authentication was requested. The native
policy is still identified internally as `DeviceOwnerAuthenticationWithWatch`
(policy 3). This is eligibility, not authentication success.

The optional newer `LAEnvironment` companion inventory returned an empty
snapshot. Native logs at **11:36:09.580811** say `companions not supported`
for that inventory query, while the existing Watch-policy preflight succeeds.
Do not interpret the empty list as proof that the Watch is unpaired, or that
those inventory-query errors caused the unlock failure. Similarly, native
`User interaction is required` and context-cleanup cancellation messages
during the preflight are not evidence of a failed interactive Watch attempt.

## Hardware result: native Watch approval passes

The user reports that the local `watch-preflight --authenticate` attempt
worked. Native logs independently confirm an actual Watch-policy success,
beyond the earlier eligibility query:

| Event | SAST native log time |
|---|---|
| Auto Unlock attempt starts | 11:42:21.457670 |
| BLE connection requested | 11:42:21.459292 |
| Successful outgoing LE connection, status 0 | 11:42:21.766826 |
| `SharingMacAutoUnlock` BLE connection completed | 11:42:21.779825 |
| First session message received | 11:42:22.250671 |
| Session authentication token received | 11:42:24.530374 |
| `AKS Unlock succeeded` | 11:42:24.530770 |
| Session confirmation acknowledged | 11:42:24.559565 |
| Auto Unlock reports success | 11:42:24.559984 |
| LocalAuthentication returns its Watch-policy result | 11:42:24.570086 |
| Watch mechanism finishes successfully | 11:42:24.570387 |

BLE request to the named connection callback took about **0.321 seconds**;
attempt start to the native policy result took about **3.112 seconds**.
The latter includes the interactive approval and is not a measurement of
radio latency. Native session encryption processing and the accepted AKS
token/confirmation exchange are present. Peer identifiers, messages and
authentication material remain private outside Git.

This passes one genuine application-authentication test with the currently
installed Bluetooth binaries. The tool uses companion-only policy, so a
password fallback did not account for the pass. No driver change was made
to obtain this result. This does not establish lock-screen unlock,
post-S3 recovery or Watch support in every application's password dialog;
applications choose their authentication policy.

## Lock-screen comparison: the native client cancels before transport completes

The user reports only a password field after the suggested
Control–Command–Q/display-wake comparison. The recorder shows a brief native
Watch attempt that the login-window client cancels:

| Event | SAST native log time |
|---|---|
| Login window: `lock mode doesn't allow enabling auto unlock` | 11:45:43.780812 |
| Auto Unlock attempt starts | 11:45:43.809851 |
| BLE connection requested | 11:45:43.811044 |
| BLE peer found | 11:45:43.811798 |
| Login window briefly sets its Watch-unlocking message | 11:45:43.812466 |
| Login window starts deactivating the provider | 11:45:43.834375 |
| Sharing service cancels the session | 11:45:43.834782 |
| Session reports error 118, `Attempt Cancelled` | 11:45:43.834854 |
| AWDL-info send reports error -6723 | 11:45:43.835420 |
| Session reports error 103, `AWDL info exchange failed` | 11:45:43.835430 |
| Screen reports unlocked after normal login | 11:46:01.064680 |

The provider was canceled about 25 ms after the attempt started, before a
successful Watch connection was logged; the service also states it never
connected. A subsequent, fuller persistent-log capture shows the login
window's `keyPressed:` path deactivating the Watch provider and taking
`return in secure textfield` at **11:45:43.838659**. The input source is not
established. The stream and persistent captures differ by a few milliseconds;
their times should not be mixed to infer sub-millisecond ordering.

The lock-mode diagnostic alone does not prove why the client canceled, or
that all manual locks disallow Watch unlock. Keyboard/input cancellation is
also present in this comparison. The AWDL send error follows cancellation
and cannot independently establish a primary Wi-Fi failure. No
ranging-unsupported property was present in the subsequent registry query.

The test protocol has been corrected; no macOS authentication policy or
native cancellation behavior is patched or bypassed.
The immutable diagnostic package's README predates this finding; use the
updated repository procedure for the ordinary display-sleep comparison.

## Display-sleep comparison: no screen-lock attempt

The user reports that `pmset displaysleepnow` turns the display off and it
immediately wakes. Native power notifications record these intervals:

| Display off | Display on | Recorded interval |
|---|---|---|
| 11:48:27.353127 | 11:48:36.755346 | About 9.4 seconds |
| 11:48:50.145208 | 11:49:42.634686 | About 52.5 seconds |

Each on transition follows mouse/HID activity. These are display-power
notifications, not S3 sleep/wake records or measurements of what the physical
monitor displayed. At both transitions, `loginwindow` records
`shieldWindowShowing:0, lockRequestInProgress:0`; no Watch unlock session is
started in this interval. This comparison did not reach a screen lock and
therefore cannot pass or fail Watch transport.

At **11:52:01**, Spotify holds `NoDisplaySleepAssertion` / `Video Wake Lock`
and `powerd` holds `delayDisplayOff`. Bluetooth holds no assertion in that
snapshot. Those assertions concern display/idle behavior; their presence
does not prove they caused the reported immediate physical-display wake.
System idle sleep remains set to 0. The read-only native screen-lock status
at **11:53:16** reports an immediate password requirement; legacy screensaver
preference keys are absent, so their absence must not be interpreted as
password protection being off.

A controlled local screensaver comparison followed: close Spotify,
disconnect screen sharing, run `open -a ScreenSaverEngine`, wait 15 seconds,
wake with the mouse and leave the keyboard untouched for 20 seconds. It
does not request system sleep or change settings. The user reports that
Watch unlock failed; the native result is isolated below.

## Controlled screen unlock: BLE succeeds, AWDL peer/ranging fails

This attempt reached a real screen lock. Unlike the earlier comparison,
the provider stayed active long enough to connect and exchange session data.
The following times are from the persistent native-log capture:

| Event | SAST native log time |
|---|---|
| Screensaver launch requests screen lock, mode 4 | 11:56:04.180126 |
| Native screen unlock starts | 11:56:16.837126 |
| Auto Unlock attempt starts | 11:56:16.848644 |
| BLE connection requested | 11:56:16.851323 |
| Outgoing LE connection completes, status 0 | 11:56:17.378415 |
| `SharingMacAutoUnlock` connection callback completes | 11:56:17.389445 |
| Bluetooth reports the connection ready | 11:56:17.697199 |
| Peer AWDL information received | 11:56:17.820397 |
| Session authentication token received | 11:56:17.850742 |
| Peer missing from native AWDL state | 11:56:17.867058 |
| AWDL reported up | 11:56:17.871895 |
| Peer still missing from AWDL state | 11:56:17.871916 |
| Native failure 138: `Ranging Timeout: Couldn't Find Peer` | 11:56:27.869624 |
| Login window receives continuity-unlock failure | 11:56:27.870926 |
| Driver rejects `APPLE80211_IOC_RANGING_ENABLE`, `0xe00002c7` | 11:56:27.877177 |
| BLE link disconnects after failure; native log says `encrypted:1` | 11:56:27.884450 |
| First subsequent keyboard handling in login window | 11:56:45.091911 |

BLE request to connection callback took about **0.538 seconds**. The native
session receives the peer's AWDL information and authentication token about
one second after starting. The link remains present until cleanup after the
Wi-Fi-stage failure; there is no earlier BLE disconnect explaining this
timeout. The initial canceled-connection status 702 is followed by a fresh
successful connection, so it must not be presented as the final result.

The Wi-Fi ring confirms its first ranging ioctl, number 241, reached
`setRANGING_ENABLE` and was rejected as unsupported. At **11:57:00**, the
registry reports `QwzRangingUnsupportedRequests=1` and
`QwzRangingLastUnsupported="setRANGING_ENABLE"`; these properties were absent
before this test. Both the current source and installed diagnostics agree
that the setter has no implementation.

**Ordering matters:** the persistent kernel rejection is logged *after* the
peer-not-found timeout. The setter payload was not captured, so this may be
a cleanup/disable request. It is not evidence that a failed enable request
started the timeout. The earliest demonstrated Wi-Fi blocker is the peer
missing from native AWDL state; the unsupported ranging operations are a
separate implementation gap to investigate once peer discovery works.

The earlier `lock mode doesn't allow enabling auto unlock` diagnostic also
appears during screensaver startup at **11:56:04.362737**, yet an actual Watch
attempt starts later. This confirms it cannot, by itself, diagnose the cause
of an unlock failure. In the controlled attempt, keyboard handling occurs
well after the timeout and is not its trigger.

Bluetooth discovery, connection and transport of the native session data
pass this comparison. Final automatic screen unlock **fails** at the
AWDL-peer/ranging stage. This is not a pass for the complete feature or for
post-sleep Bluetooth recovery. No Bluetooth patch or boot-argument change
is justified by this result.

### Follow-up for Claude

- Correlate the **11:56:16.848644–11:56:27.884450** interval on Wi-Fi w4.
  Determine why the peer named by the received AWDL information never
  appears in the native AWDL peer state used by Auto Unlock.
- Decode the real ranging request layout and enable/disable value before
  assigning the late `setRANGING_ENABLE` rejection a causal role. Continue
  with genuine capability, start and authentication support only where
  the hardware/firmware can supply the required secure measurements.
- Retest the same local screensaver comparison after the Wi-Fi correction.
  Preserve native security checks; neither returning fake capabilities
  nor fabricating distance/authentication success is a solution.

Native session, kernel and available Wi-Fi ring captures were saved privately
outside Git, including the ring before it could roll out. No privileged
publish/reset command or Wi-Fi configuration change was used. The public
handoff deliberately excludes peer identities, addresses and payloads.

## Known Wi-Fi boundary to coordinate

Apple's documented flow uses BLE to initiate unlock and peer-to-peer Wi-Fi
for secure distance measurement. The flow can also be used for application
approvals; a successful approval does not prove that every screen-unlock
step was exercised. See [Apple Platform Security](https://support.apple.com/en-mo/guide/security/sec6ab47ebfc/web).

The current Wi-Fi source has these unimplemented methods in
[AirportItlwmSkywalkInterface.hpp](../../wifi/airport/AirportItlwmSkywalkInterface.hpp):
`getRANGING_CAPS`, `get/setRANGING_ENABLE`, `get/setRANGING_START` and
`setRANGING_AUTHENTICATE`. They call `noteRangingUnsupported`, which records
diagnostics and returns `kIOReturnUnsupported` in
[AirportItlwmSkywalkInterface.cpp](../../wifi/airport/AirportItlwmSkywalkInterface.cpp).

This is a known missing Wi-Fi operation, not proof that a particular Watch
attempt reached it. No `QwzRangingUnsupportedRequests` property was published
in the baseline query at **11:37:08**. An absent property is not a successful
ranging result or proof that no other ranging path was used. If the native
attempt reaches secure ranging, that implementation belongs with Claude;
Bluetooth changes must not manufacture distance measurements or success.

After the successful approval, the registry query at **11:42:55** still
found no published ranging-unsupported property. The approval therefore
does not demonstrate that these source stubs were invoked or that secure
Wi-Fi ranging is implemented. A generic redacted `Ranging Results` metrics
line is not a usable distance measurement. Do not attribute the successful
approval to a ranging implementation that this work did not add.

## Tools prepared and tested

- `tools/check-watch.m`: a universal arm64/x86_64 native probe. Default mode
  queries eligibility without UI. Explicit `--authenticate` requests actual
  native companion-only authentication in a local console Terminal, with
  no password fallback or protected operation. It refuses SSH/other-console
  invocation of that mode and cancels after 90 seconds. Results contain
  timestamps and native error domains/codes, not keys or identities.
- `tools/record-watch.py`: adds Auto Unlock, approval and authentication-service
  control logs to the existing read-only continuity recorder. It preserves
  the base Bluetooth/power diagnostics and does not alter the base recorder
  until explicitly run. No persistent daemon or logging policy is installed.
- `tests/watch_diagnostics.py` and the existing continuity-recorder tests:
  verify event selection, preservation of normal Bluetooth events and
  explicit wrapper activation. The regular host suite includes the new test.
- [Local test procedure](apple-watch-diagnostics.md): native approval,
  screensaver/display wake and manual lock are separate comparisons. No
  remote sleep is initiated.

The probe builds with warnings treated as errors for both architectures;
the stripped, ad-hoc signature verifies. Native preflight ran without UI on
the build machine at **11:33:52.305**. Tests pass for wrapper filtering and
base-recorder behavior, CLI argument rejection and refusal to authenticate
under SSH. Python compilation and Bluetooth diff whitespace checks pass.
These tests do not establish a hardware fix.

The versioned diagnostic package is `WCN7850-watch-diagnostics-20261129`.
Its contents were copied over SSH and every entry in `SHA256SUMS` verified on
the test machine. The probe's SHA-256 is
`9d78c994a8b31027db802abd77cf1a10c61c0c0c5e446fee941e3ee58ef7340b`.
It replaces no installed component; stopping the recorder ends the diagnostic
session without a kext rollback or reboot.

The Watch recorder started at **11:36:02.460**, output
`$HOME/BT-watch-20261129`, with a 1,800-second limit. The final snapshot was
requested at **11:58:26.299** and stop at **11:58:26.498**, after saving the
controlled attempt; the recorder finished at **11:58:30.912**. Its package is at
`$HOME/WCN7850-watch-diagnostics-20261129`. Captures remain private outside the
repository. A later test requires a fresh recording directory; a reboot
also ends recording.

## Hardware status and next step

Native Watch approval is **passed once**, with user confirmation and
correlated native connection/authentication logs. Manual-lock comparison:
password-only to the user, with native client/input cancellation before
transport completes. Display-sleep comparison did not activate a screen
lock. Controlled screensaver comparison: **Bluetooth connection/session
exchange passed; automatic unlock failed with AWDL-peer/ranging timeout**.
No system sleep was requested. S3 and post-wake regression testing remain
deferred, as in the earlier handoff.

There is no demonstrated Bluetooth correction to ship for approval: the
installed binaries already pass it. The remaining demonstrated screen-unlock
blocker belongs in Wi-Fi coordination. Existing secure authentication,
sleep guards and working peripherals remain intact. Lock-screen unlock and
experimental.10's full hardware validation are not yet signed off.
