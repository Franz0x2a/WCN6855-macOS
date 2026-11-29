#!/usr/bin/env python3
"""W4/W5 probe (debug.qwz.celldata): AirDrop data through the firmware's data path, read from the production sources.

Off (0, the default) must mean the behaviour of w3: the block in qwz_mon_tx_bytes never runs, no peer is created and
no frame takes the data path. On, anything the data path cannot take must still go out the old way.

W5, after the w4 hardware run: a frame the data path reports unacknowledged joins the cell's re-send list, and the
firmware peer never outlives its use (switch back to 0, idle, the firmware's kickout, the cell's stop, a firmware
restart): a peer left behind was kicked out by the firmware, which then discarded every frame of the cell.
"""
from pathlib import Path
import re

root = Path(__file__).resolve().parents[1]
mon, qwz, sysctl, life, var = ((root / 'qwz' / n).read_text() for n in ('qwz_mon.c', 'qwz.c', 'qwz_sysctl.cpp', 'qwz_life.h', 'qwzvar.h'))


def function(source, name):
    m = re.search(r'^' + re.escape(name) + r'\(', source, re.M)
    assert m, name
    end = source.index('{', m.start()) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[m.start():end]


# ---- the switch: off by default, read per frame
assert re.search(r'^int qwz_celldata = 0;', sysctl, re.M) and 'extern int qwz_celldata;' in life
assert 'SYSCTL_INT(_debug_qwz, OID_AUTO, celldata, CTLFLAG_RW | CTLFLAG_LOCKED' in sysctl
assert 'sysctl_register_oid(&sysctl__debug_qwz_celldata);' in sysctl and 'sysctl_unregister_oid(&sysctl__debug_qwz_celldata);' in sysctl
tx = function(mon, 'qwz_mon_tx_bytes')
hook = tx[tx.index('if (qwz_celldata != 0 && kind == 2 && nativeMode == 0 && len >= 26 && !IEEE80211_IS_MULTICAST(frame + 4)) {'):]
hook = hook[:hook.index('}') + 1]
assert 'ret = qwz_mon_dp_tx(sc, frame, len);' in hook and 'if (ret != EOPNOTSUPP)\n\t\t\treturn ret;' in hook
# the hook sits after the state checks and before the management ring is touched
assert tx.index('if (len < 10 || len > QWZ_MONTX_MAXFRAME)') < tx.index('if (qwz_celldata != 0 &&') < tx.index('slot = qwz_txmgmt_find_free(')
assert mon.count('qwz_mon_dp_tx(sc, frame, len)') == 1 and mon.count('qwz_celldata != 0') >= 2

# ---- only the one device, only when its peer is ready; everything else answers "not for the data path"
dp = function(mon, 'qwz_mon_dp_tx')
gate = dp[dp.index('if (sc->mon_dp_state != 2'):dp.index('return EOPNOTSUPP;') + len('return EOPNOTSUPP;')]
for needed in ('sc->mon_dp_ni == NULL', '!IEEE80211_ADDR_EQ(frame + 4, sc->mon_dp_addr)', 'len > MCLBYTES', 'sc->sc_monvif.bank_id < 0'):
    assert needed in gate, needed
