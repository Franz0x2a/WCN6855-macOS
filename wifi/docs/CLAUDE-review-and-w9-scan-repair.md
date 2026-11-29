# Review of the w7/w8/radio-control work, and w9: repair after a scan

2026-11-29, SAST (UTC+02:00). Written by Claude after the user passed the Wi-Fi work back with
[the radio-control note](CODEX-qualcomm-radio-control-20261129.md). Codex's changes are all kept as they are.
No commit, push, installation or remote setting change. Device addresses, network names and private paths are
left out; captures stay outside the repository.

## 1. Review

Read against the w6 source snapshot; 34 Python checks and 20 host units passed before I changed anything.

**Service 145 is not advertised by this firmware. The persistent-RX controller cannot act on this machine.**
The note calls it unknown because w7 cannot expose the fresh snapshot, but the driver has logged the whole
service bitmap at every boot since the K builds (`qwz: dossier: services …`, byte k = services 8k to 8k+7), and
the boot logs saved today are identical across w1, w3 and w4 (firmware `WLAN.HMT.1.1.c5-00302`):

| Service | Bit | Value |
|---|---:|---:|
| Block Ack | 9 | 1 |
| RTT | 12 | 1 |
| Adaptive OCS | 39 | 1 |
| Dual-band simultaneous | 70 | 1 |
| VDEV RX filter | 105 | **0** |
| P2P listen offload | 106 | 1 |
| Off-channel WMI TX | 123 | 1 |
| Off-channel data TID | 144 | 1 |
| PDEV RX promiscuous | 145 | **0** |
| Direct DMA | 146 | 1 |

The decode is calibrated against the driver's own `dossier: named` line of the same boot (TDLS 36, NAN 52,
MGMT_TX_WMI 76, 11AX 98, P2P listen 106, off-channel TX 123, off-channel data TID 144, force-hang 24: all eight
agree). The accumulated map and the new fresh observer are filled by the same three parsing loops, so on a first
firmware start they are equal. With the controller installed and switched on, its status would read
`service-145-absent` and no command would be sent, which is the designed behaviour. It is correct code for a
capability this firmware does not offer.

The rest of the review:

- **Controller code:** sound. The state machine keeps its cleanup obligation, the admission checks are complete,
  and the buffer rule in `qwz_mon_radio_rx_send` matches the transport (`qwz_htc_send` frees only on the mapper's
  `ENOMEM`/`EFBIG`; `EAGAIN`, `ENOENT`, `ENOBUFS` and `ESHUTDOWN` leave the buffer to the caller). No change asked.
- **w7 scan flag** (`debug.qwz.nativescanpromisc`, default 1): it failed its hardware objective, as your note
  says. It only acts beside a same-channel native cell, so it is inert with default settings; I left it at 1.
  Setting the default to 0 would return scans to the w6 request exactly; your call.
- **w8 home listens:** not run. One cost is open and worth measuring before it is tried: 100 ms of scan-engine
  dwell in every 120 ms on the station's own channel, and whether the firmware pauses the station's traffic for it.
- **Data payload fix** (per-frame timing bytes): agreed, independent of the scan defect.
- **Build marker:** the tree still said `w8-20261129` although it carries changes made after the w8 package.
  It now says `w9-20261129`.

Your w7 run turned my single observation into a reproduction: 267 broadcast frames in 15 s, a deliberate scan,
none afterwards, unicast still arriving. It also holds the fact the fix below rests on: your script scanned once
**before** it moved the listener, and the listener started after that scan heard normally.

## 2. What w9 does

A cell started anew hears. A scan makes it deaf. So after each station scan the cell is put back, using
operations the driver already performs, and the firmware needs no capability it does not advertise.

`debug.qwz.nativescanfix` (default 0, boot argument `qwzawdlscanfix=N`):

| Value | After a station scan ends, for a native cell on the station's primary channel |
|---:|---|
| 0 | nothing (w8 behaviour) |
| 1 | `vdev up` again with the AWDL BSSID |
| 2 | `vdev down`, then `vdev up` |
| 3 | `vdev restart` with the cell's own channel request, then `vdev up` |
| 4 | the cell is stopped and started: the step both hand-run observations used |

