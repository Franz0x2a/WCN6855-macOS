# AWDL implementation audit and repair basis

2026-11-29, SAST (UTC+02:00). Requested after the w7 hardware failures and
the decision **not to install w8**. Source review and build-machine work;
no new hardware result, remote setting change, installation, commit or push.
Private captures and source snapshots are outside this repository.

## Conclusion

Use ForbiddenItlwm's **native interface plus a separate firmware radio/peer
backend** as the design reference. We already ported its native interface
from November 12; the major missing work is below that interface. Importing
its latest Intel HAL or adding its boot arguments cannot give a Qualcomm
chip the Intel firmware commands those paths require.

Two established problems take priority: broadcast discovery stops after a
station scan on the home channel, and normal AWDL sends still use the
firmware's management-command transport without a negotiated aggregated
data queue. Peer clock/plan following is a further improvement, not a
substitute for those two repairs. One independent, directly portable RX
compatibility correction was implemented during this audit, described below.

## Repositories reviewed

Links pin the inspected revision. Feature claims in other projects are
their authors' reports, not tests of this hardware. Forks sharing an AWDL
implementation are not counted as independent hardware proof.

| Repository and inspected revision | Relevant implementation and limits |
|---|---|
| [ForbiddenItlwm, a38969a](https://github.com/retropineaple/ForbiddenItlwm/tree/a38969a84e28382d3a330caabe81595635d215ef) | Native IO80211/Skywalk; Intel listener MAC/PHY, peer queues, Block Ack, election/clock, optional slot scheduler. Latest release reviewed: [0.7.0-alpha.4, 34d344e](https://github.com/retropineaple/ForbiddenItlwm/releases/tag/v0.7.0-alpha.4). Second-channel support is explicitly still experimental. |
| [RTLAirLink, 1268daa](https://github.com/xnpty/RTLAirLink/tree/1268daa37e79c86ff4096fec1380c15b982ac92f) | Realtek rtw89 AWDL VIF, persistent RX policy, per-peer data/BA, native-control bridge. Uses the legacy Apple Wi-Fi stack; its hardware commands and bridge are not a drop-in native Tahoe solution here. |
| [AirPort_RTW89, 9470f4e](https://github.com/FranciumOS-org/AirPort_RTW89/tree/9470f4eaec0d2f00ee9b799294e20e8d20305968) | Current README reports bidirectional AirDrop/Handoff on RTL8852BE, with RTLAirLink's merged implementation. This supersedes older indexed README text saying AWDL is absent. Same implementation family as the preceding row. |
| [RTL8814Native, 86b00f7](https://github.com/DrogaBox/RTL8814Native/tree/86b00f7e11981ccfcabdb85cb86704ea72aacfe4) | USB Realtek: second hardware port, scan-safe receive filters, raw/data descriptors and BA originator. Useful independent filter-lifecycle and queue reference; no Qualcomm register compatibility. |
| [AirportRTW, 87a12d3](https://github.com/souissiak1-maker/AirportRTW/tree/87a12d3141a3fdc385fd74d5c9e2d3314bddd39d) | Native ABI, bounded parsers, asynchronous radio coordinator and lifetime work. Its [current feasibility notes](https://github.com/souissiak1-maker/AirportRTW/blob/87a12d3141a3fdc385fd74d5c9e2d3314bddd39d/docs/AWDL_FEASIBILITY.md) explicitly leave the concrete hardware/data backend unfinished. Not evidence of working end-to-end AirDrop. |
| [OWL, 0ee3263](https://github.com/seemoo-lab/owl/tree/0ee3263f944ea721c355f826aa90d636d012a512) | Election, clock and channel-overlap reference; userspace active-monitor implementation. Requires hardware acknowledgements. Archived/unmaintained; GPL-3.0, used for research, no code imported into this tree. |
| [owly-macos, e0995d0](https://github.com/razvanccr/owly-macos/tree/e0995d036e2037fc031cbc7273ece29a80a57b9d) | MIT Rust protocol core and a WCN7850 kext-facing userspace daemon. Useful election/sequence-intersection reference, not a replacement for the native kext-only design. Its inherited Linux hardware table must not be mistaken for validation of this macOS backend. |
| [qwz-macos, 2b638d3](https://github.com/f0xeri/qwz-macos/tree/2b638d38beb4cded01574ad1f4fba27578473961) | Same chip family; explicitly lists AirDrop/AWDL/Continuity/Handoff as unavailable. No completed AWDL backend to transplant. |
| [AirportWCN7850, c3f75e4](https://github.com/razvanccr/AirportWCN7850/tree/c3f75e49deaeabeeb43ca1f456f4271d4cd33121) | Qualcomm/OpenBSD driver and earlier AWDL experiments. Not an equivalent of ForbiddenItlwm's mature Intel peer/aggregation backend. |
| [BroadTek, 7cca34e](https://github.com/FranciumOS-org/BroadTek/tree/7cca34ebf4f03584e08dc2196d3127ba3e19d4ef) | Bluetooth Continuity address/resolution fixes. README distinguishes working Intel Watch **prompt approval** from **untested lock-screen unlock**. Requires a helper for its key-loading design and synthesizes Intel link-ready events; neither is adopted here. |
| [Linux ath12k, 4f069ab](https://github.com/torvalds/linux/tree/4f069ab1ec243e6b60dc438772905855c60774e8/drivers/net/wireless/ath/ath12k) | Primary Qualcomm backend reference: scan/ROC lifecycle, vdevs, peers, TX and monitor rings. Does not implement Apple's AWDL. |
| [Qualcomm WLAN source distributed by OnePlus, 38d5035](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/tree/38d50357db2728300a61b6f757f2d3a09651c155/vendor/qcom/opensource/wlan) | Firmware API definitions and host command builders. Confirms filter command layouts; definitions do not prove WCN7850 firmware implements them or retains their state across scans. |

## 1. Receive-filter lifecycle: the scan failure is real

The w7 test on this hardware ran **13:33:36–13:35:45**. Before the deliberate
station scan, 267 broadcast AWDL PSF/MIF frames arrived in 15 seconds. The
scan ran at uptime **168.885–169.485 s**. The last broadcast was at
**168.893240 s**, and none arrived after completion in the capture.
`rxActionHanded` froze at 874; timed peers expired. Both user transfers
failed. Infrastructure remained on its primary channel at **160 MHz**.
See [the complete w7 evidence](CODEX-w7-scan-receive.md).

The receiver is not wholly dead: subsequent unicast Block Ack requests
arrive. Those category-3 frames are not AWDL synchronization frames, so their
refusal by the native action parser is not itself a parser fault.

Other implementations handle persistent receive state explicitly:

- Intel's [`awdlCoexMacSend`](https://github.com/retropineaple/ForbiddenItlwm/blob/a38969a84e28382d3a330caabe81595635d215ef/itlwm/hal_iwx/ItlIwx.cpp#L18296)
  programs the listener MAC's BSSID/group policy and, selectively,
  promiscuous reception. It records applied state only for a successful,
  current-generation command. On the station's channel it avoids ordinary
  promiscuous mode because that can divert infrastructure traffic.
- RTLAirLink's [`rtw89_mac_awdl_rx_fltr`](https://github.com/xnpty/RTLAirLink/blob/1268daa37e79c86ff4096fec1380c15b982ac92f/Source-Build/third_party/rtw89/mac.c#L2679)
  folds active AWDL admission into filter writes. Its [scan-completion path](https://github.com/xnpty/RTLAirLink/blob/1268daa37e79c86ff4096fec1380c15b982ac92f/Source-Build/third_party/rtw89/fw.c#L10459)
  reapplies the policy after core scan completion, before queues resume.
- RTL8814Native's [`rtw_hal_rcr_set_chk_bssid`](https://github.com/DrogaBox/RTL8814Native/blob/86b00f7e11981ccfcabdb85cb86704ea72aacfe4/Source/rtl8814au/hal/hal_com.c#L3829)
  keeps AWDL's BSSID exception active through MLME/scan transitions while
  the second port exists.

Our `qwz_mon_scan_promisc` changes **scan-time** admission. It does not own
the firmware's post-scan receive policy. The hardware failure proves that
setting this scan flag is insufficient. A reapply hook alone is not a fix
until there is an effective Qualcomm operation behind it.

Qualcomm's `WMI_VDEV_PARAM_RX_FILTER` is a **drop mask for DS/address frame
classes**, not a documented equivalent of Intel's listener group filter.
The separate PDEV promiscuous command exists, but support must be checked
against advertised firmware services and actual RX. Linux's
[`ath12k_mac_op_configure_filter`](https://github.com/torvalds/linux/blob/4f069ab1ec243e6b60dc438772905855c60774e8/drivers/net/wireless/ath/ath12k/mac.c#L11072)
only stores filter flags; it supplies no proven persistent group-reception
repair to copy. Our tree already has opt-in WMI filter experiments; sending
them by default is not justified by the existence of their enum values.

Required repair contract: one native listener owner; requested/applied/
uncertain filter state; firmware epoch and listener generation checks;
scan-completion restoration through a supported backend; teardown restores
station filtering. Verify both broadcast admission and infrastructure RX.
Neither invented scan completions nor indefinitely serving cached scans
meets this contract.

## 2. Data queues and aggregation: the principal speed difference

ForbiddenItlwm uses firmware stations and normal data queues, negotiates
Block Ack, and pauses a receiver's firmware queue while that receiver is
away. The alpha.4 completion refill change improves an **already aggregated
data path**; it is not a faster version of our WMI command transport.
See [its architecture](https://github.com/retropineaple/ForbiddenItlwm/blob/a38969a84e28382d3a330caabe81595635d215ef/docs/HOW-IT-WORKS.md)
and [release evidence](https://github.com/retropineaple/ForbiddenItlwm/releases/tag/v0.7.0-alpha.4).

RTLAirLink's [`owly_awdl_peer.inc`](https://github.com/xnpty/RTLAirLink/blob/1268daa37e79c86ff4096fec1380c15b982ac92f/Source-Build/src/compat_rtw89/owly_awdl_peer.inc#L336)
connects real per-TID BA state to the radio's AMPDU operations. RTL8814Native's
[`AWDLBaOrig.h`](https://github.com/DrogaBox/RTL8814Native/blob/86b00f7e11981ccfcabdb85cb86704ea72aacfe4/Source/AirLayer/AWDLBaOrig.h)
similarly keeps peer agreement, sequence, timeout and fallback state; its
hardware descriptors perform the actual aggregation and acknowledgements.

Our default sends are raw frames through the management WMI lane, without
TX Block Ack aggregation. `celldata` is a default-off **single-peer probe**,
not a production multi-peer backend: it creates/authorizes a firmware peer
and calls the DP TX path, but is not equivalent to negotiated QoS/BA data.
Its lifecycle improvements should be retained and extended, not discarded.

The w6 window comparison supports this distinction: reducing in-flight
frames to four reduced no-ACK/retry counts substantially but changed
acknowledged radio throughput only from roughly 52 to 56 kB/s. WMI credits
returned quickly; packet completions were slow. This is not evidence for
raising the raw PHY rate or endlessly increasing the host queue.

Required backend: real per-peer association/capability intersection, actual
stream count, bounded queues and fairness, QoS/TID sequence ownership,
ADDBA/DELBA negotiation, real firmware TX/RX BA setup, completion-driven
refill, on-air ACK accounting, and drain-before-peer/vdev deletion. Start
with one peer and ordinary data; prove that before adding AMPDU, then
multiple peers. A-MSDU packing is a later optional optimization. Preserve
the management path as an explicit fallback and keep control traffic moving.

## 3. Clock and channel plan: portable logic, hardware-specific execution

Our `buildAWDLSyncProbe` builds a self-master clock from uptime and repeats
one channel in all sixteen entries. The radio separately performs
100 ms visits/rests and destination timing holds. It does not execute the
native sixteen-slot plan or report actual availability-window transitions.

ForbiddenItlwm's older/default mode also uses its own clock and fixed
listener advertisement. Thus absence of the new scheduler alone does not
prove the current failure. Its newer optional scheduler adds
[`AWDLElection.hpp`](https://github.com/retropineaple/ForbiddenItlwm/blob/a38969a84e28382d3a330caabe81595635d215ef/include/AWDLElection.hpp),
[`AWDLSessionFollow.hpp`](https://github.com/retropineaple/ForbiddenItlwm/blob/a38969a84e28382d3a330caabe81595635d215ef/include/AWDLSessionFollow.hpp)
and actual Intel session-protection requests. The pure clock/election
logic is reusable; Intel session protection is not a Qualcomm command.
Qualcomm's existing ROC machinery provides real on-channel/end events,
but equivalent scheduling latency and firmware arbitration remain to be
established. A 10 ms timer is not proof of a 65.536 ms slot deadline.

Its [`AWDLChannelMix.hpp`](https://github.com/retropineaple/ForbiddenItlwm/blob/a38969a84e28382d3a330caabe81595635d215ef/include/AWDLChannelMix.hpp)
also distinguishes infrastructure assignments from AWDL assignments.
Counting the router's channel in a peer sequence is insufficient reason
to move AirDrop there. A manually selected channel 44 and two failed
transfers do not validate persistent same-channel operation.

Port the clock/plan code with trace replay first; then make advertisements
and native AW start/end events reflect **confirmed radio presence**. Keep
our 600 ms sparse-peer hold correction and local visit-planning work unless
evidence invalidates them. Do not replace these with older upstream limits
as a side effect of a bulk import. Preserve WPA3, HE160 and regulatory policy.

## 4. Concrete correction implemented during this audit

Upstream [ff4b4f3, November 24](https://github.com/retropineaple/ForbiddenItlwm/commit/ff4b4f3ea4fbcbdcb0b1aa7bd30c85d9cf4d185b)
fixes an independent interoperability defect. Our payload decoder required
the bytes after the AWDL LLC header to be `03 04`. They are per-frame
minimum-extension and presence fields, so valid packets with another pair
were rejected before IPv6 delivery.

Implemented in `include/AWDLDataPayload.hpp`, forwarded through
`include/AWDLDataFrame.hpp` and `QwzAWDLInterface.cpp`:

- Accept and expose those two fields; retain LLC/OUI, reserved bytes,
  EtherType, IPv6 version/exact length/MTU and outer-length checks.
- Retain address/destination checks, FCS/QoS handling, unsupported protected/
  fragmented/aggregated-frame rejection, and packet ownership.
- Boot off switch **`-qwzawdldatastrict`** restores the old `03 04` RX
  restriction. `QwzAWDLDataTiming` reports `per-frame` or
  `legacy-03-04-only`. No boot argument was changed on the machine.
- Keep TX bytes unchanged. Timing fields do not authorize peers, schedule
  the radio, adjust a clock or fabricate a ranging result.

This is **not claimed to fix the captured scan failure or the speed
ceiling**. The earlier capture matched all 5,769 eligible received radio
IPv6 packets to awdl0 delivery; the new correction covers another valid
wire case. The targeted reproducer fails against the original header and
passes against the corrected one.

Validation: all **33 Wi-Fi Python checks** and **19 host AWDL/WCL units**
pass, with the host units under ASan/UBSan. The targeted codec tests cover
all 65,536 timing-byte pairs, the strict off path with unchanged outputs on
failure, outer encapsulation, QoS/FCS-to-Ethernet delivery, truncation and
malformed framing. The Airport kext builds locally; its **1,141 kernel
imports are unchanged**. The built artifact is for offline validation;
the existing versioned w8 package was not overwritten or offered again.
Hardware validation of this correction remains outstanding.

## 5. Bluetooth and Apple Watch

No Bluetooth binary or source behavior changed during this audit. On the
w6 Watch attempt, **12:52:57.829–12:53:08.718**, BLE connection and token
exchange completed, then AWDL peer lookup timed out. The late unsupported
`RANGING_ENABLE` follows that timeout and may be cleanup, not an attempted
distance measurement. Native Watch approval had worked on the morning boot.

ForbiddenItlwm still returns Unsupported for
[`RANGING_ENABLE`, `RANGING_START`, `RANGING_CAPS` and `RANGING_AUTHENTICATE`](https://github.com/retropineaple/ForbiddenItlwm/blob/a38969a84e28382d3a330caabe81595635d215ef/ForbiddenItlwm/AirportItlwmSkywalkInterface.hpp#L217).
BroadTek's current [results table](https://github.com/FranciumOS-org/BroadTek/blob/7cca34ebf4f03584e08dc2196d3127ba3e19d4ef/README.md#L50)
does not establish lock-screen unlock either. There is no verified secure
Watch-ranging implementation in these inspected paths to port. First
restore reliable native AWDL peer discovery, then capture the real next
request. No synthetic events, key helper, security bypass or identity change.

## Work order and acceptance gates

1. **Persistent RX first:** supported Qualcomm listener/filter ownership
   across real scans, channel changes, disconnect/rejoin and recovery. Show
   continuing PSF/MIF reception and native peer refresh with station traffic
   intact; report host rejection separately from missing firmware delivery.
2. **Real data backend:** make the existing DP probe a bounded peer backend,
   prove ordinary ACKed data, then negotiated BA and completion refill.
   Compare isolated completed files both ways and cancellation latency.
3. **Actual slot plan:** integrate portable election/clock/plan logic with
   confirmed Qualcomm radio events. Replay sparse, changing and multi-peer
   schedules; verify advertised presence against the executed trace.
4. **Regression gates:** WPA3/HE160, real scanning and signal reporting,
   Instant Hotspot/rejoin, sleep/recovery, Bluetooth devices and Continuity.
   Only then package an explicitly versioned hardware test with rollback.

w7 is the last confirmed installed Wi-Fi build in this investigation.
w8's passive home-listen experiment remains default-off source and an
uninstalled archived package; it is **not** the recommended fix or next
installation request. No release or successful full repair is claimed.

Follow-up implementation: [Qualcomm radio control](CODEX-qualcomm-radio-control-20261129.md)
adds a default-off, capability-gated persistent RX controller and fresh
firmware-service diagnostics. Its local checks pass; firmware support and
RF behavior remain unverified. It is not a replacement installation request.
