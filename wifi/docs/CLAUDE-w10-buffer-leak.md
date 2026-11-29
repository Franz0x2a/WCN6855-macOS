# w10: the driver leaked one network buffer per firmware command

2026-11-29, SAST (UTC+02:00). Written by Claude. One change to `wifi/qwz/qwz.c`, one new test; everything of
yours is kept as it is. No commit or push. Device addresses, network names and private paths are left out;
the captures stay outside the repository.

## What happened

The test machine lost Wi-Fi at 16:45 after 3 h 14 min of uptime on w7, default switches. It had not slept: the
kernel's sleep and wake times were zero, the power log holds no sleep entry, and the driver's clock is continuous.

The log ring, in order:

1. a run of `qwz: mbuf_mclget(2048) failed: 12` and `qwz_wmi_send_scan_start_cmd: cannot allocate…`
2. `qwz: crash: ee 3 …`, `fatal firmware error`, `life: DEAD #1: RDDM`
3. every recovery attempt failing: `failed to post rx buf to pipe: 1 err: 55`, `failed to connect to HTC: 35`,
   `init failed: 35`

`netstat -mm` three quarters of an hour later: 168,559 of 172,038 clusters of 2 KB in use, 96% of the network
memory, 7,169 requests denied. A Mac of the same network after two days of uptime holds 990.

## Cause

`qwz_ce_send_done_cb` and `qwz_ce_cleanup_pipes` free `tx_data->m`. `qwz_htc_send` never stored the mbuf there,
so the completion freed `NULL` and every HTC message stayed allocated with its cluster: each WMI command and
each HTT request. It has been so since the import (`089e654`), so 1.0.0 beta 1 and beta 2 have it.

The arithmetic agrees. At the time of death the counters read `utx sent 103432` and `dwell asked 51132`, both
WMI commands, and the station adds about one a second: about 166,000 commands for about 167,000 buffers gone.
That is 14 a second with the cell on another channel than the station. A cell on the station's channel sends no
dwell requests and would last longer, not for ever.

## The fix

In `qwz_htc_send`, after `qwz_ce_send` has succeeded:

    stale = tx_data->m;
    tx_data->m = m;
    if (stale != NULL)
        m_freem(stale);

Two things about the placement:

- **Only after the send succeeded.** `qwz_ce_send` reaps completed slots itself on pipes without an interrupt,
  and can then still fail (`ESHUTDOWN`, a full ring). Had the pointer been stored before the call, such a failure
  could leave the caller freeing an mbuf the reap had already freed. On every failure the mbuf is the caller's,
  exactly as before: all seven callers free only on error (`ENOBUFS` from the HTC control message is left to its
  caller, as before).
- **A leftover is freed.** After a firmware restart the rings start again at slot 0 while slots may still hold
  messages that never completed. Such a message is freed when its slot is next used. A slot is handed out again
  only after it was reaped, so a leftover cannot be a message still in flight.

Nothing else moved. The data path does not go through HTC and was not affected by the leak.

## Verification, and what it does not show

- `tests/test_htc_send_ownership.py` compiles the production `qwz_htc_send` and `qwz_ce_send_done_cb` with a
  mock ring, mapper and allocator that counts every allocation and asserts on a second free, under ASan and
  UBSan: 24,522 messages, each freed exactly once; every failure path leaves the mbuf with the caller; a full
  ring; the reap inside the send followed by a failure; a ring reset with a message outstanding.
  Five faults planted in the two routines were each caught, the unfixed code among them.
- 37 Python checks and 20 host units pass. The kext builds with the same 1,141 kernel imports as the released one.
  w10: MD5 `014249adb253cbd9cc94385c4faecdcb`, UUID `982D4D45-4D4C-3CC5-AC11-8FA095C378DD`, marker `w10-20261129`.
- **Not shown yet:** the hardware result. The check is `netstat -mm` over an hour or more: the 2 KB cluster count
  should stay within a few hundred of its value after boot instead of rising by about 14 a second.
- **Not claimed:** that this was the cause of every earlier loss of Wi-Fi after hours of uptime. It fits them;
  none of them was captured with buffer counts.

## For your work

- w10 is w9 plus this fix: your controller, home listens and scan flag are in it unchanged, and the repair after
  a scan is still off by default.
- Any long run on a build before w10 ends this way after about three hours with the cell on channel 149. A
  result from such a run that was taken late in the uptime is worth a look at the buffer counts of its time.
- `tools/airdrop-repair-test.sh` accepts w9 and later builds.
