/*
 * qwz_awdl_stubs.cpp - clean no-op / ENOTSUP stubs for WCN7850 AWDL, monitor,
 * and experimental hooks during WCN6855 (FastConnect 6900) base Wi-Fi bring-up.
 */
#include "qwz_compat.h"
#include "qwzreg.h"
#include "qwzvar.h"
#include "qwz_mon.h"
#include "qwz_awdl0.h"
#include "qwz_awdl_cell.h"
#include "qwz_awdlx.h"

/* ---- qwz_mon.h --------------------------------------------------------- */

uint32_t qwz_mon_flags = 0;
uint32_t qwz_mon_hold = 0;
uint32_t qwz_mon_tx_mode = 0;
char qwz_mon_bssid_str[32] = "";

int qwz_mon_dwell_start(struct qwz_softc *, uint32_t, int) { return ENOTSUP; }
int qwz_mon_dwell_cancel(struct qwz_softc *) { return 0; }
int qwz_mon_scan_promisc(struct qwz_softc *) { return 0; }
void qwz_mon_dwell_event(struct qwz_softc *, uint32_t, uint32_t, uint32_t) {}
void qwz_mon_radio_scan_finished(struct qwz_softc *) {}
void qwz_mon_scanfix_scan_finished(struct qwz_softc *) {}
void qwz_mon_scanfix_get(struct qwz_scanfix_state *s) { if (s) memset(s, 0, sizeof(*s)); }
void qwz_mon_radio_get_info(struct qwz_mon_radio_info *i) { if (i) memset(i, 0, sizeof(*i)); }
int qwz_mon_holding(struct ieee80211com *) { return 0; }
int qwz_mon_coex_running(struct qwz_softc *) { return 0; }
int qwz_mon_scan_hold(struct ieee80211com *) { return 0; }
int qwz_mon_scan_drain(struct qwz_softc *) { return 0; }
int qwz_mon_is_scan_frame(struct qwz_softc *, const uint8_t *, size_t) { return 0; }
int qwz_mon_coex_running_ic(struct ieee80211com *) { return 0; }
int qwz_mon_is_station_frame(struct qwz_softc *, const uint8_t *, size_t) { return 0; }
int qwz_mon_claims_mgmt(struct qwz_softc *, const uint8_t *, size_t, uint32_t) { return 0; }
int qwz_mon_claims_data(struct qwz_softc *, const uint8_t *, const uint8_t *, const uint8_t *) { return 0; }
int qwz_mon_coex_halt(struct qwz_softc *) { return 0; }
void qwz_mon_coex_probe(struct qwz_softc *) {}
int qwz_mon_awdlif(const char *) { return ENOTSUP; }
void qwz_mon_set_native_rx(qwz_mon_native_rx_fn, void *) {}
void qwz_mon_set_native_plan(qwz_mon_native_plan_fn, void *) {}
int qwz_mon_tx_room(void) { return 0; }
int qwz_mon_native_tx_ready(void) { return 0; }
void qwz_mon_native_auto_enable(int) {}
void qwz_mon_native_auto_tick(void) {}
const char *qwz_mon_native_auto_state(void) { return "off"; }
int qwz_mon_native_preferred_channel(void) { return 0; }
int qwz_mon_native_set_preferred_channel(int) { return ENOTSUP; }
int qwz_mon_native_pause(struct ieee80211com *) { return ENOTSUP; }
int qwz_mon_user_set(int) { return ENOTSUP; }
int qwz_mon_tx_raw(const uint8_t *, size_t) { return ENOTSUP; }
void qwz_mon_native_get_tx_stats(struct qwz_mon_native_tx_stats *s) { if (s) memset(s, 0, sizeof(*s)); }
int qwz_mon_native_resend_first(unsigned int, uint8_t *) { return -1; }
int qwz_mon_native_resend_blocks(const uint8_t *) { return 0; }
int qwz_mon_native_resend_send(unsigned int) { return ENOTSUP; }
int qwz_mon_native_busy(void) { return 0; }
void qwz_mon_attach(struct qwz_softc *) {}
void qwz_mon_detach(struct qwz_softc *) {}
void qwz_mon_epoch_reset(struct qwz_softc *) {}
void qwz_mon_stop(struct qwz_softc *) {}
void qwz_mon_capture_mgmt_mbuf(struct qwz_softc *, struct mbuf *, int, uint32_t) {}
void qwz_mon_capture_reo_mbuf(struct qwz_softc *, struct mbuf *) {}
int qwz_mon_capture_wbm_msdu(struct qwz_softc *, struct qwz_rx_msdu *) { return 0; }
void qwz_mon_lat_credit(struct qwz_softc *, int, int, int) {}
void qwz_mon_lat_rxring(struct qwz_softc *, int, int) {}
int qwz_mon_tx(int) { return ENOTSUP; }
int qwz_mon_tx_frame(const void *, size_t) { return ENOTSUP; }
int qwz_mon_peer(const char *) { return ENOTSUP; }
void qwz_mon_dp_done(struct qwz_softc *, struct qwz_tx_data *, int, struct hal_tx_status *) {}
void qwz_mon_dp_kickout(struct qwz_softc *, const uint8_t *) {}
void qwz_mon_mac_str(char *out, size_t len) { if (out && len) out[0] = '\0'; }
int qwz_mon_tx_compl(struct qwz_softc *, struct wmi_mgmt_tx_compl_event *) { return 0; }
int qwz_mon_set(int) { return ENOTSUP; }
int qwz_mon_status(void) { return 0; }
size_t qwz_mon_cap_pending(void) { return 0; }
size_t qwz_mon_cap_drain(void *, size_t) { return 0; }

