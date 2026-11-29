#!/usr/bin/env python3
"""W6: the AirDrop data path changes hands. The production qwz_mon_dp_tx, compiled with mocks.

One device at a time has the data path. Up to w5 that was whoever was sent a unicast frame first, for as long as it was
sent anything in 20 s, so a device that only exchanges a few frames now and then could hold it while the transfer went
to another device frame by frame through the management path. From w6 a device that is sent eight frames within a
second, while the peer was sent none for half a second, takes over: the peer is handed to the task for removal and the
next frame makes the busy device the peer. Everything else about the function must be as before.
"""
from pathlib import Path
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'qwz' / 'qwz_mon.c').read_text()


def function(name):
    m = re.search(r'^static int\n' + re.escape(name) + r'\(', source, re.M)
    assert m, name
    end = source.index('{', m.end()) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[m.start():end]


defines = '\n'.join(re.search(r'^#define ' + n + r'\b.*$', source, re.M).group(0)
                    for n in ('QWZ_MON_DP_INFLIGHT_MAX', 'QWZ_MON_DP_IDLE_MS', 'QWZ_MON_DP_SWITCH_FRAMES', 'QWZ_MON_DP_SWITCH_IDLE_MS'))
assert re.search(r'#define QWZ_MON_DP_SWITCH_FRAMES\s+8\b', source) and re.search(r'#define QWZ_MON_DP_SWITCH_IDLE_MS\s+500\b', source)

prefix = r'''
#include <cassert>
#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstring>
#define nitems(a) (sizeof(a)/sizeof((a)[0]))
#define IEEE80211_ADDR_LEN 6
#define IEEE80211_ADDR_EQ(a,b) (memcmp((a),(b),6)==0)
#define IEEE80211_ADDR_COPY(d,s) memcpy((d),(s),6)
#define MCLBYTES 2048
#define M_DONTWAIT 0
#define MT_DATA 0
#define M_EXT 1
struct mbuf { uint8_t data[MCLBYTES]; int len=0, flags=0; };
static int live;
static mbuf *m_gethdr(int,int) { ++live; return new mbuf; }
#define MCLGET(m,how) ((m)->flags |= M_EXT)
#define M_FLAGS(m) ((m)->flags)
#define M_SETLEN(m,n) ((m)->len = int(n))
#define mtod(m,t) ((t)(m)->data)
static void m_freem(mbuf *m) { --live; delete m; }
struct ieee80211_node { int refs=0; };
struct ieee80211com {};
static void ieee80211_ref_node(ieee80211_node *n) { ++n->refs; }
static void ieee80211_release_node(ieee80211com *, ieee80211_node *n) { --n->refs; }
struct task { int adds=0; };
static void *systq;
static void task_add(void *, task *t) { ++t->adds; }
struct qwz_vif { int bank_id=1; };
struct qwz_softc {
    ieee80211com sc_ic;
    qwz_vif sc_monvif;
    struct { uint8_t pdev_id=0; } pdevs[1];
    struct { struct { int queued=0; } tx_ring[1]; } dp;
    struct { uint32_t tx_ring_size=512; } hw_params;
    task mon_dp_task;
    int mon_dp_state=0, mon_dp_seen=1, sc_dp_last_slot=-1, sc_awdl_inflight=0;
    uint32_t sc_fw_epoch=1, mon_dp_epoch=1;
    uint8_t mon_dp_addr[6]{}, mon_dp_alt_addr[6]{};
    ieee80211_node *mon_dp_ni=nullptr;
    uint32_t mon_dp_sub=0, mon_dp_suberr=0, mon_dp_other=0, mon_dp_last_ms=0;
    uint32_t mon_dp_alt_n=0, mon_dp_alt_ms=0, mon_dp_switched=0;
    const char *mon_dp_why=nullptr;
    struct { mbuf *orig=nullptr; uint8_t tries=0; uint32_t serial=0; uint64_t first_ns=0; } mon_dp_slot[512];
    uint8_t mon_rs_ctx_tries=0; uint32_t mon_rs_ctx_serial=0, mon_rs_serial=0; uint64_t mon_rs_ctx_first_ns=0;
    struct { uint64_t tx_bytes=0, tx_frames=0; } mon_lat;
};
static int qwz_celldata=1;
static uint64_t now_ns;
static uint64_t getnsecuptime() { return now_ns; }
static int flushes, submitted, next_slot;
static void qwz_mon_dp_flush(qwz_softc *) { ++flushes; }
static void qwz_mon_busy_note(qwz_softc *) {}
static int qwz_dp_tx(qwz_softc *sc, qwz_vif *, uint8_t, ieee80211_node *, mbuf *m) {
    ++submitted; sc->sc_dp_last_slot = next_slot++ % 512; m_freem(m); return 0;
}
'''

