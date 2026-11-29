#!/usr/bin/env python3
"""W9: a native AirDrop cell on the station's own channel is put back after a station scan.

Hardware (w6, w7): such a cell hears the broadcast AWDL frames until the first real station scan, then only frames
addressed to its own MAC, until it is started anew. debug.qwz.nativescanfix (default 0) repairs it after each scan
at one of four strengths; debug.qwz.nativescanhold (default 0) keeps undirected scans away from the firmware instead.

Three parts: the timing decisions (qwz/qwz_scanfix.h, compiled as it is), the production repair routine with the
firmware commands mocked, and where the production code calls them. Both compiled parts run under the sanitizers.
"""
from pathlib import Path
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
read = lambda p: (root / p).read_text()
mon, qwz, sysctl, life, pci, var = (read('qwz/' + n) for n in ('qwz_mon.c', 'qwz.c', 'qwz_sysctl.cpp', 'qwz_life.h', 'if_qwz_pci.c', 'qwzvar.h'))


def function(source, name):
    m = re.search(r'^(?:static )?(?:int|void)\n' + re.escape(name) + r'\(', source, re.M)
    assert m, name
    end = source.index('{', m.end()) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[m.start():end]


def run(name, code, extra=()):
    with tempfile.TemporaryDirectory(prefix='qwz-scanfix-' + name + '-') as directory:
        path = Path(directory) / 'test.cpp'
        output = Path(directory) / 'test'
        path.write_text(code)
        subprocess.run(['xcrun', 'clang++', '-std=c++14', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined',
                        *extra, str(path), '-o', str(output)], check=True)
        subprocess.run([str(output)], check=True)


