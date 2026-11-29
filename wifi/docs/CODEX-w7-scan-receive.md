# w7: same-channel scan reception test

2026-11-29, SAST (UTC+02:00). Codex took over Wi-Fi at the user's request after
the w6 guided test. Claude's prior changes are retained. No commit or push.
Private captures stay outside the repository.

## Evidence checked

The w6 guided test failed all four iPhone transfers (approximately
12:49:36–12:51:46). Its channel-44 listener initially heard discovery traffic,
then lost broadcast reception after real station scans at uptime
248.36–251.49 seconds. The test's `system_profiler` status check itself caused
those scans. This is one observed occurrence, not yet an isolated reproduction.
Do not silently use that command as a passive status poll.

Later sends moved data slowly; the user deliberately cancelled two. These
cancellations are not additional unexplained failures. One separate successful
connection marked "not AWDL" is excluded from AirDrop-radio speed results.

During the overlapping packet capture (approximately 12:59:48–13:03:26), all
5,769 eligible received radio IPv6 frames matched packets delivered to awdl0.
Capture delivery uses polling, so its wall-clock timestamps cannot establish
65 ms peer-window phase. The result supports the current receive handoff for
this interval; it does not prove every peer or later session works.

The management transmit path had substantial unacknowledged traffic and
long completion delays under load. WMI credit returns were typically about
0.2 ms, whereas frame completions sometimes took hundreds of milliseconds.
Accepted/completed native packet counts matched, with no counted native
packet drops in that sample.

The bounded `monqmax` comparison ran on w6:

| SAST interval | In-flight data limit | Acknowledged radio bytes/s | No-ACK frames/s | Frames given up/s |
|---|---|---:|---:|---:|
| 13:10:54–13:11:09 | Original, 0 | 52.2 kB/s | 34.2 | 6.8 |
| 13:11:09–13:11:39 | 4 | 55.8 kB/s | 7.0 | 1.4 |
| 13:11:39–13:11:54 | Restored, 0 | 53.3 kB/s | 15.1 | 5.1 |

These are driver acknowledgement counters including radio headers, not
completed-file throughput. The limit reduces retries/completion latency but
does not explain or fix the speed ceiling. Keep `monqmax` at its original
value; w7 does not change it. The comparison restored 0, independently read
back at 13:15:52.

## Change in w7

When a running native AWDL listener shares the associated station's primary
frequency, normal Wi-Fi scans now request `WMI_SCAN_FILTER_PROMISCUOS`, the
same documented receive flag used by the existing AWDL visits. Normal scans
previously omitted it. An off-channel listener gets another promiscuous
visit after a scan; a same-channel listener has no such visit.

This is a narrow candidate repair for the observed scan-related discovery
loss. **Whether this firmware retains action-frame reception after the scan
is still unverified on hardware.** It does not create peers, change frame
formats/rates, extend scans, suppress real scan results or implement ranging.
The default AirDrop channel remains 149; same-channel startup remains opt-in.
Bluetooth, WPA3, HE/160 MHz configuration and power settings are unchanged.

- Runtime off switch: `sudo sysctl debug.qwz.nativescanpromisc=0`.
- Boot off switch: `qwzawdlscanrx=0`; removing it restores the default 1.
- Both switches affect subsequent normal scan requests. They do not undo an
  already submitted scan or promise to repair an already deaf listener.
- Marker: `w7-20261129`.
- Kext MD5: `47d452c3a47d8533bfa6061704e09a56`.
- Kext SHA-256: `ed6543be6aa73d9d8b8ae337dbb55a43296dd26ed63c2e60565990006c7e6995`.
- UUID: `9BCAD75F-95E8-39B5-AE18-090A55B98660`.

## Build-machine validation

The AirportWCN7850 build passes. Its 1,141 undefined kernel imports match w6
exactly. All 32 Wi-Fi Python checks and 19 host AWDL/WCL units pass, including
sanitizer execution. The new test executes the production admission helper,
scan setup block and actual WMI flag encoder: disabled, unavailable,
legacy, off-channel and join states retain their previous flags; eligible
active/passive scans preserve their other fields and event notifications.

The focused shell test passes syntax checks. Isolated mock runs cover normal
completion, a setting write failing after taking effect, and SIGTERM, each
with original channels 149 and 44. All restore the original channel and cell
form. The package installer is separately exercised against a mock EFI for
installation and rollback, with checksums checked at both ends.

## Hardware result: scan-related discovery loss remains

The loaded UUID matches w7. Boot time was **13:31:06.131795 SAST**. The test
ran **13:33:36–13:35:45**; the user confirms both directions failed. The blank
first response in the script was clarified afterward as a failure.

The channel/width check remained **44, 5 GHz, 160 MHz**. In the 15-second
pre-scan capture, **267 broadcast Apple AWDL PSF/MIF frames** were received.
The scan was submitted at uptime **168.885** and completed at **169.485**;
the last broadcast AWDL frame was at **168.893240**, just after submission.
No broadcast AWDL frame appears after completion in the remaining capture.
The later unicast action frames are Block Ack requests, not PSFs/MIFs, and
the native peer manager refuses them. `rxActionHanded` freezes at **874**,
while fresh timed peers fall from two to zero.

An existing unicast send continued briefly: acknowledged radio bytes rose
from 5,280,527 at **13:33:54** to 8,500,209 at **13:34:05**. This is not a
completed-file result or a clean isolated speed trial. Native logs later
show endpoint-resolution failures; they do not establish a general DNS
configuration problem.

The script restored channel **149**, cell form **0**, and the data-path
probe remained **0**. These settings were independently read back, along
with dwell/rest **100/100 ms**, dwell flags **7**, and `monqmax=0`.

Thus the w7 scan-flag candidate **fails its hardware objective**. Do not
ship it as a scan-reception fix. The proposed home-listen test in
`CODEX-w8-home-listen.md` was declined and remains uninstalled. The user
requested source research before another build; see
[the repository audit](CODEX-AWDL-repository-audit-20261129.md).

## Original w7 test protocol

`airdrop-scan-test.sh` deliberately scans once before moving the listener,
records 15 seconds on the home channel, deliberately scans again, checks
that the infrastructure channel/width remain unchanged, records reception
for another 15 seconds, then asks for one small transfer each way. It keeps
the data-path probe off and restores the original cell/form on exit. The
saved captures contain private device information; do not commit them.

This package rolls back to w6, the immediate baseline. Do not sign off
experimental.10, post-sleep recovery,
AirDrop speed or Watch unlock on the basis of these host tests.

The w6 Watch attempt at 12:52:57.829–12:53:08.718 completed BLE connection and
session token exchange, then failed native AWDL peer lookup. The late
unsupported `RANGING_ENABLE` follows the timeout; it may be cleanup and does
not prove a keyed ranging attempt began. Native Watch approval passed on
the morning boot. See the Bluetooth Watch handoff for precise timestamps.
