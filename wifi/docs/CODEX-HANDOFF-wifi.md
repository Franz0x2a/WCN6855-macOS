# Wi-Fi handoff to Codex: state on 2026-11-29

Written by Claude at the user's request ("handing over remaining wifi work to codex"). Times are SAST.
Scope: everything Wi-Fi in this repository (`wifi/`), the AirDrop radio, and the Wi-Fi half of Apple Watch unlock.
Nothing here was committed or pushed. No Bluetooth file was touched. Device addresses, network names, host
addresses and paths under the home folder are left out on purpose; they are in the private notes named at the end.

## 1. The short version

- **WPA3-Personal, 802.11ax and 160 MHz work on hardware** (build w3, unchanged in w4 to w6). The user's rule:
  160 MHz is working and is not to be switched off or asked about again.
- **AirDrop with the iPhone does not work at the moment**, in either direction, on the installed build (w6) with
  every switch at its default. Four of four guided transfers failed at 12:48 to 12:52; a few kB moved, no
  transfer started.
- **Why, as far as the evidence goes:** the router moved to channel 44. On this network every Apple device heard
  spends its AirDrop schedule on channel 44 and is on 149 in **one** of 16 entries. Our AirDrop radio starts on
  149 and visits it in turns. Section 3.1 has the recorded schedules.
- **The fix direction is proven halfway:** moved to channel 44 (the station's own channel) the AirDrop radio
  started cleanly beside the 160 MHz link, the link was unaffected, and it exchanged about five times the traffic
  for 15 seconds. **Then a Wi-Fi scan ran and the radio heard no broadcast AirDrop frame again** until it was
  moved back. That is the defect to fix first. Section 3.2.
- **Two failures today were mine**, and both are traps for whoever tests next: a firmware peer left behind by a
  probe build killed the AirDrop radio for almost an hour and a half (section 3.4), and my guided test script itself triggered
  the scan that deafened round 2, by calling `system_profiler SPAirPortDataType` (section 3.2).
- **Apple Watch:** approval works; screen unlock needs the Watch to appear as an AirDrop peer and then a keyed
  ranging measurement that no driver of this family implements. The one recorded unlock failure is not valid
  evidence (the radio could not transmit then). Section 4.

## 2. State right now

### Test machine

| Item | Value |
|---|---|
| macOS | 26.7.3 (25G342) |
| Wi-Fi kext | `w6-20261129`, md5 `fc1c270875a89cfaf828c7199d18878b`, UUID `021F5B56-4A46-337D-A80A-85450C398862`, installed and booted 12:46 |
| Link | 802.11ax, channel 44, 160 MHz, 2 streams, WPA2/WPA3 Personal |
| Wi-Fi boot arguments | `itlwm_cc=US -qwzawdlnative -itlawdlnativeup -itlawdlcoexdata -itlawdlmitx -itlawdlelicit -itlwmwpa3 itlwm_he=1 -qwzhe160` |
| Switches after the test | `debug.qwz.mon` 149, `celldata` 0, `moncoexmode` 0, `nativesamechan` 0, `rangedump` 1 (until the next reboot) |
| Ethernet | down since about 09:25 today, cause not looked at; the machine is reached over Wi-Fi |

Rollback to the released kext (f2v): `install.sh --rollback` in the w3 to w6 package folders.

### Builds made today (private package folders `WCN7850-w<n>-20261129/`, each with `install.sh`, checksums, a rollback copy of f2v, and a source snapshot `w<n>-vs-6e9d284.patch` plus `w<n>-new-files.tgz`)

| Build | md5 | What it adds | Hardware |
|---|---|---|---|
| w1 | `a44e0dd9…` | WPA3 (SAE), PMF | join failed: wrong PTK derivation for SHA-256 AKMs |
| w2 | `a5478e9e…` | PTK fix | WPA3 and 802.11ax at 80 MHz work |
| w3 | `c4e217d1…` | 160 MHz | works, 2161 Mbit/s link rate; iPhone to Mac AirDrop 48 MB at 134 kB/s at 10:15 |
| w4 | `ac8dd871…` | AirDrop data-path probe (`debug.qwz.celldata`), activity property | probe ran; left a peer behind, radio dead until reboot |
| w5 | `acae8621…` | probe made safe (re-send, peer lifecycle) | never installed |
| w6 | `fc1c2708…` | w5 + same-channel option, evidence logging, log-line fix | installed; guided test failed as described here |

### Working tree

`main` is one commit ahead of `origin/main` (`6e9d284`, the SAE core, unpushed). All of today's Wi-Fi work is
uncommitted: 40 modified and 19 new files under `wifi/`, plus `CHANGELOG.md` (Unreleased), `docs/boot-arguments.md`,
`README.md` and `LICENSES.md`. `bluetooth/` holds your own uncommitted work; I did not touch it. The tree builds
and all tests pass (section 6). The source of each build can be rebuilt from the base commit and its snapshot.

## 3. AirDrop

### 3.1 Where the other devices are (new evidence, w6)

w6 logs each device's own 16-entry channel sequence when it is first heard and when it changes
(`airport: awdl0: device … its sequence …`). Recorded today with the router on channel 44, four devices:

| Sequence (one entry = one extended availability window, 65 ms) | On 44 | On 149 | Seen as |
|---|---|---|---|
| `44 0 149 0 0 0 0 0 6 0 44 0 0 0 0 0` | 2 | 1 | idle |
| `44 44 149 0 0 0 0 44 6 44 44 44 0 0 0 44` | 7 | 1 | active |
| `44 0 149 0 0 44 44 44 6 0 44 0 0 44 44 44` | 8 | 1 | active |
| `44 44 149 44 44 44 44 44 6 149 44 149 149 149 44 44` | 10 | 5 | one device, briefly, about 50 s after boot |
| `44 0 0 0 0 0 44 44 0 0 0 0 0 0 44 44` | 5 | 0 | one device, never on 149 |

On 2026-11-15, with the router on 36, the same kind of device listed 149 in up to 5 entries; the visit design and
its alignment (`include/AWDLVisitPlan.hpp`) date from then. With one entry in 16 a device is on 149 for 65 ms in
every 1.05 s. In round 1 (radio on 149, defaults) the radio sent and had acknowledged about 100 unicast frames in
80 s, and no transfer started. This fits; it is not proven to be the only cause (see 3.6).

Our own sync frames name the cell's channel in all 16 entries (`itlAWDLFixedChannel()` in
`airport/awdlnative/QwzAWDLRadio.cpp`), while the radio is really there about 45% of the time in 100 ms turns.