assert dp.index('return EOPNOTSUPP;') < dp.index('qwz_dp_tx(sc, &sc->sc_monvif,')
assert 'sc->sc_awdl_inflight >= QWZ_MON_DP_INFLIGHT_MAX' in dp and 'sc->dp.tx_ring[0].queued + 8 >= (int)sc->hw_params.tx_ring_size' in dp
# a node reference per frame, given back when the submit fails; the mbuf is not freed twice
assert dp.index('ieee80211_ref_node(sc->mon_dp_ni);') < dp.index('ret = qwz_dp_tx(') < dp.index('ieee80211_release_node(ic, sc->mon_dp_ni);')
fail = dp[dp.index('if (ret) {'):dp.index('slot = sc->sc_dp_last_slot;')]
assert 'm_freem(m)' not in fail and 'm_freem(o);' in fail          # the data path's own mbuf may be gone already; the kept copy is ours
# the frame as built is kept under the slot the data path used, with the history a re-send carries
keep = dp[dp.index('slot = sc->sc_dp_last_slot;'):dp.index('sc->mon_dp_sub++;')]
for needed in ('sc->mon_dp_slot[slot].orig = o;', 'sc->mon_rs_ctx_tries != 0 ? sc->mon_rs_ctx_tries : 1;',
               'sc->mon_rs_ctx_tries != 0 ? sc->mon_rs_ctx_serial : ++sc->mon_rs_serial;', 'sc->mon_rs_ctx_tries != 0 ? sc->mon_rs_ctx_first_ns : now;'):
    assert needed in keep, needed
assert dp.index('sc->sc_dp_last_slot = -1;') < dp.index('ret = qwz_dp_tx(')
assert 'sc->sc_dp_last_slot = (int)msdu_id;' in function(qwz, 'qwz_dp_tx')

# ---- the peer: host entry first, id from the map event, receive queues, association, then authorisation
task = function(mon, 'qwz_mon_dp_task_fn')
order = ['TAILQ_INSERT_TAIL(&sc->peers, peer, entry);', 'qwz_wmi_send_peer_create_cmd(sc, pdev->pdev_id, &pp);', 'qwz_dp_peer_setup(sc, vif->vdev_id, pdev->pdev_id, ni);',
         'qwz_wmi_send_peer_assoc_cmd(sc, pdev->pdev_id, &pa);', 'WMI_PEER_AUTHORIZE, 1);']
pos = [task.index(x) for x in order]
assert pos == sorted(pos), 'peer set-up order'
assert 'pp.peer_type = WMI_PEER_TYPE_DEFAULT;' in task and 'vif->vdev_type != WMI_VDEV_TYPE_AP' in task
assert 'pa.is_wme_set = 1;' in task and 'pa.qos_flag = 1;' in task and 'pa.peer_phymode = MODE_11A;' in task
assert re.search(r'if \(qwz_celldata >= 2\) \{\s*pa\.peer_phymode = MODE_11NA_HT20;', task)
ok = task[task.index('if (assoc == 0 && auth == 0) {'):]
assert ok.index('sc->mon_dp_state = 2;') < ok.index('qwz_mon_dp_remove(sc, "its set-up failed");') < ok.rindex('sc->mon_dp_state = -1;')
assert task.index('sc->mon_dp_epoch = epoch;') < task.index('qwz_dp_peer_setup(sc, vif->vdev_id, pdev->pdev_id, ni);')
assert task.index('if (sc->mon_dp_state == 3) {') < task.index('if (sc->mon_dp_state != 1)')      # the same task removes
# every step that may sleep is followed by the checks for a firmware restart and a cell teardown
assert task.count('epoch != sc->sc_fw_epoch || !sc->fw_initialized') >= 5 and task.count('gen != sc->mon_dp_gen') >= 5
# the entry is freed by this code only while it is still in the list
assert task.index('if (qwz_mon_dp_linked(sc, peer) != NULL) {') < task.index('free(peer, M_DEVBUF, sizeof(*peer));')