# ---------------------------------------------------------------- 1. when a repair is asked for and handed over
run('timing', r'''
#include <cassert>
#include <cstdio>
#include <cstring>
#include "qwz_scanfix.h"
int main() {
    const uint64_t ms = 1000000ULL;
    assert(QWZ_SCANFIX_SETTLE_NS == 400 * ms && QWZ_SCANFIX_RETRY_NS == 200 * ms && QWZ_SCANFIX_LEVELS == 4);
    {   // Nothing asked: nothing is ever handed over.
        qwz_scanfix_state s{};
        for (uint64_t t = 0; t < 5000 * ms; t += 10 * ms) assert(!qwz_scanfix_due(&s, 1, 0, t));
        // A scan that ends beside a cell that is not on the station's channel (or with the switch off) asks nothing.
        qwz_scanfix_scan_finished(&s, 0, 1000 * ms);
        assert(s.due_ns == 0 && s.asked == 0 && !qwz_scanfix_due(&s, 1, 0, 9000 * ms));
    }
    {   // One scan: handed over once, 400 ms after its end, not before.
        qwz_scanfix_state s{};
        qwz_scanfix_scan_finished(&s, 1, 1000 * ms);
        assert(s.asked == 1);
        for (uint64_t t = 1000 * ms; t < 1400 * ms; t += 10 * ms) assert(!qwz_scanfix_due(&s, 1, 0, t));
        assert(qwz_scanfix_due(&s, 1, 0, 1400 * ms) && s.handed == 1);
        for (uint64_t t = 1400 * ms; t < 9000 * ms; t += 10 * ms) assert(!qwz_scanfix_due(&s, 1, 0, t));
    }
    {   // macOS sends two requests in a row (12 ms apart on 2026-11-29): one repair, after the second.
        qwz_scanfix_state s{};
        qwz_scanfix_scan_finished(&s, 1, 1000 * ms);
        for (uint64_t t = 1000 * ms; t < 1012 * ms; t += 2 * ms) assert(!qwz_scanfix_due(&s, 1, 0, t));
        for (uint64_t t = 1012 * ms; t < 3500 * ms; t += 10 * ms) assert(!qwz_scanfix_due(&s, 1, 1, t));   // the second scan runs for 2.5 s
        qwz_scanfix_scan_finished(&s, 1, 3500 * ms);
        for (uint64_t t = 3500 * ms; t < 3900 * ms; t += 10 * ms) assert(!qwz_scanfix_due(&s, 1, 0, t));
        assert(qwz_scanfix_due(&s, 1, 0, 3900 * ms) && s.asked == 2 && s.handed == 1);
    }
    {   // A scan that is only asked for (not started yet) keeps the repair waiting as well; nothing is lost.
        qwz_scanfix_state s{};
        qwz_scanfix_scan_finished(&s, 1, 0);
        for (uint64_t t = 0; t < 5000 * ms; t += 10 * ms) assert(!qwz_scanfix_due(&s, 1, 1, t));
        assert(qwz_scanfix_due(&s, 1, 0, 5000 * ms));
    }
    {   // The cell left the station's channel, stopped, or the switch went to 0 before the time came: dropped for good.
        qwz_scanfix_state s{};
        qwz_scanfix_scan_finished(&s, 1, 0);
        assert(!qwz_scanfix_due(&s, 0, 0, 100 * ms) && s.due_ns == 0 && s.dropped == 1);
        assert(!qwz_scanfix_due(&s, 1, 0, 900 * ms) && s.handed == 0);
    }
    {   // While a repair runs nothing more is handed over; a scan that ends meanwhile is served afterwards.
        qwz_scanfix_state s{};
        qwz_scanfix_scan_finished(&s, 1, 0);
        assert(qwz_scanfix_due(&s, 1, 0, 400 * ms));
        s.busy = 1;
        qwz_scanfix_scan_finished(&s, 1, 450 * ms);
        for (uint64_t t = 450 * ms; t < 2000 * ms; t += 10 * ms) assert(!qwz_scanfix_due(&s, 1, 0, t));
        s.busy = 0;
        assert(qwz_scanfix_due(&s, 1, 0, 2000 * ms) && s.handed == 2);
    }
    {   // The task could not run it: asked again 200 ms later; a newer request is not shortened by that.
        qwz_scanfix_state s{};
        qwz_scanfix_scan_finished(&s, 1, 0);
        assert(qwz_scanfix_due(&s, 1, 0, 400 * ms));
        qwz_scanfix_defer(&s, 410 * ms);
        assert(s.due_ns == 610 * ms && s.deferred == 1);
        assert(!qwz_scanfix_due(&s, 1, 0, 600 * ms) && qwz_scanfix_due(&s, 1, 0, 610 * ms));
        qwz_scanfix_scan_finished(&s, 1, 700 * ms);          // due at 1100
        qwz_scanfix_defer(&s, 710 * ms);                      // must not pull it forward to 910
        assert(s.due_ns == 1100 * ms && s.deferred == 2);
    }
    {   // Levels are 0 to 4 whatever the switch holds; the bookkeeping counts by level.
        assert(qwz_scanfix_level(-7) == 0 && qwz_scanfix_level(0) == 0 && qwz_scanfix_level(3) == 3 && qwz_scanfix_level(4) == 4 && qwz_scanfix_level(99) == 4);
        qwz_scanfix_state s{};
        qwz_scanfix_ran(&s, 1, 0, 0); qwz_scanfix_ran(&s, 2, 0, 0); qwz_scanfix_ran(&s, 4, 5, 1); qwz_scanfix_ran(&s, 77, 0, 0);
        assert(s.run[1] == 1 && s.run[2] == 1 && s.run[3] == 0 && s.run[4] == 2 && s.failed == 1 && s.escalated == 1 && s.last_level == 4 && s.last_error == 0);
    }
    puts("ok: a scan's end asks for one repair, 400 ms later, after the last scan of a sweep, and never for a cell elsewhere");
}
''', ['-I' + str(root / 'qwz')])

