#!/usr/bin/env python3
"""Run the real same-channel scan admission and WMI flag encoder under sanitizers.

This tests command construction and isolation, not firmware filter persistence.
The latter needs a scan/receive comparison on hardware.
"""
from pathlib import Path
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
mon = (root / 'qwz/qwz_mon.c').read_text()
qwz = (root / 'qwz/qwz.c').read_text()
regs = (root / 'qwz/qwzreg.h').read_text()


def function(source, name):
    start = re.search(r'^(?:static inline void|int)\n' + name + r'\(', source, re.M).start()
    end = source.index('{', start) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end]


helper = function(mon, 'qwz_mon_scan_promisc')
encoder = function(qwz, 'qwz_wmi_copy_scan_event_cntrl_flags')
scan_start = qwz.index('\nqwz_scan(')
start = qwz.index('\tif (qwz_mon_scan_promisc(sc)) {', scan_start)
block = qwz[start:qwz.index('\tret = qwz_start_scan(sc, arg);', start)]
params = sorted(set(re.findall(r'param->(\w+)', encoder)))
constants = sorted(set(re.findall(r'\bWMI_[A-Z0-9_]+', encoder)))
defines = []
for name in constants:
    match = re.search(r'^#define\s+' + name + r'\s+(.+)$', regs, re.M)
    if not match:
        match = re.search(r'^\s*' + name + r'\s*=\s*([^,]+),', regs, re.M)
    assert match, name
    defines.append('#define ' + name + ' ' + match[1])
code = r'''
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#define BIT(n) (1u<<(n))
#define GENMASK(h,l) ((~0u<<(l)) & (~0u>>(31-(h))))
#define FIELD_PREP(m,v) (((v)<<__builtin_ctz(m)) & (m))
constexpr int IEEE80211_S_RUN=4;
struct Channel {uint32_t ic_freq=5220;};
struct Node {Channel *ni_chan=nullptr;};
struct qwz_softc {
    bool mon_active=true,mon_coex=true,mon_native_owned=true,fw_initialized=true,crashed=false;
    struct {bool is_up=true;} sc_monvif;
    struct {int ic_state=IEEE80211_S_RUN;Node *ic_bss=nullptr;} sc_ic;
    uint32_t mon_freq=5220;
};
int qwz_nativescanpromisc=1;
static int qwz_mon_coex_running(qwz_softc *sc) {
    return sc && sc->mon_active && sc->mon_coex && sc->fw_initialized && !sc->crashed;
}
static void qwz_log(const char *,...) {}
''' + '\n'.join(defines) + '\nstruct scan_req_params {\n' + ''.join(
    'uint32_t ' + p + '=0;\n' for p in params) + r'''
    uint32_t channel=5220,dwell=50,ssid_length=7;
};
struct wmi_start_scan_cmd {uint32_t notify_scan_events=0,scan_ctrl_flags=0;};
''' + helper + '\n' + encoder + r'''
static wmi_start_scan_cmd submit(qwz_softc *sc,scan_req_params *arg) {
''' + block + r'''
    wmi_start_scan_cmd cmd;qwz_wmi_copy_scan_event_cntrl_flags(&cmd,arg);return cmd;
}
int main() {
    Channel ch;Node bss{&ch};qwz_softc good;good.sc_ic.ic_bss=&bss;
    assert(!qwz_mon_scan_promisc(nullptr));
    assert(qwz_mon_scan_promisc(&good));
    // Every unavailable/legacy/off-channel/join state keeps the old scan mode.
    for(int scenario=0;scenario<10;++scenario) {
        auto sc=good;Node node=bss;sc.sc_ic.ic_bss=&node;
        switch(scenario) {
        case 0:sc.mon_active=false;break;case 1:sc.mon_coex=false;break;
        case 2:sc.mon_native_owned=false;break;case 3:sc.fw_initialized=false;break;
        case 4:sc.crashed=true;break;case 5:sc.sc_monvif.is_up=false;break;
        case 6:sc.sc_ic.ic_state=0;break;case 7:sc.sc_ic.ic_bss=nullptr;break;
        case 8:node.ni_chan=nullptr;break;case 9:sc.mon_freq=5745;break;
        }
        scan_req_params arg;auto cmd=submit(&sc,&arg);
        assert(!(cmd.scan_ctrl_flags&WMI_SCAN_FILTER_PROMISCUOS));
    }
    for(int passive=0;passive<=1;++passive) {
        scan_req_params arg;arg.scan_f_passive=passive;arg.scan_ev_completed=1;
        auto before=arg;auto cmd=submit(&good,&arg);
        assert(cmd.scan_ctrl_flags&WMI_SCAN_FILTER_PROMISCUOS);
        assert(bool(cmd.scan_ctrl_flags&WMI_SCAN_FLAG_PASSIVE)==bool(passive));
        assert(cmd.notify_scan_events&WMI_SCAN_EVENT_COMPLETED);
        before.scan_f_promisc_mode=1;
        assert(!memcmp(&before,&arg,sizeof(arg))); // no names/channels/dwell/other flags altered
    }
    qwz_nativescanpromisc=0;scan_req_params arg;auto cmd=submit(&good,&arg);
    assert(!(cmd.scan_ctrl_flags&WMI_SCAN_FILTER_PROMISCUOS));
    puts("same-channel scan receive: PASS (firmware persistence remains a hardware test)");
}
'''
with tempfile.TemporaryDirectory(prefix='qwz-scan-receive-') as directory:
    src = Path(directory) / 'test.cpp'
    exe = Path(directory) / 'test'
    src.write_text(code)
    subprocess.run(['xcrun', 'clang++', '-std=c++14', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=address,undefined', str(src), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
