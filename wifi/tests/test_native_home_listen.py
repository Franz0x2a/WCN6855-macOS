#!/usr/bin/env python3
"""Execute the production home-listen admission and timer scheduling branch.

The existing scan-yield tests cover the unchanged worker/scan-drain protocol.
This test proves that home listens are opt-in, yield to real scan ownership,
and do not defer receive-only discovery to queued transmit destinations.
"""
from pathlib import Path
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
mon = (root / 'qwz/qwz_mon.c').read_text()


def function(name):
    start = re.search(r'^static int\n' + name + r'\(', mon, re.M).start()
    end = mon.index('{', start) + 1
    depth = 1
    while depth:
        depth += (mon[end] == '{') - (mon[end] == '}')
        end += 1
    return mon[start:end]


start = mon.index('\tif (sc->mon_coex && qwz_moncoexdwell > 0 &&', mon.index('\nqwz_mon_reap('))
end = mon.index('\n\t{\t/* K2c', start)
tick = mon[start:end]
code = r'''
#include <cassert>
#include <cstdint>
#include <cstdio>
constexpr int IEEE80211_S_RUN=4,ATH12K_SCAN_IDLE=0,ATH12K_SCAN_STARTING=1,ATH12K_SCAN_RUNNING=2;
struct Channel {uint32_t ic_freq=5220;};
struct Node {Channel *ni_chan=nullptr;};
struct qwz_softc {
    bool mon_active=true,mon_coex=true,mon_native_owned=true,fw_initialized=true,crashed=false;
    struct {bool is_up=true;} sc_monvif;
    struct {int ic_state=IEEE80211_S_RUN;Node *ic_bss=nullptr;bool ic_wcl_scan_requested=false;} sc_ic;
    uint32_t mon_freq=5220;
    int mon_dwell_inflight=0,mon_dwell_submitting=0,mon_dwell_onchannel=0,mon_dwell_plan_ms=77;
    uint64_t mon_dwell_next_ns=0,mon_dwell_sent_ns=0;
    struct {int state=ATH12K_SCAN_IDLE;} scan;
    struct {int dwell_lost=0;} mon_stats;
    int mon_dwell_task=0;
};
static int qwz_nativehomelisten=0,qwz_moncoexdwell=100,systq=0;
static int tasks=0,plans=0,planner_result=1;
static int qwz_mon_coex_running(qwz_softc *sc) {
    return sc && sc->mon_active && sc->mon_coex && sc->fw_initialized && !sc->crashed;
}
static int qwz_mon_dwell_plan(qwz_softc *sc,uint64_t) {
    ++plans;sc->mon_dwell_plan_ms=65;return planner_result;
}
static void task_add(int,int *) {++tasks;}
''' + function('qwz_mon_home_listen') + r'''
static void tick(qwz_softc *sc,uint64_t now=1000000000) {
    if(!sc->mon_active)return;
    const int home_listen=qwz_mon_home_listen(sc);
''' + tick + r'''
}
int main() {
    Channel ch;Node bss{&ch};qwz_softc good;good.sc_ic.ic_bss=&bss;
    assert(!qwz_mon_home_listen(nullptr));tick(&good);
    assert(!tasks && !plans && !good.mon_dwell_inflight); // default off
    qwz_nativehomelisten=1;
    assert(qwz_mon_home_listen(&good));
    for(int scenario=0;scenario<11;++scenario) {
        auto sc=good;Node node=bss;sc.sc_ic.ic_bss=&node;
        switch(scenario) {
        case 0:sc.mon_active=false;break;case 1:sc.mon_coex=false;break;
        case 2:sc.mon_native_owned=false;break;case 3:sc.fw_initialized=false;break;
        case 4:sc.crashed=true;break;case 5:sc.sc_monvif.is_up=false;break;
        case 6:sc.sc_ic.ic_state=0;break;case 7:sc.sc_ic.ic_bss=nullptr;break;
        case 8:node.ni_chan=nullptr;break;case 9:sc.mon_freq=0;break;
        case 10:sc.mon_freq=5745;break;
        }
        assert(!qwz_mon_home_listen(&sc));
        if(scenario<9) {tick(&sc);assert(!tasks && !plans);}
    }
    // Real scans, requests waiting for admission, and an already submitting
    // visit keep exclusive ownership. Neither task nor peer planner is called.
    for(int scenario=0;scenario<6;++scenario) {
        auto sc=good;
        switch(scenario) {
        case 0:sc.scan.state=ATH12K_SCAN_STARTING;break;
        case 1:sc.scan.state=ATH12K_SCAN_RUNNING;break;
        case 2:sc.sc_ic.ic_wcl_scan_requested=true;break;
        case 3:sc.mon_dwell_submitting=1;break;
        case 4:sc.mon_dwell_inflight=1;sc.mon_dwell_sent_ns=900000000;break;
        case 5:sc.mon_dwell_next_ns=2000000000;break;
        }
        tick(&sc);assert(!tasks && !plans);
    }
    qwz_moncoexdwell=0;tick(&good);assert(!tasks);qwz_moncoexdwell=100;
    planner_result=0; // No known receiver/queued traffic must not suppress discovery.
    tick(&good);assert(tasks==1 && !plans && good.mon_dwell_inflight && good.mon_dwell_plan_ms==0);
    tick(&good);assert(tasks==1); // No duplicate submission while firmware owns it.
    // Completion followed by a real scan and its finish: resume listens only
    // after the scan releases ownership and the configured rest has elapsed.
    good.mon_dwell_inflight=0;good.mon_dwell_next_ns=1200000000;
    good.scan.state=ATH12K_SCAN_RUNNING;tick(&good,1500000000);assert(tasks==1);
    good.scan.state=ATH12K_SCAN_IDLE;tick(&good,1500000000);assert(tasks==2 && !plans);
    // Switching off stops subsequent home listens, without reclaiming an
    // in-flight firmware operation or declaring a fake completion.
    qwz_nativehomelisten=0;tick(&good,1600000000);
    assert(tasks==2 && good.mon_dwell_inflight);
    good.mon_dwell_inflight=0;tick(&good,1600000000);assert(tasks==2);
    // Other-channel scheduling is unchanged with either switch value.
    good.mon_freq=5745;
    for(int enabled=0;enabled<2;++enabled) {
        qwz_nativehomelisten=enabled;good.mon_dwell_inflight=0;
        planner_result=0;int old=tasks;tick(&good,1700000000);assert(tasks==old);
        planner_result=1;tick(&good,1700000000);assert(tasks==old+1 && good.mon_dwell_plan_ms==65);
    }
    puts("native home listens: PASS (reception and 160 MHz require hardware validation)");
}
'''
with tempfile.TemporaryDirectory(prefix='qwz-home-listen-') as directory:
    src = Path(directory) / 'test.cpp'
    exe = Path(directory) / 'test'
    src.write_text(code)
    subprocess.run(['xcrun', 'clang++', '-std=c++14', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=address,undefined', str(src), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)

sysctl = (root / 'qwz/qwz_sysctl.cpp').read_text()
assert re.search(r'^int qwz_nativehomelisten = 0;', sysctl, re.M)
assert sysctl.count('sysctl_register_oid(&sysctl__debug_qwz_nativehomelisten);') == 1
assert sysctl.count('sysctl_unregister_oid(&sysctl__debug_qwz_nativehomelisten);') == 1