# ---------------------------------------------------------------- 2. the production repair routine
run('repair', r'''
#include <cassert>
#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>
#include "qwz_scanfix.h"
constexpr int ATH12K_SCAN_IDLE = 0, IEEE80211_S_RUN = 4, RW_WRITE = 1, RW_NOSLEEP = 0x40;
struct ieee80211_channel { uint32_t ic_freq; };
struct ieee80211_node { ieee80211_channel *ni_chan; };
struct ieee80211com { int ic_state = IEEE80211_S_RUN; ieee80211_node *ic_bss = nullptr; bool ic_wcl_scan_requested = false; };
struct qwz_vif { uint32_t vdev_id = 1; int is_up = 1, is_started = 1; uint8_t vdev_addr[6] = {2, 0, 0, 0, 0, 9}; };
struct qwz_pdev { uint8_t pdev_id = 0; };
struct rwlock { int held = 0; };
struct qwz_softc {
    ieee80211com sc_ic;
    qwz_vif sc_monvif;
    qwz_pdev pdevs[1];
    rwlock ioctl_rwl;
    qwz_scanfix_state mon_scanfix{};
    uint8_t mon_bssid[6] = {0, 0x25, 0, 0xff, 0x94, 0x73};
    int mon_bssid_set = 1, mon_active = 1, mon_coex = 1, mon_native_owned = 1, mon_coex_setup = 0, mon_coex_halt = 0;
    int mon_native_auto = 1, mon_native_manual = 0, mon_chan = 44, dead = 0;
    uint32_t mon_freq = 5220, sc_fw_epoch = 3, mon_dp_gen = 7;
    uint64_t mon_native_pause_until_ns = 0;
    struct { int state = ATH12K_SCAN_IDLE; } scan;
};
static qwz_softc *qwz_mon_sc;
static int qwz_nativescanfix;
static uint64_t now = 5000000000ULL;
static uint64_t getnsecuptime() { return now; }
static const char *qwz_mon_native_state = "running";
using qwz_mon_native_rx_fn = void (*)();
static void rx() {}
static qwz_mon_native_rx_fn qwz_mon_native_rx = rx;
static int qwz_mon_fw_unavail(qwz_softc *sc) { return sc->dead || sc->mon_coex_halt; }
static int qwz_mon_coex_running(qwz_softc *sc) { return sc && sc->mon_active && sc->mon_coex && !sc->dead; }
static int rw_enter(rwlock *l, int flags) { assert(flags == (RW_WRITE | RW_NOSLEEP)); if (l->held) return EBUSY; l->held = 1; return 0; }
static void rw_exit(rwlock *l) { assert(l->held); l->held = 0; }
// The firmware commands: what was sent, in order, and what happens while one of them "sleeps".
static std::vector<std::string> sent;
static int fail_up, fail_down, fail_restart, fail_start;
static void (*during)(qwz_softc *);
static void command(qwz_softc *sc, const char *what) {
    assert(sc->ioctl_rwl.held && sc->mon_scanfix.busy);       // every command runs under the lock, with the cell silent
    sent.push_back(what);
    if (during) during(sc);
}
static int qwz_wmi_vdev_up(qwz_softc *sc, uint32_t vdev, uint32_t pdev, uint32_t aid, const uint8_t *bssid, uint8_t *tx, uint32_t a, uint32_t b) {
    const uint8_t awdl[] = {0, 0x25, 0, 0xff, 0x94, 0x73};
    assert(vdev == 1 && pdev == 0 && aid == 0 && !memcmp(bssid, awdl, 6) && tx == nullptr && a == 0 && b == 0);
    command(sc, "up"); return fail_up;
}
static int qwz_wmi_vdev_down(qwz_softc *sc, uint32_t vdev, uint8_t pdev) { assert(vdev == 1 && pdev == 0); command(sc, "down"); return fail_down; }
static int qwz_mon_vdev_start(qwz_softc *sc, int chan, uint32_t freq, int restart) {
    assert(chan == 44 && freq == 5220 && restart == 1); command(sc, "restart+up"); return fail_restart;
}
static void qwz_mon_stop(qwz_softc *sc) { command(sc, "stop"); sc->mon_active = sc->mon_coex = 0; sc->mon_native_owned = 0; sc->sc_monvif.is_up = 0; ++sc->mon_dp_gen; }
static int qwz_mon_start(qwz_softc *sc, int chan) {
    assert(chan == 44); command(sc, "start");
    if (!fail_start) { sc->mon_active = sc->mon_coex = 1; sc->sc_monvif.is_up = 1; }
    return fail_start;
}
''' + '\n'.join(function(mon, n) for n in ('qwz_mon_native_same_channel_up', 'qwz_mon_scanfix_scan_finished', 'qwz_mon_scanfix_run')) + r'''
static ieee80211_channel home{5220}, other{5745};
static ieee80211_node bss{&home};
static std::string list() { std::string s; for (auto &c : sent) s += (s.empty() ? "" : ",") + c; return s; }
static qwz_softc fresh() { qwz_softc sc; sc.sc_ic.ic_bss = &bss; return sc; }
static void go(qwz_softc &sc, int level) {
    qwz_mon_sc = &sc; qwz_nativescanfix = level; sent.clear(); during = nullptr;
    fail_up = fail_down = fail_restart = fail_start = 0; bss.ni_chan = &home;
}
static void settled(const qwz_softc &sc) { assert(!sc.mon_scanfix.busy && !sc.ioctl_rwl.held); }
int main() {
    {   // The four strengths, each exactly the commands it names.
        qwz_softc sc = fresh(); go(sc, 1); qwz_mon_scanfix_run(&sc);
        assert(list() == "up" && sc.mon_scanfix.run[1] == 1 && sc.mon_scanfix.failed == 0 && sc.sc_monvif.is_up == 1); settled(sc);
        sc = fresh(); go(sc, 2); qwz_mon_scanfix_run(&sc);
        assert(list() == "down,up" && sc.mon_scanfix.run[2] == 1 && sc.sc_monvif.is_up == 1); settled(sc);
        sc = fresh(); go(sc, 3); qwz_mon_scanfix_run(&sc);
        assert(list() == "restart+up" && sc.mon_scanfix.run[3] == 1); settled(sc);
        sc = fresh(); go(sc, 4); qwz_mon_scanfix_run(&sc);
        assert(list() == "stop,start" && sc.mon_scanfix.run[4] == 1 && sc.mon_scanfix.escalated == 0);
        assert(sc.mon_active && sc.mon_native_owned && !strcmp(qwz_mon_native_state, "running")); settled(sc);
        sc = fresh(); go(sc, 99); qwz_mon_scanfix_run(&sc);          // any larger value is the full restart
        assert(list() == "stop,start"); settled(sc);
    }
    {   // Off, or no cell on the station's own channel: nothing is sent, the lock is not even taken.
        qwz_softc sc = fresh(); go(sc, 0); qwz_mon_scanfix_run(&sc); assert(sent.empty()); settled(sc);
        go(sc, 2); bss.ni_chan = &other; qwz_mon_scanfix_run(&sc); assert(sent.empty() && sc.mon_scanfix.deferred == 0);
        go(sc, 2); sc.mon_native_owned = 0; qwz_mon_scanfix_run(&sc); assert(sent.empty()); sc.mon_native_owned = 1;
        go(sc, 2); sc.mon_active = 0; qwz_mon_scanfix_run(&sc); assert(sent.empty()); sc.mon_active = 1;
        go(sc, 2); sc.sc_monvif.is_up = 0; qwz_mon_scanfix_run(&sc); assert(sent.empty()); sc.sc_monvif.is_up = 1;
        go(sc, 2); sc.sc_ic.ic_state = 1; qwz_mon_scanfix_run(&sc); assert(sent.empty()); sc.sc_ic.ic_state = IEEE80211_S_RUN;
        go(sc, 2); sc.dead = 1; qwz_mon_scanfix_run(&sc); assert(sent.empty()); sc.dead = 0;
        // The same gate decides whether a scan's end asks for a repair at all.
        go(sc, 2); qwz_mon_scanfix_scan_finished(&sc); assert(sc.mon_scanfix.asked == 1 && sc.mon_scanfix.due_ns == now + QWZ_SCANFIX_SETTLE_NS);
        sc.mon_scanfix.due_ns = 0; bss.ni_chan = &other; qwz_mon_scanfix_scan_finished(&sc); assert(sc.mon_scanfix.asked == 1 && sc.mon_scanfix.due_ns == 0);
        go(sc, 0); qwz_mon_scanfix_scan_finished(&sc); assert(sc.mon_scanfix.asked == 1);
        qwz_softc elsewhere = fresh(); go(sc, 2); qwz_mon_scanfix_scan_finished(&elsewhere); assert(elsewhere.mon_scanfix.asked == 0);   // not the driver's softc
    }
    {   // Something is in the way: nothing is sent now, and it is asked again 200 ms later.
        for (int what = 0; what < 5; what++) {
            qwz_softc sc = fresh(); go(sc, 2);
            if (what == 0) sc.scan.state = 2; if (what == 1) sc.sc_ic.ic_wcl_scan_requested = true;
            if (what == 2) sc.mon_coex_setup = 1; if (what == 3) sc.ioctl_rwl.held = 1;
            if (what == 4) { sc.mon_coex_halt = 1; qwz_mon_scanfix_run(&sc); assert(sent.empty() && sc.mon_scanfix.deferred == 0); continue; }   // the cell is being stopped: dropped
            qwz_mon_scanfix_run(&sc);
            assert(sent.empty() && sc.mon_scanfix.deferred == 1 && sc.mon_scanfix.due_ns == now + QWZ_SCANFIX_RETRY_NS && !sc.mon_scanfix.busy);
            assert(sc.ioctl_rwl.held == (what == 3));          // someone else's lock is left alone
        }
    }
    {   // A lighter step whose command fails is followed by the full restart: the cell is never left half done.
        qwz_softc sc = fresh(); go(sc, 1); fail_up = EIO; qwz_mon_scanfix_run(&sc);
        assert(list() == "up,stop,start" && sc.mon_scanfix.run[4] == 1 && sc.mon_scanfix.run[1] == 0 && sc.mon_scanfix.escalated == 1 && sc.mon_active); settled(sc);
        sc = fresh(); go(sc, 2); fail_down = EIO; qwz_mon_scanfix_run(&sc);
        assert(list() == "down,stop,start" && sc.mon_scanfix.escalated == 1 && sc.sc_monvif.is_up == 1); settled(sc);
        sc = fresh(); go(sc, 3); fail_restart = ETIMEDOUT; qwz_mon_scanfix_run(&sc);
        assert(list() == "restart+up,stop,start" && sc.mon_scanfix.escalated == 1); settled(sc);
        // The restart itself failing leaves the cell stopped for the automatic start to bring back, and says so.
        sc = fresh(); go(sc, 4); fail_start = EBUSY; qwz_mon_scanfix_run(&sc);
        assert(list() == "stop,start" && !sc.mon_active && !sc.mon_native_owned && sc.mon_scanfix.failed == 1 && sc.mon_scanfix.last_error == EBUSY);
        assert(!strcmp(qwz_mon_native_state, "retrying")); settled(sc);
    }
    {   // The firmware restarted, or the cell was taken down, while a command slept: no further command.
        qwz_softc sc = fresh(); go(sc, 2); during = [](qwz_softc *s) { ++s->sc_fw_epoch; }; qwz_mon_scanfix_run(&sc);
        assert(list() == "down" && sc.mon_scanfix.failed == 1 && sc.mon_scanfix.run[2] == 1); settled(sc);
        sc = fresh(); go(sc, 2); during = [](qwz_softc *s) { ++s->mon_dp_gen; s->mon_active = 0; }; qwz_mon_scanfix_run(&sc);
        assert(list() == "down"); settled(sc);
        sc = fresh(); go(sc, 1); during = [](qwz_softc *s) { s->dead = 1; }; qwz_mon_scanfix_run(&sc);
        assert(list() == "up"); settled(sc);
        sc = fresh(); go(sc, 3); fail_restart = EIO; during = [](qwz_softc *s) { ++s->sc_fw_epoch; }; qwz_mon_scanfix_run(&sc);
        assert(list() == "restart+up"); settled(sc);              // even a failed step does not restart a cell on a new firmware
    }
    {   // The native interface went away while the restart waited for the firmware: the cell does not stay.
        qwz_softc sc = fresh(); go(sc, 4);
        during = [](qwz_softc *) { if (sent.back() == "start") qwz_mon_native_rx = nullptr; };
        qwz_mon_scanfix_run(&sc);
        assert(list() == "stop,start,stop" && !sc.mon_active && !strcmp(qwz_mon_native_state, "stopped")); settled(sc);
        qwz_mon_native_rx = rx;
        sc = fresh(); go(sc, 4); during = [](qwz_softc *s) { if (sent.back() == "start") s->mon_native_manual = 1; };
        qwz_mon_scanfix_run(&sc);
        assert(list() == "stop,start,stop"); settled(sc);
    }
    puts("ok: the repair sends exactly its level's commands under the lock, falls back to the restart, and stops when the cell or the firmware changed");
}
''', ['-I' + str(root / 'qwz')])

