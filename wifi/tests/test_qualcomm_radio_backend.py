#!/usr/bin/env python3
"""Execute the production capability parser, RX admission and WMI builder.

The transport mock models this port's real HTC ownership contract, including
the DMA errors that consume a buffer. This establishes host behavior only.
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
    m = re.search(r'^(?:static )?(?:void|int)\n' + name + r'\(', source, re.M)
    assert m, name
    end = source.index('{', m.end()) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[m.start():end]


def declaration(source, kind, name):
    m = re.search(r'^' + kind + ' ' + name + r'\s*\{.*?^\}[^;]*;', source, re.M | re.S)
    assert m, name
    return m[0]


# The real command IDs, TLV tags, service IDs and header layout are compiled,
# not reimplemented as mock constants.
declarations = '\n'.join(declaration(regs, 'enum', n) for n in (
    'wmi_cmd_group', 'wmi_tlv_cmd_id', 'wmi_tlv_tag', 'wmi_tlv_service'))
declarations += '\n' + declaration(regs, 'struct', 'ath12k_htc_hdr')
declarations += '\n' + declaration(regs, 'struct', 'wmi_cmd_hdr')
declarations += '\n' + declaration(mon, 'struct', 'qwz_wmi_pdev_set_rx_filter_promiscuous_cmd')
declarations += '\n' + declaration((root / 'qwz/qwz_mon.h').read_text(), 'struct', 'qwz_mon_radio_info')

code = r'''
#include <qwz_radio_rx.h>
#include <cassert>
#include <cerrno>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <algorithm>
#define __packed __attribute__((packed))
#define __aligned(n) __attribute__((aligned(n)))
#define BIT(n) (1u<<(n))
#define GENMASK(h,l) ((~0u<<(l)) & (~0u>>(31-(h))))
#define WMI_TLV_CMD(g) (((g)<<12)|1)
#define WMI_TLV_EV(g) (((g)<<12)|1)
#define WMI_TLV_TAG GENMASK(31,16)
#define WMI_TLV_LEN GENMASK(15,0)
#define TLV_HDR_SIZE sizeof(uint32_t)
#define FIELD_PREP(m,v) (((v)<<__builtin_ctz(m)) & (m))
#define setbit(a,n) ((a)[(n)/8] |= (1u<<((n)%8)))
#define DNPRINTF(...) ((void)0)
''' + declarations + r'''
constexpr unsigned ATH12K_HTC_EP_COUNT=4, QWZ_INJ_WMI_STARVE=2;
constexpr int IEEE80211_S_RUN=4, ATH12K_SCAN_IDLE=0;
constexpr uint32_t QWZ_MON_F_PROMISC=64;
constexpr int WMI_SERVICE_SEGMENT_BM_SIZE32=4, WMI_AVAIL_SERVICE_BITS_IN_SIZE32=32,
    WMI_SERVICE_BM_SIZE=32, WMI_SERVICE_BITS_IN_SIZE32=4;
constexpr int WMI_HOST_HW_MODE_MAX=6, WMI_HOST_HW_MODE_SINGLE=0;
struct wmi_service_available_event {uint32_t wmi_service_segment_bitmap[4];};
struct qwz_softc;
struct qwz_wmi_base;
struct qwz_pdev_wmi {qwz_wmi_base *wmi=nullptr;int eid=1;};
struct qwz_wmi_base {
    qwz_softc *sc=nullptr;qwz_pdev_wmi wmi[1];uint8_t svc_map[64]{};
    int service_ready=1,preferred_hw_mode=0,tx_credits=0;
};
struct Channel {uint32_t ic_freq=5220;};
struct ieee80211_node {Channel *ni_chan=nullptr;};
struct qwz_softc {
    bool unavailable=false;
    int fw_initialized=1;
    uint32_t sc_fw_epoch=7,mon_radio_services_epoch=7,mon_radio_services=0,sc_inject=0;
    uint32_t mon_freq=5220;
    int mon_active=1,mon_coex=1,mon_native_owned=1,mon_coex_halt=0,sc_awdl_addr_valid=1;
    int mon_dwell_inflight=0,mon_dwell_submitting=0,mon_radio_roc_busy=0;
    uint8_t sc_awdl_addr[6]={2,0,0,0,0,1};
    struct {int is_up=1;uint8_t vdev_addr[6]={2,0,0,0,0,1};} sc_monvif;
    struct {int ic_state=IEEE80211_S_RUN,ic_wcl_scan_requested=0;ieee80211_node *ic_bss=nullptr;} sc_ic;
    struct {int state=0;} scan;
    struct {uint32_t pdev_id=2;} pdevs[1];
    struct {int target_credit_size=256;struct {int tx_credits=3;} endpoint[ATH12K_HTC_EP_COUNT];} htc;
    struct {int single_pdev_only=1;} hw_params;
    qwz_wmi_base wmi;
    qwz_radio_rx_state mon_radio_rx{};
};
static qwz_softc *qwz_mon_sc;
static void rx() {}
static void (*qwz_mon_native_rx)()=rx;
static uint32_t qwz_mon_flags;
static int qwz_nativerxctl;
static unsigned qwz_nativerxctl_generation;
static uint64_t now=1000000000;
static unsigned int qwz_pm_pending;
static uint64_t getnsecuptime(){return now;}
#define QWZ_CRASHED(sc) ((sc)->unavailable)
#define IEEE80211_ADDR_EQ(a,b) (!memcmp(a,b,6))
static int qwz_wmi_pdev_attach(qwz_softc *sc,int) {sc->wmi.wmi[0].wmi=&sc->wmi;return 0;}

struct mbuf {uint8_t bytes[64]{};};
#define mtod(m,t) reinterpret_cast<t>((m)->bytes)
static unsigned live=0,submissions=0;
static int allocation_fails=0,transport_result=0;
static uint32_t command,words[3];
static mbuf *qwz_wmi_alloc_mbuf(size_t n) {
    assert(n==12);if(allocation_fails)return nullptr;
    ++live;return new mbuf;
}
static void m_freem(mbuf *m){assert(live);--live;delete m;}
static int qwz_wmi_cmd_send_nowait(qwz_pdev_wmi *,mbuf *m,uint32_t id) {
    ++submissions;command=id;
    memcpy(words,m->bytes+sizeof(ath12k_htc_hdr)+sizeof(wmi_cmd_hdr),sizeof(words));
    if(!transport_result || transport_result==ENOMEM || transport_result==EFBIG)m_freem(m);
    return transport_result;
}
''' + '\n'.join(function(qwz, n) for n in (
    'qwz_wmi_attach', 'qwz_wmi_service_bitmap_copy', 'qwz_wmi_tlv_services_parser')) + '\n' + '\n'.join(
    function(mon, n) for n in ('qwz_mon_radio_rx_send', 'qwz_mon_radio_services_ready',
    'qwz_mon_radio_credit_ready', 'qwz_mon_radio_rx_tick', 'qwz_mon_radio_scan_finished',
    'qwz_mon_radio_get_info')) + r'''
static void collect(qwz_softc &sc,bool promisc) {
    uint32_t bm[32]{};
    for(unsigned id:{1u,9u,39u,70u,105u,106u,123u}) bm[id/4]|=BIT(id%4);
    qwz_wmi_service_bitmap_copy(&sc.wmi.wmi[0],bm);
    wmi_service_available_event ev{};
    ev.wmi_service_segment_bitmap[0]=BIT(144-128)|(promisc?BIT(145-128):0);
    qwz_wmi_tlv_services_parser(&sc,WMI_TAG_SERVICE_AVAILABLE_EVENT,sizeof(ev),&ev,nullptr);
}
int main() {
    qwz_softc sc;qwz_mon_sc=&sc;Channel ch;ieee80211_node bss{&ch};sc.sc_ic.ic_bss=&bss;
    assert(!qwz_wmi_attach(&sc));collect(sc,true);
    assert(sc.mon_radio_services==0x1ff); // base nibble map and extended full-word map
    qwz_mon_radio_info info{};qwz_mon_radio_get_info(&info);
    assert(info.services_ready && info.services==0x1ff && info.epoch==7);
    // Default-off admits no command even when every hardware prerequisite exists.
    qwz_mon_radio_rx_tick(&sc);assert(!submissions && !sc.mon_radio_rx.lease);
    qwz_nativerxctl=1;
    // Real HTC credit accounting includes its header, a whole-command credit,
    // and the infrastructure reserve. No blocking command sender is provided.
    sc.htc.endpoint[1].tx_credits=1;qwz_mon_radio_rx_tick(&sc);assert(!submissions);
    sc.htc.endpoint[1].tx_credits=2;
    sc.htc.target_credit_size=8;qwz_mon_radio_rx_tick(&sc);assert(!submissions);
    sc.htc.target_credit_size=256;
    for(int scenario=0;scenario<15;++scenario) {
        auto keep=sc;auto oldRx=qwz_mon_native_rx;
        switch(scenario) {
        case 0:sc.unavailable=true;break;case 1:sc.wmi.service_ready=0;break;
        case 2:sc.mon_radio_services_epoch=6;break;case 3:sc.mon_active=0;break;
        case 4:sc.mon_coex=0;break;case 5:sc.mon_native_owned=0;break;
        case 6:sc.mon_coex_halt=1;break;case 7:sc.sc_monvif.is_up=0;break;
        case 8:sc.sc_monvif.vdev_addr[5]^=1;break;case 9:sc.mon_freq=5745;break;
        case 10:sc.scan.state=1;break;case 11:sc.mon_dwell_inflight=1;break;
        case 12:sc.mon_dwell_submitting=1;break;case 13:sc.mon_radio_roc_busy=1;break;
        case 14:qwz_mon_native_rx=nullptr;break;
        }
        qwz_mon_radio_rx_tick(&sc);assert(!submissions && !sc.mon_radio_rx.lease);
        sc=keep;qwz_mon_native_rx=oldRx;
    }
    sc.sc_inject=QWZ_INJ_WMI_STARVE;qwz_mon_radio_rx_tick(&sc);assert(!submissions);sc.sc_inject=0;
    qwz_pm_pending=1;qwz_mon_radio_rx_tick(&sc);assert(!submissions);qwz_pm_pending=0;
    sc.fw_initialized=0;qwz_mon_radio_rx_tick(&sc);assert(!submissions);sc.fw_initialized=1;
    sc.wmi.wmi[0].eid=-1;qwz_mon_radio_rx_tick(&sc);assert(!submissions);sc.wmi.wmi[0].eid=1;
    sc.htc.target_credit_size=-1;qwz_mon_radio_rx_tick(&sc);assert(!submissions);sc.htc.target_credit_size=256;
    qwz_mon_flags=QWZ_MON_F_PROMISC;qwz_mon_radio_rx_tick(&sc);assert(!submissions);qwz_mon_flags=0;
    qwz_mon_radio_rx_tick(&sc);
    // Independently checked against Qualcomm fw-api at 38d5035: command 0x4033,
    // 12-byte fixed record, 8-byte TLV payload, PDEV followed by enable.
    assert(submissions==1 && command==0x4033 && sizeof(qwz_wmi_pdev_set_rx_filter_promiscuous_cmd)==12);
    assert(words[0]==((uint32_t(WMI_TAG_PDEV_SET_RX_FILTER_PROMISCUOUS_CMD)<<16)|8));
    assert(words[1]==2 && words[2]==1 && !live);
    qwz_mon_radio_rx_tick(&sc);assert(submissions==1);
    qwz_mon_radio_scan_finished(&sc);sc.scan.state=1;qwz_mon_radio_rx_tick(&sc);assert(submissions==1);
    sc.scan.state=0;qwz_mon_radio_rx_tick(&sc);assert(submissions==2 && words[2]==1);
    qwz_nativerxctl=0;sc.mon_active=0;qwz_mon_radio_rx_tick(&sc);
    assert(submissions==3 && words[2]==0 && !sc.mon_radio_rx.lease && !live);
    qwz_nativerxctl=1;sc.mon_active=1;qwz_mon_radio_rx_tick(&sc);assert(submissions==4);
    sc.mon_coex_halt=1;qwz_mon_radio_rx_tick(&sc);
    assert(submissions==5 && words[2]==0 && !sc.mon_radio_rx.lease);sc.mon_coex_halt=0;
    // A new firmware's absent bit must not be inherited from svc_map.
    assert(sc.wmi.svc_map[145/8]&BIT(145%8));++sc.sc_fw_epoch;
    assert(!qwz_wmi_attach(&sc));collect(sc,false);
    assert(!(sc.mon_radio_services&QWZ_RADIO_SVC_RX_PROMISC));
    sc.mon_active=1;qwz_nativerxctl=1;qwz_mon_radio_rx_tick(&sc);
    assert(submissions==5 && sc.mon_radio_rx.status==QWZ_RADIO_RX_UNSUPPORTED);
    // Allocation and every possible transport error free the command exactly
    // once under this port's DMA/HTC ownership rules (ASan detects double-free).
    allocation_fails=1;assert(qwz_mon_radio_rx_send(&sc,1)==ENOMEM && !live);allocation_fails=0;
    for(int result:{0,ENOMEM,EFBIG,EAGAIN,ENOBUFS,ESHUTDOWN,ENOENT}) {
        transport_result=result;assert(qwz_mon_radio_rx_send(&sc,1)==result && !live);
    }
    qwz_mon_radio_get_info(nullptr);qwz_mon_sc=nullptr;qwz_mon_radio_get_info(&info);
    assert(!info.services_ready && !info.services);
    puts("production Qualcomm service observer/admission/WMI encoding: PASS (RF remains unverified)");
}
'''

with tempfile.TemporaryDirectory(prefix='qwz-radio-backend-') as directory:
    src = Path(directory) / 'test.cpp'
    exe = Path(directory) / 'test'
    src.write_text(code)
    subprocess.run(['xcrun', 'clang++', '-std=c++14', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-I' + str(root / 'qwz'),
                    '-fsanitize=address,undefined', str(src), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