main = r'''
static uint8_t frameTo[3][64];
static int send(qwz_softc &sc, int who, uint64_t at_ms) {
    now_ns = at_ms * 1000000ULL;
    return qwz_mon_dp_tx(&sc, frameTo[who], sizeof(frameTo[who]));
}
int main() {
    for (int i = 0; i < 3; i++) { memset(frameTo[i], 0, sizeof(frameTo[i])); frameTo[i][4] = 2; frameTo[i][9] = uint8_t(0xa0 + i); }
    const uint8_t *A = frameTo[0] + 4, *B = frameTo[1] + 4;
    ieee80211_node node;
    {   // No peer yet: the first unicast frame asks for one, and goes the old way meanwhile.
        qwz_softc sc;
        assert(send(sc, 0, 1000) == EOPNOTSUPP && sc.mon_dp_state == 1 && sc.mon_dp_task.adds == 1);
        assert(IEEE80211_ADDR_EQ(sc.mon_dp_addr, A) && sc.mon_dp_switched == 0);
        for (int i = 0; i < 20; i++) assert(send(sc, 1, 1001 + i) == EOPNOTSUPP);   // while the peer is being set up nothing changes hands
        assert(sc.mon_dp_state == 1 && sc.mon_dp_task.adds == 1 && sc.mon_dp_switched == 0 && sc.mon_dp_alt_n == 0);
    }
    {   // The peer's own frames take the data path and count as its use.
        qwz_softc sc; sc.mon_dp_state = 2; sc.mon_dp_ni = &node; IEEE80211_ADDR_COPY(sc.mon_dp_addr, A);
        assert(send(sc, 0, 5000) == 0 && submitted == 1 && sc.mon_dp_last_ms == 5000 && sc.mon_dp_sub == 1);
        // Seven frames for another device within a second, the peer idle: not yet.
        for (int i = 0; i < 7; i++) assert(send(sc, 1, 5600 + 10 * i) == EOPNOTSUPP);
        assert(sc.mon_dp_state == 2 && sc.mon_dp_task.adds == 0 && sc.mon_dp_alt_n == 7 && IEEE80211_ADDR_EQ(sc.mon_dp_alt_addr, B));
        // The eighth: the peer is handed to the task, and this frame still goes the old way.
        assert(send(sc, 1, 5680) == EOPNOTSUPP);
        assert(sc.mon_dp_state == 3 && sc.mon_dp_task.adds == 1 && sc.mon_dp_switched == 1 && sc.mon_dp_why != nullptr);
        assert(IEEE80211_ADDR_EQ(sc.mon_dp_addr, A));   // the task still has to remove this one
        // While the removal is pending nothing more is asked for.
        for (int i = 0; i < 30; i++) assert(send(sc, 1, 5700 + i) == EOPNOTSUPP);
        assert(sc.mon_dp_state == 3 && sc.mon_dp_task.adds == 1 && sc.mon_dp_switched == 1);
        // Removed (state 0): the next frame makes the busy device the peer.
        sc.mon_dp_state = 0;
        assert(send(sc, 1, 5800) == EOPNOTSUPP && sc.mon_dp_state == 1 && IEEE80211_ADDR_EQ(sc.mon_dp_addr, B) && sc.mon_dp_task.adds == 2);
        for (auto &s : sc.mon_dp_slot) if (s.orig) m_freem(s.orig);
    }
    {   // A peer that is in use keeps the data path, however much another device is sent.
        qwz_softc sc; sc.mon_dp_state = 2; sc.mon_dp_ni = &node; IEEE80211_ADDR_COPY(sc.mon_dp_addr, A);
        for (int i = 0; i < 100; i++) {
            if (i % 20 == 0) assert(send(sc, 0, 9000 + 10 * i) == 0);          // one frame to the peer every 200 ms
            assert(send(sc, 1, 9001 + 10 * i) == EOPNOTSUPP);
        }
        assert(sc.mon_dp_state == 2 && sc.mon_dp_task.adds == 0 && sc.mon_dp_switched == 0);
        for (auto &s : sc.mon_dp_slot) if (s.orig) m_freem(s.orig);
    }
    {   // A trickle (fewer than eight a second) never takes it, nor do two devices taking turns.
        qwz_softc sc; sc.mon_dp_state = 2; sc.mon_dp_ni = &node; IEEE80211_ADDR_COPY(sc.mon_dp_addr, A);
        sc.mon_dp_last_ms = 1000;
        for (int i = 0; i < 40; i++) assert(send(sc, 1, 20000 + 150 * i) == EOPNOTSUPP);   // 6 to 7 a second
        assert(sc.mon_dp_state == 2 && sc.mon_dp_switched == 0);
        for (int i = 0; i < 200; i++) assert(send(sc, 1 + (i & 1), 40000 + 5 * i) == EOPNOTSUPP);   // B, C, B, C, ...
        assert(sc.mon_dp_state == 2 && sc.mon_dp_switched == 0 && sc.mon_dp_task.adds == 0);
        // Eight in a row for one of them, then it does.
        for (int i = 0; i < 8; i++) assert(send(sc, 2, 50000 + 5 * i) == EOPNOTSUPP);
        assert(sc.mon_dp_state == 3 && sc.mon_dp_switched == 1 && sc.mon_dp_task.adds == 1);
    }
    {   // Switch off: the function is not even called (qwz_mon_tx_bytes), so nothing to test here; a frame too long for a
        // cluster never counts towards a hand-over.
        qwz_softc sc; sc.mon_dp_state = 2; sc.mon_dp_ni = &node; IEEE80211_ADDR_COPY(sc.mon_dp_addr, A); sc.mon_dp_last_ms = 0;
        static uint8_t big[MCLBYTES + 8]; memcpy(big, frameTo[1], sizeof(frameTo[1]));
        for (int i = 0; i < 20; i++) { now_ns = (60000ULL + i) * 1000000ULL; assert(qwz_mon_dp_tx(&sc, big, sizeof(big)) == EOPNOTSUPP); }
        assert(sc.mon_dp_state == 2 && sc.mon_dp_switched == 0);
    }
    assert(live == 0 && node.refs >= 0);
    puts("ok: the data path changes hands only for a device that is sent eight frames in a second while the peer is idle for half a second");
}
'''

with tempfile.TemporaryDirectory(prefix='qwz-celldata-handover-') as directory:
    path = Path(directory) / 'test.cpp'
    output = Path(directory) / 'test'
    path.write_text(prefix + defines + '\n' + function('qwz_mon_dp_tx') + main)
    subprocess.run(['xcrun', 'clang++', '-std=c++14', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined',
                    str(path), '-o', str(output)], check=True)
    subprocess.run([str(output)], check=True)