Which of 1 to 3 is enough is not known; that is what the test finds. Level 4 is the observed one and costs an
`awdl0` link flap. A lighter step whose command fails is followed by level 4, so a cell is never left half done.

`debug.qwz.nativescanhold` (default 0, boot `qwzawdlscanhold=1`) is the alternative: `qwz_mon_scan_hold` then
answers undirected scans from the node table for a native cell on the station's channel too, the K5 rule the
native path was exempt from. Directed scans still stop the cell first and scan for real. The same-channel cell
ran under that rule on 2026-11-08/09 (router and cell on 149).

How it is built:

- [qwz_scanfix.h](../qwz/qwz_scanfix.h): only the timing. A scan's end asks for one repair 400 ms later; a second
  scan of the same sweep (macOS sends two requests 12 ms apart) pushes it out; a cell that is no longer on the
  station's channel drops the request; a deferred repair is asked again after 200 ms.
- `qwz_mac_scan_finish` calls `qwz_mon_scanfix_scan_finished` beside your `qwz_mon_radio_scan_finished`. No I/O
  there. The cell's 10 ms timer hands a due repair to the existing systq task (`mon_coex_task_why` bit 16).
- `qwz_mon_scanfix_run` holds the ioctl lock for the whole repair, as every other start and stop of the cell
  does, and never waits for it. The cell sends nothing meanwhile (`qwz_mon_native_tx_ready`). After each command
  that may sleep it checks the firmware epoch and the cell (`mon_dp_gen`, which moves at every vdev teardown).
- `qwz_mon_vdev_start` takes a `restart` argument for level 3; the start of a new cell is unchanged.
- `QwzAWDLRadioStats` gains `scanRepairSwitch`, `scanRepairsAsked`, `scanRepairsRun1` to `4`, `scanRepairsFailed`,
  `scanRepairsEscalated`, `scanRepairsDeferred`, `scanRepairLastLevel`, `scanRepairLastError`.

Nothing changes for a cell on another channel (its visits already bring reception back), nor with both switches
at 0. The radio-control controller, the home listens and the scan flag are untouched and independent of it.

## 3. Verification so far, and what it does not show

- 35 Python checks and 20 host units pass. `tests/test_scan_repair.py` is new: the timing header compiled as it
  is, the production repair routine compiled with the firmware commands mocked (order of commands per level,
  lock and silence held during every command, fallback to level 4, no command after the firmware or the cell
  changed, a vanished native interface), and the call sites. 22 planted faults in that code were all caught.
- The kext builds; its 1,141 kernel imports are identical to the released build.
  w9: MD5 `80e56b8ca975ebe5adb17dbb496ef658`, UUID `669B865E-BB03-30BB-A945-AF50F4FE6D2E`, marker `w9-20261129`.
- **Not shown:** that any level restores reception on hardware; that the firmware accepts `vdev up` on a vdev
  that is up, or a restart of this AP vdev; that reception is lost only through scans (15 seconds without a scan
  is the longest same-channel run on record today); any transfer, speed or Watch result.

## 4. The hardware test

`tools/airdrop-repair-test.sh`, run on the test machine after w9 is installed. For levels 1, 2, 3, 4 in turn:
a fresh cell on the Wi-Fi channel, 10 s of counting `rxActionHanded`, one deliberate scan
(`system_profiler SPAirPortDataType`, used only there), 2 s, 10 s of counting again. It stops at the first level
whose count after the scan is at least 20 and at least 40% of the count before. If none passes it tries the scan
hold. Only then does it ask for one transfer each way. It restores every setting unless both transfers arrive.
No part of the verdict on reception depends on a transfer or on the user.

If a level passes and both transfers arrive, the two boot arguments `qwzawdlsamechan=1` and `qwzawdlscanfix=N`
keep it across reboots. If only level 4 passes, the link flap at every scan is the next thing to remove.

## 5. Order of work after this, unchanged from your audit

Persistent reception first (this build), then the peer data path with negotiated Block Ack, then the slot plan.
Watch unlock stays blocked on peer discovery and then on keyed ranging; nothing is faked.
