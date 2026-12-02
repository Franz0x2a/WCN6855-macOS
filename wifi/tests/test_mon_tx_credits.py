#!/usr/bin/env python3
"""Exercise the production AWDL TX room check with ath11k WMI credits."""
from pathlib import Path
import re
import subprocess
import tempfile

source = (Path(__file__).resolve().parents[1] / "qwz/qwz_mon.c").read_text()


def function(name):
    start = re.search(r"^(?:static )?int\n" + name + r"\(", source, re.M).start()
    end = source.index("{", start) + 1
    depth = 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[start:end]


prefix = r'''
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#define MIN(a, b) std::min(a, b)
#define nitems(a) (sizeof(a) / sizeof((a)[0]))
#define QWZ_CRASHED(sc) ((sc)->crashed)
constexpr int ATH11K_HTC_EP_COUNT = 9, ATH11K_SCAN_IDLE = 0;
constexpr unsigned QWZ_INJ_WMI_STARVE = 1;
struct qwz_htc_ep { int tx_credits, service_id; bool tx_credit_flow_enabled; };
struct qwz_htc { qwz_htc_ep endpoint[ATH11K_HTC_EP_COUNT]; uint8_t allocated; };
struct qwz_pdev_wmi { int eid; };
struct qwz_txmgmt_queue { int queued; void *data[64]; };
struct qwz_vif { bool is_up; qwz_txmgmt_queue txmgmt; };
struct qwz_softc {
    qwz_htc htc;
    qwz_vif sc_monvif;
    struct { unsigned pdev_id; } pdevs[1];
    struct { qwz_pdev_wmi wmi[1]; } wmi;
    struct { bool credit_flow; } hw_params;
    struct { int state; } scan;
    struct { bool ic_wcl_scan_requested; } sc_ic;
    struct { int ufr_inflight; } mon_stats;
    unsigned sc_inject;
    bool mon_active, mon_coex, mon_coex_halt, mon_native_owned, fw_initialized, crashed;
};
static int qwz_pm_pending, qwz_moncoexcred = 1;
static unsigned qwz_monqmax;
static qwz_softc *qwz_mon_sc;
static uint8_t qwz_htc_get_credit_allocation(qwz_htc *htc, uint16_t service_id) {
    assert(service_id == 7);
    return htc->allocated;
}
static bool qwz_mon_have_maps(qwz_softc *) { return true; }
static int qwz_txmgmt_find_free(qwz_txmgmt_queue *queue, int first, int limit) {
    for (int i = first; i < limit; ++i)
        if (!queue->data[i]) return i;
    return -1;
}
'''
functions = "\n".join(function(name) for name in (
    "qwz_mon_fw_unavail", "qwz_mon_credit_reserve", "qwz_mon_no_credit",
    "qwz_mon_tx_blocked", "qwz_mon_tx_room"))
main = r'''
int main() {
    qwz_softc sc{};
    qwz_mon_sc = &sc;
    sc.mon_active = sc.mon_coex = sc.mon_native_owned = sc.fw_initialized = true;
    sc.sc_monvif.is_up = sc.hw_params.credit_flow = true;
    sc.wmi.wmi[0].eid = 1;
    auto &ep = sc.htc.endpoint[1];
    ep = {1, 7, true};
    sc.htc.allocated = 1;
    assert(qwz_mon_tx_room() > 0);
    ep.tx_credits = 0;
    assert(qwz_mon_tx_room() == 0);
    ep.tx_credits = 1;
    sc.sc_ic.ic_wcl_scan_requested = true;
    assert(qwz_mon_tx_room() == 0);
    sc.sc_ic.ic_wcl_scan_requested = false;
    sc.htc.allocated = 4;
    assert(qwz_mon_tx_room() == 0);
    ep.tx_credits = 2;
    assert(qwz_mon_tx_room() > 0);
    qwz_moncoexcred = 12;
    assert(qwz_mon_tx_room() == 0);
    ep.tx_credits = 4;
    assert(qwz_mon_tx_room() > 0);
    ep.tx_credits = 0;
    ep.tx_credit_flow_enabled = false;
    assert(qwz_mon_tx_room() > 0);
    sc.sc_inject = QWZ_INJ_WMI_STARVE;
    assert(qwz_mon_tx_room() == 0);
    puts("ok: AWDL shares a single WMI credit and preserves a reserve on larger endpoints");
}
'''

with tempfile.TemporaryDirectory(prefix="qwz-mon-credits-") as directory:
    path, binary = Path(directory) / "test.cpp", Path(directory) / "test"
    path.write_text(prefix + functions + main)
    subprocess.run(["xcrun", "clang++", "-std=c++14", "-Wall", "-Wextra",
                    "-Werror", "-fsanitize=address,undefined", str(path), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
