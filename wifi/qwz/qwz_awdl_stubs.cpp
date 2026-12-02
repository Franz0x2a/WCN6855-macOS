/* Compatibility hooks for the legacy AWDL lane and optional firmware features. */
#include "qwz_compat.h"
#include "qwzreg.h"
#include "qwzvar.h"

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
