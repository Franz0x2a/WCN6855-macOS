#!/usr/bin/env python3
"""W10: every HTC message is freed exactly once. The production qwz_htc_send and qwz_ce_tx_process_cb, with mocks.

Since the import the send completion freed tx_data->m, but nothing ever stored the sent mbuf there: each WMI command
and HTT request stayed allocated with its 2 KB cluster. On 2026-11-29 that emptied the kernel's cluster pool after
3 h 14 min (about 14 commands a second with the AirDrop cell running), the firmware crashed for want of buffers and
could not be restarted. This test counts allocations and frees: after any number of sends and completions nothing
is left, nothing is freed twice, and on every failure the mbuf is still the caller's, as each caller assumes.
"""
from pathlib import Path
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
qwz = (root / 'qwz' / 'qwz.c').read_text()


def function(name, kind='int'):
    m = re.search(r'^' + kind + r'\n' + re.escape(name) + r'\(', qwz, re.M)
    assert m, name
    end = qwz.index('{', m.end()) + 1
    depth = 1
    while depth:
        depth += (qwz[end] == '{') - (qwz[end] == '}')
        end += 1
    return qwz[m.start():end]


send, done = function('qwz_htc_send'), function('qwz_ce_tx_process_cb')
# the stored pointer comes after the successful send, never before it
assert send.index('ret = qwz_ce_send(htc->sc, m, ep->ul_pipe_id, ep->eid);') < send.index('tx_data->m = m;') < send.index('err_unmap:')
assert send.count('tx_data->m = m;') == 1 and 'm_freem(m);' in done and 'tx_data->m = NULL;' in done

init = function('qwz_ce_init_pipes')
reset_start = init.index('for (unsigned int slot')
reset_end = init.index('pipe->src_ring->sw_index = 0;', reset_start) + len('pipe->src_ring->sw_index = 0;')
reset = "static void resetRing(qwz_ce_pipe *pipe) { auto *sc = pipe->sc;\n" + init[reset_start:reset_end] + "\n}\n"