### 3.2 The AirDrop radio on the station's own channel: works, then goes deaf after a scan

`sudo sysctl debug.qwz.moncoexmode=1` then `sudo sysctl debug.qwz.mon=44` moves the native cell at runtime
(`qwz_mon_user_set`, `qwz_mon_gated`). With the cell on the station's channel there are no visits at all:
`qwz_mon_reap` and `qwz_mon_native_tx_ready` both test `bss frequency != cell frequency`.

What happened in round 2 of the guided test (uptime seconds, from the log ring):

| Time | Event |
|---|---|
| 236.1 | cell restarts on 5220 MHz as its own 20 MHz channel (`cell vdev 1 start freq 5220 cfreq1 5220 mode 4`); firmware accepts it beside the HE160 station |
| 236.2 | firmware reports hardware mode 5 to 0 (one MAC), see 3.5 |
| 236 to 251 | 292 AirDrop management frames and 68 data frames received (227 kB in, 161 kB out: about 15 and 11 kB/s, against 1 to 7 kB/s on 149 in round 1); station link unchanged at 160 MHz, 2161 Mbit/s |
| 248.36 to 251.49 | macOS scan, two requests (11 channels, then 28), passed to the firmware: `native scan: visits yielded; listener retained on 44`, `hw scan start -> 0` |
| 251 to 266 | **0 AirDrop management frames, 0 data frames.** The station's beacons keep arriving; `otherfreq` stays 0, so the driver is not discarding them by frequency |
| 266 to 291 | 21 management and 35 data frames in 25 s: only frames addressed to the cell's own address; every action frame among them was refused by the peer manager (`rxActionHanded` frozen at 1111) |
| 291.9 | cell moved back to 149: devices are heard again within 2 to 4 s |