/* ---- qwz_awdl0.h ------------------------------------------------------- */

int qwz_awdl0_set(const char *) { return ENOTSUP; }
void qwz_awdl0_status(char *out, size_t len) { if (out && len) snprintf(out, len, "down"); }
size_t qwz_awdl0_tx_pending(void) { return 0; }
size_t qwz_awdl0_tx_drain(void *, size_t) { return 0; }
int qwz_awdl0_rx_inject(const void *, size_t) { return ENOTSUP; }
int qwz_awdl0_up(void) { return 0; }
void qwz_awdl0_link(int) {}

/* ---- qwz_awdl_cell.h --------------------------------------------------- */

const uint8_t qwz_awdl_cell_bssid[6] = { 0x00, 0x25, 0x00, 0xff, 0x94, 0x73 };
int qwz_awdl_cell_classify_to(const uint8_t *, size_t, const uint8_t *) { return QWZ_AWDL_CELL_OTHER; }
int qwz_awdl_cell_classify(const uint8_t *, size_t) { return QWZ_AWDL_CELL_OTHER; }
size_t qwz_awdl_cell_tx_prepare(uint8_t *, size_t, const uint8_t *, size_t,
    const uint8_t *, struct qwz_montx_hdr *, uint8_t *) { return 0; }

/* ---- qwz_awdlx.h ------------------------------------------------------- */

struct qwz_awdlx qwz_awdlx = {};

void qwz_awdlx_link(int) {}
void qwz_awdlx_clk(int, uint64_t, uint64_t, uint32_t, int) {}
void qwz_awdlx_master(const uint8_t *, int) {}
void qwz_awdlx_late(int64_t) {}
void qwz_awdlx_chanseq(const uint32_t *, const uint32_t *) {}
int qwz_awdlx_errcls(int) { return QX_E_OTHER; }
void qwz_awdlx_tx_result(int, int) {}
void qwz_awdlx_drop_pre(int) {}
void qwz_awdlx_bridge(int) {}
int qwz_awdlx_tlvs(int, const uint8_t *, size_t) { return 0; }
void qwz_awdlx_trace(int, const uint8_t *, const uint8_t *, unsigned, const uint8_t *, size_t) {}
void qwz_awdlx_sub(int, const uint8_t *, size_t) {}
void qwz_awdlx_unsub(int) {}
void qwz_awdlx_cmpl(int, uint32_t, int32_t) {}
void qwz_awdlx_cmpl_tlv(uint32_t, const uint8_t *) {}
void qwz_awdlx_flush(void) {}
void qwz_awdlx_rx_mgmt(const uint8_t *, size_t, int, int) {}
void qwz_awdlx_rx_data(const uint8_t *, size_t, int, int) {}
void qwz_awdlx_tcl(int, int, unsigned, unsigned, const uint32_t *, unsigned, unsigned, const uint8_t *, size_t) {}
void qwz_awdlx_health(const struct qwz_awdlx_env *) {}

/* ---- qwzvar.h / qwz_life.h / qwz_compat.h stubs ------------------------ */

int qwz_awdl_listen_test(struct qwz_softc *, int) { return -ENOTSUP; }
int qwz_awdl_tx(struct qwz_softc *, const uint8_t *, size_t) { return ENOTSUP; }
int qwz_awdl_peer_add(struct qwz_softc *, const uint8_t *) { return ENOTSUP; }
int qwz_awdl_data_tx(struct qwz_softc *, const uint8_t *, size_t) { return ENOTSUP; }
int qwz_awdl_data_tx_ex(struct qwz_softc *, const uint8_t *, size_t, uint32_t) { return ENOTSUP; }
int qwz_awdl_pool_ensure(struct qwz_softc *) { return ENOTSUP; }
void qwz_awdl_pool_destroy(struct qwz_softc *) {}
int qwz_awdl_pool_tx(struct qwz_softc *, const uint8_t *, size_t, uint32_t) { return ENOTSUP; }
void qwz_awdl_slot_complete(struct qwz_softc *, const struct wmi_mgmt_tx_compl_event *) {}
void qwz_awdl_pool_reap(struct qwz_softc *) {}
void qwz_awdl_lane_info(struct qwz_softc *, struct qwz_awdl_lane *li)
{
	if (li != NULL) {
		memset(li, 0, sizeof(*li));
		li->state = QWZ_AWDL_LANE_DOWN;
	}
}
void qwz_awdl_pool_log(struct qwz_softc *) {}
int qwz_awdl_vdev_params(struct qwz_softc *, const char *) { return 0; }
int qwz_wmi_force_fw_hang(struct qwz_softc *, uint32_t, uint32_t) { return ENOTSUP; }
int qwz_mac_vdev_delete_wait(struct qwz_softc *, struct qwz_vif *) { return 0; }
void qwz_wpa3_sync(struct ieee80211com *ic) {
	ic->ic_wpa3 = qwz_wpa3 != 0;
	if (ic->ic_wpa3)
		ic->ic_caps |= IEEE80211_C_MFP;
	else
		ic->ic_caps &= ~IEEE80211_C_MFP;
}
void qwz_he160_sync(struct ieee80211com *) {}

int qwz_stage_park(struct qwz_softc *, int n, const char *what)
{
	if (!qwz_stage_ok(n, what)) {
		qwz_stage_set_parked();
		return QWZ_EPARKED;
	}
	return 0;
}