# ---------------------------------------------------------------- 3. where the production code calls it
finish = qwz[qwz.index('\nqwz_mac_scan_finish(struct qwz_softc *sc)\n{'):]
finish = finish[:finish.index('\n}\n')]
idle = finish.index('sc->scan.state = ATH12K_SCAN_IDLE;')
assert idle < finish.index('qwz_mon_scanfix_scan_finished(sc);') < finish.index('timeout_del(&sc->scan.timeout);')
assert finish.count('qwz_mon_scanfix_scan_finished(sc);') == 1 and qwz.count('qwz_mon_scanfix_scan_finished(') == 1
# the cell's own timer hands a due repair to the task, with the real scan state
reap = function(mon, 'qwz_mon_reap')
hand = reap[reap.index('if (qwz_scanfix_due(&sc->mon_scanfix,'):]
hand = hand[:hand.index('}') + 1]
assert 'qwz_nativescanfix > 0 && qwz_mon_native_same_channel_up(sc)' in hand
assert 'sc->scan.state != ATH12K_SCAN_IDLE || sc->sc_ic.ic_wcl_scan_requested, now)' in hand
assert '__atomic_fetch_or(&sc->mon_coex_task_why, 16, __ATOMIC_ACQ_REL);' in hand and 'task_add(systq, &sc->mon_coex_task);' in hand
task = function(mon, 'qwz_mon_coex_task_fn')
assert re.search(r'if \(\(why & 16\) && !\(why & 7\)\)[^\n]*\n\t\tqwz_mon_scanfix_run\(sc\);', task)
assert mon.count('qwz_mon_scanfix_run(sc);') == 1
# nothing is sent while a repair runs, and a new cell starts without a pending repair
ready = function(mon, 'qwz_mon_native_tx_ready')
assert 'sc->mon_coex_halt || sc->mon_scanfix.busy ||' in ready
start = function(mon, 'qwz_mon_start')
assert 'sc->mon_scanfix.due_ns = 0;' in start
# the restart variant of the cell's vdev start: the same request, no second count of a started vdev
vstart = function(mon, 'qwz_mon_vdev_start')
assert 'ret = qwz_wmi_vdev_start(sc, &arg, pdev->pdev_id, restart);' in vstart and 'if (!restart)\n\t\tsc->num_started_vdevs++;' in vstart
assert mon.count('qwz_mon_vdev_start(sc, chan, freq, 0);') == 1 and mon.count('qwz_mon_vdev_start(sc, chan, freq, 1);') == 1
# the hold: only with its switch, only for a native cell on the station's own channel
hold = function(mon, 'qwz_mon_scan_hold')
assert '(qwz_nativescanhold != 0 && sc != NULL && qwz_mon_native_same_channel_up(sc));' in hold
# both switches are off unless asked for, registered, and the boot arguments take only their documented values
assert re.search(r'^int qwz_nativescanfix = 0;', sysctl, re.M) and re.search(r'^int qwz_nativescanhold = 0;', sysctl, re.M)
for name in ('nativescanfix', 'nativescanhold'):
    assert 'sysctl_register_oid(&sysctl__debug_qwz_%s);' % name in sysctl and 'sysctl_unregister_oid(&sysctl__debug_qwz_%s);' % name in sysctl
assert 'extern int qwz_nativescanfix, qwz_nativescanhold;' in life
assert 'if (PE_parse_boot_argn("qwzawdlscanfix", &wpa3, sizeof(wpa3)) && wpa3 >= 1 && wpa3 <= 4)\n\t\t\tqwz_nativescanfix = wpa3;' in pci
assert 'qwz_nativescanhold = PE_parse_boot_argn("qwzawdlscanhold", &wpa3, sizeof(wpa3)) && wpa3 == 1;' in pci
assert 'struct qwz_scanfix_state\t mon_scanfix;' in var
print('ok: w9 scan repair')