# ---- the cell's teardown removes the peer before the vdev goes, and stops a set-up that is asleep
down = function(mon, 'qwz_mon_dp_teardown')
assert down.index('sc->mon_dp_gen++;') < down.index('qwz_mon_dp_remove(sc, "the AirDrop interface stops");') < down.index('qwz_mon_dp_flush(sc);')
# removal is the driver's own way of deleting a station (delete, wait for the unmap, retire the receive queues, free the entry)
rm = function(mon, 'qwz_mon_dp_remove')
assert rm.index('sc->mon_dp_state = 0;') < rm.index('qwz_peer_delete(sc, sc->sc_monvif.vdev_id, sc->pdevs[0].pdev_id, peer);')
assert 'sc->mon_dp_epoch != sc->sc_fw_epoch' in rm                     # after a firmware restart there is nothing to remove
# the peer never outlives its use: the switch at 0, 20 s without data, the firmware's kickout
poll = function(mon, 'qwz_mon_dp_poll')
assert 'if (qwz_celldata == 0)' in poll and 'now_ms - sc->mon_dp_last_ms > QWZ_MON_DP_IDLE_MS' in poll
assert poll.index('sc->mon_dp_state = 3;') < poll.index('task_add(systq, &sc->mon_dp_task);')
assert 'sc->mon_dp_epoch != sc->sc_fw_epoch' in poll and re.search(r'#define QWZ_MON_DP_IDLE_MS\s+20000', mon)
assert mon.count('qwz_mon_dp_poll(sc);') == 1
kick = function(mon, 'qwz_mon_dp_kickout')
assert '!IEEE80211_ADDR_EQ(addr, sc->mon_dp_addr)' in kick and 'sc->mon_dp_state = 3;' in kick
ev = qwz[qwz.index('case WMI_PEER_STA_KICKOUT_EVENTID:'):qwz.index('case WMI_ROAM_EVENTID:')]
assert 'qwz_mon_dp_kickout(sc, ev + 4);' in ev and 'M_LEN(m) >= (int)sizeof(ev)' in ev
assert 'sc->mon_dp_state = 0;\t/* W5 probe: a new cell vdev has no data-path peer */' in function(mon, 'qwz_mon_vdev_create')
td = function(mon, 'qwz_mon_vdev_teardown')
assert td.index('qwz_mon_dp_teardown(sc);') < td.index('qwz_wmi_vdev_down(sc, vif->vdev_id, pdev->pdev_id);')
assert 'task_set(&sc->mon_dp_task, qwz_mon_dp_task_fn, sc, "qwzmondp");' in mon and 'task_del(systq, &sc->mon_dp_task);' in mon

# ---- completions are counted for these frames only
done = function(qwz, 'qwz_dp_tx_complete_msdu')
assert done.index('if (tx_data->ni == NULL)\n\t\treturn;') < done.index('if (tx_data->ni == sc->mon_dp_ni)') < done.index('ieee80211_release_node(ic, tx_data->ni);')
assert 'qwz_mon_dp_done(sc, tx_data, (int)msdu_id, ts);' in done
free = function(qwz, 'qwz_dp_tx_free_txbuf')                           # the path without a status counts as not acknowledged
assert free.index('qwz_mon_dp_done(sc, tx_data, msdu_id, NULL);') < free.index('ieee80211_release_node(ic, tx_data->ni);')
# an acknowledged frame is counted like a management-path one; any other goes to the re-send list or is freed
dd = function(mon, 'qwz_mon_dp_done')
assert dd.index('sc->mon_dp_slot[slot].orig = NULL;') < dd.index('if (o == NULL)\n\t\treturn;') < dd.index('sc->mon_stats.ufr_data_acked_bytes += M_PKTLEN(o);')
assert re.search(r'if \(qwz_mon_rs_keep_ex\(sc, o, tries, serial, first, now\)\)\s*sc->mon_dp_kept\+\+;\s*else\s*m_freem\(o\);', dd)
keep_old = function(mon, 'qwz_mon_rs_keep')                            # the management path still goes through the same list code
assert 'return qwz_mon_rs_keep_ex(sc, m, sc->mon_tx_tries[id], sc->mon_tx_serial[id], sc->mon_tx_first_ns[id], now);' in keep_old
assert 'struct ieee80211_node\t\t*mon_dp_ni;' in var
docs = (root.parent / 'docs/boot-arguments.md').read_text()
assert 'debug.qwz.celldata' in docs
print('ok')