code = r'''
#include <cassert>
#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <set>
#ifndef howmany
#define howmany(x, y) (((x) + ((y) - 1)) / (y))
#endif
#define DNPRINTF(...) do {} while (0)
#define BUS_DMA_WRITE 1
#define BUS_DMA_NOWAIT 2
enum ath11k_htc_ep_id { ATH11K_HTC_EP_0, ATH11K_HTC_EP_1, ATH11K_HTC_EP_COUNT = 9 };
struct mbuf { int len; };
struct mbuf_list {};
#define MBUF_LIST_INITIALIZER() {}
static void ml_enqueue(mbuf_list *, mbuf *) { assert(false); }
static mbuf *ml_dequeue(mbuf_list *) { return nullptr; }
#define M_LEN(m) ((m)->len)
static std::set<mbuf *> live;
static int allocs, frees;
static mbuf *alloc() { mbuf *m = new mbuf{200}; live.insert(m); ++allocs; return m; }
static void m_freem(mbuf *m) { if (m == nullptr) return; assert(live.count(m) == 1 && "freed twice, or never allocated"); live.erase(m); ++frees; delete m; }
#define M_PKTLEN(m) ((m)->len)
struct bus_dmamap { struct { uint64_t ds_addr; } dm_segs[1]; mbuf *loaded; };
typedef bus_dmamap *bus_dmamap_t;
struct qwz_tx_data { bus_dmamap_t map; mbuf *m; int eid; };
struct qwz_ce_ring { unsigned write_index, sw_index, nentries; void *per_transfer_context[8]; };
struct qwz_softc;
struct qwz_ce_pipe { qwz_softc *sc; qwz_ce_ring *src_ring; void (*send_cb)(qwz_softc *, mbuf *); unsigned pipe_num; };
struct qwz_htc_ep { int ul_pipe_id, eid, tx_credits, tx_credit_flow_enabled; struct { void (*ep_tx_credits)(qwz_softc *); } ep_ops; };
struct qwz_htc { qwz_softc *sc; qwz_htc_ep endpoint[ATH11K_HTC_EP_COUNT]; int target_credit_size; };
struct qwz_softc { qwz_htc htc; struct { qwz_ce_pipe ce_pipe[2]; } ce; void *sc_dmat; struct { int credit_flow; } hw_params; struct { const char *dv_xname; } sc_dev; };
static void qwz_mon_lat_credit(qwz_softc *, int, int, int) {}
static void qwz_htc_prepare_tx_mbuf(qwz_htc_ep *, mbuf *) {}
static int map_error, send_error, reap_inside_send;
static int bus_dmamap_load_mbuf(void *, bus_dmamap_t map, mbuf *m, int) { if (map_error) return map_error; map->loaded = m; return 0; }
static void bus_dmamap_unload(void *, bus_dmamap_t map) { map->loaded = nullptr; }
int qwz_ce_tx_process_cb(qwz_ce_pipe *pipe);
// The ring: a slot is handed out again only after it was reaped, as qwz_hal_srng_src_get_next_reaped does.
static int qwz_ce_send(qwz_softc *sc, mbuf *, uint8_t pipe_id, uint16_t) {
    qwz_ce_pipe *pipe = &sc->ce.ce_pipe[pipe_id];
    qwz_ce_ring *r = pipe->src_ring;
    if (reap_inside_send) qwz_ce_tx_process_cb(pipe);          // the real one polls completed sends first on some pipes
    if (send_error) return send_error;
    if (((r->write_index + 1) % r->nentries) == r->sw_index) return ENOBUFS;   // full
    r->write_index = (r->write_index + 1) % r->nentries;
    return 0;
}
static qwz_tx_data *qwz_ce_completed_send_next(qwz_ce_pipe *pipe) {
    qwz_ce_ring *r = pipe->src_ring;
    if (r->sw_index == r->write_index) return nullptr;
    qwz_tx_data *t = static_cast<qwz_tx_data *>(r->per_transfer_context[r->sw_index]);
    r->sw_index = (r->sw_index + 1) % r->nentries;
    return t;
}
''' + send + '\n' + done + '\n' + reset + r'''
int main() {
    qwz_softc sc{};
    qwz_ce_ring ring{}; ring.nentries = 8;
    qwz_tx_data slots[8]{}; bus_dmamap maps[8]{};
    for (int i = 0; i < 8; i++) { slots[i].map = &maps[i]; ring.per_transfer_context[i] = &slots[i]; }
    sc.hw_params.credit_flow = 1; sc.htc.sc = &sc; sc.htc.target_credit_size = 256; sc.sc_dev.dv_xname = "qwz0";
    sc.ce.ce_pipe[1].sc = &sc; sc.ce.ce_pipe[1].src_ring = &ring;
    qwz_htc_ep &ep = sc.htc.endpoint[ATH11K_HTC_EP_1];
    ep.ul_pipe_id = 1; ep.eid = ATH11K_HTC_EP_1; ep.tx_credits = 2; ep.tx_credit_flow_enabled = 1;
    qwz_ce_pipe *pipe = &sc.ce.ce_pipe[1];

    // 1. The case that leaked: a command a time, each completed. Nothing may stay allocated.
    for (int i = 0; i < 20000; i++) {
        mbuf *m = alloc();
        assert(qwz_htc_send(&sc.htc, ATH11K_HTC_EP_1, m) == 0 && ep.tx_credits == 1);
        assert(live.count(m) == 1);                           // not freed before its completion
        assert(qwz_ce_tx_process_cb(pipe) == 0 && live.empty());
        ep.tx_credits = 2;
    }
    assert(allocs == 20000 && frees == 20000);
    // Several in flight, completed together, in order.
    ep.tx_credits = 100;
    for (int round = 0; round < 500; round++) {
        for (int k = 0; k < 5; k++) assert(qwz_htc_send(&sc.htc, ATH11K_HTC_EP_1, alloc()) == 0);
        assert(live.size() == 5);
        qwz_ce_tx_process_cb(pipe);
        assert(live.empty());
        ep.tx_credits = 100;
    }
    for (auto &t : slots) assert(t.m == nullptr);

    // 2. Every failure leaves the mbuf with the caller (who frees it), and the slot empty.
    mbuf *m = alloc();
    ep.tx_credits = 0;                                        // no credit
    assert(qwz_htc_send(&sc.htc, ATH11K_HTC_EP_1, m) == EAGAIN && live.count(m) == 1);
    ep.tx_credits = 100;
    for (int e : {ENOBUFS, ESHUTDOWN}) {                      // the ring or a dead firmware refuses
        send_error = e;
        assert(qwz_htc_send(&sc.htc, ATH11K_HTC_EP_1, m) == e && live.count(m) == 1 && ep.tx_credits == 100);
        send_error = 0;
        for (auto &t : slots) assert(t.m == nullptr);
    }
    assert(qwz_htc_send(&sc.htc, static_cast<ath11k_htc_ep_id>(ATH11K_HTC_EP_COUNT), m) == ENOENT && live.count(m) == 1);
    map_error = ENOBUFS;                                      // the mapper's ENOBUFS: the caller's
    assert(qwz_htc_send(&sc.htc, ATH11K_HTC_EP_1, m) == ENOBUFS && live.count(m) == 1);
    for (int error : {ENOMEM, EFBIG}) {
        map_error = error;
        assert(qwz_htc_send(&sc.htc, ATH11K_HTC_EP_1, m) == error && live.count(m) == 1);
    }
    m_freem(m);
    map_error = 0;

    // 3. A full ring refuses without touching what is in flight; the completions then free each one once.
    ep.tx_credits = 100;
    int sent = 0;
    for (;;) { mbuf *x = alloc(); int r = qwz_htc_send(&sc.htc, ATH11K_HTC_EP_1, x); if (r) { assert(r == ENOBUFS); m_freem(x); break; } ++sent; }
    assert(sent == 7 && live.size() == 7);
    qwz_ce_tx_process_cb(pipe);
    assert(live.empty());

    // 4. The sender that reaps completed slots before it sends (the real qwz_ce_send does on some pipes), then fails:
    //    the caller still owns its mbuf and frees it once.
    ep.tx_credits = 100; reap_inside_send = 1;
    for (int k = 0; k < 3; k++) assert(qwz_htc_send(&sc.htc, ATH11K_HTC_EP_1, alloc()) == 0);
    mbuf *late = alloc(); send_error = ESHUTDOWN;
    assert(qwz_htc_send(&sc.htc, ATH11K_HTC_EP_1, late) == ESHUTDOWN && live.count(late) == 1);
    m_freem(late); send_error = 0;
    for (int k = 0; k < 2000; k++) { ep.tx_credits = 100; assert(qwz_htc_send(&sc.htc, ATH11K_HTC_EP_1, alloc()) == 0); }   // each send reaps the ones before
    reap_inside_send = 0; qwz_ce_tx_process_cb(pipe);
    assert(live.empty());

    // 5. Reinitializing the ring releases messages whose completions were lost.
    ep.tx_credits = 100;
    assert(qwz_htc_send(&sc.htc, ATH11K_HTC_EP_1, alloc()) == 0 && live.size() == 1);
    resetRing(pipe);
    assert(live.empty() && !ring.write_index && !ring.sw_index);
    for (int i = 0; i < 8; i++) { assert(qwz_htc_send(&sc.htc, ATH11K_HTC_EP_1, alloc()) == 0); qwz_ce_tx_process_cb(pipe); }
    assert(live.empty());
    printf("ok: %d HTC messages sent, each freed exactly once; on every failure the mbuf stays the caller's\n", allocs);
}
'''
with tempfile.TemporaryDirectory(prefix='qwz-htc-send-') as directory:
    path = Path(directory) / 'test.cpp'
    output = Path(directory) / 'test'
    path.write_text(code)
    subprocess.run(['xcrun', 'clang++', '-std=c++14', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter', '-fsanitize=address,undefined',
                    str(path), '-o', str(output)], check=True)
    subprocess.run([str(output)], check=True)