So after a station scan the firmware still delivers frames addressed to the cell vdev's MAC but no longer the
broadcast frames of the AWDL BSSID, which is what discovery and synchronisation consist of. One occurrence, exact
in time, not yet reproduced deliberately.

**The scan was caused by my test script.** `airdrop-test.sh` calls `system_profiler SPAirPortDataType` to check
the link width, and that command makes macOS scan. Do not use it (or anything else that scans) while testing a
same-channel cell; read the link from the driver's own log lines instead. macOS scans by itself as well (Wi-Fi
menu, location services, background scans), so the defect is real either way.

Where to look:

- `qwz_mon_scan_hold` in `qwz/qwz_mon.c`: scans are answered from the node table while a coex cell runs
  (`debug.qwz.moncoexscan`, default 1, the K5 rule) **unless the cell is native-owned**. The native path lets
  scans through to the firmware because a visited cell recovers at its next visit. A same-channel native cell has
  no visits and nothing restores it.
- Candidate fixes, none tried: answer scans locally for a same-channel native cell as K5 did (at least while
  AirDrop data moves; `qwz_mon_native_busy` already tells the scan path when a transfer is running); bring the cell vdev up
  again after each scan completes (`qwz_scan_event` in `qwz.c`, `qwz_mon_dwell_event`); keep "visits" running to
  the home channel itself, since a visit is a scan dwell with promiscuous receive
  (`debug.qwz.moncoexdwellflags` 7) and that is what makes reception work on 149; or the firmware filters behind
  the unused monitor flags (`QWZ_MON_F_PROMISC`, `QWZ_MON_F_NRP`, `QWZ_MON_F_MNTFILTER` in `qwz/qwz_mon.h`).
- The other form of the cell on the station's channel (`debug.qwz.moncoexmode=0`: the cell vdev started on a
  copy of the station's HE160 channel setting, which includes radar channels 52 to 64) has never run. Form 1
  (its own 20 MHz channel) is the one that ran.
- w6 has `qwzawdlsamechan=1|2` / `debug.qwz.nativesamechan` (default 0) to start the cell on the station's
  channel by itself when that is 44 or 149. **Do not turn it on before the scan defect is fixed.** Note that the
  kext's property list sets `QwzAWDLPreferredChannel` 149; only a channel chosen at runtime outranks the switch
  (`mon_native_preferred_user`).

### 3.3 How the working cell is built (for orientation)

The cell (`qwz/qwz_mon.c`) is an AP-type vdev with the AWDL BSSID, HT20, flags 0x50b. Every frame leaves through
WMI management transmit at one fixed rate (`debug.qwz.monrate`, 24 Mbit/s), one completion per frame (about
1.5 ms), with a host re-send list (`debug.qwz.nativeresend`). Management frames arrive as WMI management receive
events; data frames from senders without a firmware peer arrive through the WBM error ring
(`qwz_mon_capture_wbm_msdu`); a known peer's data arrives through the normal REO path (`qwz_mon_claims_data`).
On another channel than the station's, the driver visits the cell's channel with single-channel passive scans
on the station vdev, 100 ms there and 100 ms away, all the time, whether AirDrop is in use or not; that costs
the station about 45% of its airtime. The Apple half (`airport/awdlnative/`) is ForbiddenItlwm's, ported.

### 3.4 The data-path probe (`debug.qwz.celldata`, default 0)

With it on, the device a unicast AirDrop data frame goes to becomes a firmware station of the cell's AP vdev
(peer create, receive setup, association as 802.11a or with value 2 as 802.11n 20 MHz, authorise) and its data
goes through `qwz_dp_tx`. Hardware facts (w4, cell on 149):

- The firmware accepts the whole chain and acknowledges such frames; the first four in 3 to 4 ms at 24 Mbit/s.
- 57% of about 90 frames went unacknowledged, aged up to 1 s in the firmware: its queue for the cell vdev is not
  served in step with the driver's visits, nor with the receiver's schedule.
- **Hazard:** a peer left idle is dropped by the firmware (`WMI_PEER_STA_KICKOUT`, reason 2) after about
  12.7 minutes, and from then on the firmware discards **every** frame the cell vdev sends (`utx: mgmt ok`
  frozen, `bad` climbing) until the vdev is recreated or the machine reboots. This is what killed AirDrop and
  the Watch test from 11:20 to 12:46 today. `airdrop-status.sh` in the package folders shows this state.

w5 and w6 re-send unacknowledged data-path frames, remove the peer when it is no longer used (switch off, 20 s
idle, kickout, cell stop, firmware restart), and in w6 hand the single peer slot to the device that is actually
being sent data. **None of that has run on hardware**: round 3 of the guided test was skipped. One device at a
time; a station per device is the real design (ForbiddenItlwm's speed comes from that plus Block Ack both ways).
The probe only makes sense once the cell is on a channel the receiver is on.

### 3.5 Hardware-mode events

`WMI_PDEV_HW_MODE_TRANSITION` was misread until w5 (my error since 2026-11-14). The fixed part is four words,
pdev_id first. Read that way, every event seen fits: mode 10 to 0 when the station starts, **0 to 5
(DBS_OR_SBS) when the cell starts on 149 beside the station on 44**, 5 to 0 when the cell moves onto 44, and
back. The events declare 2 vdev-to-MAC entries but `qwz_hwmode_transition_note` reads none, so which MAC each
vdev is on is still unknown (the entry tag or nesting is wrong). If the firmware really runs the 149 cell on a
second MAC, continuous reception there without visits may be possible; the 2026-11-14 experiments that
concluded otherwise were interpreted with the wrong reading. With the devices on 44 this is second priority.

### 3.6 What is not established

- Whether w4 to w6 changed anything for plain AirDrop against w3. The round-1 counters look healthy (every
  completion ok, 2 unacknowledged frames, both re-sent), but the direct check, installing w3 or f2v and
  repeating one transfer, was not made.
- Why iPhone to Mac ran at 134 kB/s at 10:15 (w3) and failed at 11:08 (w4, probe on, 64 s after boot) and at
  12:48 (w6). Bluetooth changed over the day as well; I have no evidence either way.
- The first minutes after boot: `syncBuildFailures` reaches about 790 and then stops rising.

### 3.7 What I would do next, in this order

1. Reproduce the scan defect on purpose (cell on 44, then make macOS scan, for example by opening the Wi-Fi
   menu, and watch `cell_mgmt` in the five-second `mon: coex: counters` line), then fix it and repeat.
2. With the cell staying alive on 44, one transfer each way. That is the test of the whole direction.
3. Only then the data path on 44 (`celldata=1`, then 2), a station per device, and Block Ack.
4. Stop the visits when nothing uses AirDrop; they halve the station's airtime all day.

## 4. Apple Watch unlock (Wi-Fi half)

Your handoff `bluetooth/docs/CLAUDE-HANDOFF-apple-watch.md` is correct in its reading; two additions:

- The unlock attempt at 11:56:16 to 11:56:27 ran while the cell could not transmit (3.4): ring times 2945 to
  2960 s show `mgmt ok 6482` frozen and `bad` 18601 to 18756. "Couldn't Find Peer" was certain. It has not been
  repeated on a healthy radio.
- Ring order in that attempt: ioctl 164 (`AWDL_PEER_TRAFFIC_REGISTRATION`) at 2950.090, acknowledged and
  otherwise ignored (`QwzAWDLInterface::setAWDL_PEER_TRAFFIC_REGISTRATION`); ioctl 241 (`RANGING_ENABLE`) at
  2960.107, after the timeout.

What the unlock needs from Wi-Fi: (1) the Watch in the AWDL peer list within 10 s of the Bluetooth exchange,
which depends on the cell being on the channel the Watch uses and alive; (2) ranging: `RANGING_CAPS`,
`ENABLE`, `AUTHENTICATE` (carries a key), `START`, and a measurement event (`APPLE80211_M_RANGING_MEASUREMENT_DONE`).
All answer unsupported (`noteRangingUnsupported` in `airport/AirportItlwmSkywalkInterface.cpp`); the request
structures are opaque in our headers. ForbiddenItlwm 0.7.0-alpha.4 answers unsupported too, so there is no
reference. The firmware advertises the WMI RTT service (bit 12); whether it can produce the keyed measurement
the Watch expects is unknown and I rate it unlikely.

w6 evidence for this: with `debug.qwz.rangedump=1` the first 32 bytes of an ENABLE, START or CAPS request are
logged (never AUTHENTICATE); the registration logs its service name and flag. The user's and my position, and
yours: no fabricated capability, distance or result.

## 5. Other open Wi-Fi items

- Sleep and wake on the w builds: not tested (the user deferred it). `sleep-test.sh` in the package folders
  records one cycle; the user starts sleep at the machine and wakes it with the power button.
- WPA3 with hash-to-element: no such access point was available. Throughput against a wired host: not measured.
- Hotspot joins, country code and the join lifecycle fixes of f2v: not retested on the w builds.
- `docs/install.md`: a USB map that matches by PCI bus number breaks when a PCIe device moves; not written up.
- GitHub issue #1: unanswered.
- Your three experimental.10 boot-argument rows and changelog entry: waiting for your sign-off, not added.

## 6. Building, testing, packaging

- Tests: `for t in wifi/tests/test_*.py; do python3 "$t" || break; done` (31 files) and
  `python3 wifi/tools/test_awdl.py` (19 host units). Most compile the production functions with mocks under the
  sanitizers. New today: `test_w6_evidence.py`, `test_celldata_handover.py`, extended `test_native_auto.py`;
  28 planted faults were all caught.
- Build: `PRODUCT=AirportWCN7850 bash wifi/build.sh <out dir>`. Check `nm -u` against the released kext
  (1141 imports, identical today) before anything goes on the EFI.
- A package is a folder with the kext, `MD5SUMS`/`SHA256SUMS`, `install.sh` (finds the EFI OpenCore booted from,
  keeps the replaced kext, verifies, never edits `config.plist`, never reboots; `EFI_MP=<dir>` is a test hook),
  `offload-efi-backups.sh` (the EFI partition is 197 MB), `rollback/`, and the scripts named above.
- The log ring is the I/O Registry property `QwzMacLog` (about three minutes of lines; multi-line, so read it with
  `ioreg -l -w0 | awk '/"QwzMacLog" = /{f=1} f{print} f&&/"$/{exit}'`). Timestamps are seconds since boot.
  From w6 a line may be 640 bytes and a cut line keeps its newline.
- Never enable `debug.qwz.logfile`; keep `debug.qwz.nativefmt` at 0 (firmware crashes).

## 7. The user's rules that apply to this work

- 160 MHz stays on. Do not propose turning it off.
- No commit or push unless asked; only `main`; never `git push --tags`. Run the privacy scan before a push.
  Releases get notes, are published as normal releases, and ship the exact kexts that were tested.
- Commands for the user: no `#` comments in them (their shell passes them as arguments), `/usr/bin/log` not `log`.
- The user will not boot Linux. Sleep is started by the user at the machine; never `pmset sleepnow` remotely.
- EFI: mount first, `plutil` or PlistBuddy only for `config.plist`, check free space, `sudo rm` for deletions.

## 8. Private material (not in this repository)

`WIFI-HANDOFF-TO-CODEX-20261129.md` in the private backups folder beside this repository lists the absolute
paths: the package folders and their `results/`, the recordings behind every figure above, how the test machine
is reached, the EFI helper scripts, and my session notes, which hold the day-by-day history since 2026-11-04.
