/* SPDX-License-Identifier: GPL-2.0-or-later */
/* WCN7850 persistent RX control. Caller holds the driver gate; send must not
 * sleep or release it. A transport submission is not a firmware/RF receipt.
 * No allocation, clock reads, register access or kernel dependencies here. */
#ifndef QWZ_RADIO_RX_H
#define QWZ_RADIO_RX_H
#include <stdint.h>

/* WMI service numbers, not command IDs. Collected afresh each firmware boot. */
enum qwz_radio_service {
	QWZ_RADIO_SVC_SCAN = 1u << 0,
	QWZ_RADIO_SVC_BA = 1u << 1,
	QWZ_RADIO_SVC_OCS = 1u << 2,
	QWZ_RADIO_SVC_DBS = 1u << 3,
	QWZ_RADIO_SVC_VDEV_FILTER = 1u << 4,
	QWZ_RADIO_SVC_P2P_LISTEN = 1u << 5,
	QWZ_RADIO_SVC_OFFCHAN_WMI = 1u << 6,
	QWZ_RADIO_SVC_OFFCHAN_DATA = 1u << 7,
	QWZ_RADIO_SVC_RX_PROMISC = 1u << 8
};
static inline uint32_t qwz_radio_service_bit(uint32_t id)
{
	switch (id) {
	case 1: return QWZ_RADIO_SVC_SCAN;
	case 9: return QWZ_RADIO_SVC_BA;
	case 39: return QWZ_RADIO_SVC_OCS;
	case 70: return QWZ_RADIO_SVC_DBS;
	case 105: return QWZ_RADIO_SVC_VDEV_FILTER;
	case 106: return QWZ_RADIO_SVC_P2P_LISTEN;
	case 123: return QWZ_RADIO_SVC_OFFCHAN_WMI;
	case 144: return QWZ_RADIO_SVC_OFFCHAN_DATA;
	case 145: return QWZ_RADIO_SVC_RX_PROMISC;
	default: return 0;
	}
}

enum qwz_radio_rx_status {
	QWZ_RADIO_RX_OFF, QWZ_RADIO_RX_NO_FIRMWARE, QWZ_RADIO_RX_NO_LISTENER,
	QWZ_RADIO_RX_OTHER_CHANNEL, QWZ_RADIO_RX_UNSUPPORTED,
	QWZ_RADIO_RX_EXTERNAL_OWNER, QWZ_RADIO_RX_SCAN, QWZ_RADIO_RX_CREDITS,
	QWZ_RADIO_RX_ENABLE_SUBMITTED, QWZ_RADIO_RX_DISABLE_SUBMITTED,
	QWZ_RADIO_RX_RETRY, QWZ_RADIO_RX_FAILED
};
struct qwz_radio_rx_facts {
	uint32_t epoch, request_generation;
	int requested, ready, native_listener, same_channel, supported;
	int external_owner, scanning, credits;
};
struct qwz_radio_rx_state {
	uint32_t epoch, request_generation, failures;
	uint32_t enable_submissions, disable_submissions, errors, invalidations;
	uint64_t retry_ns;
	int have_epoch, wanted, lease, dirty, last_error;
	enum qwz_radio_rx_status status;
};
typedef int (*qwz_radio_rx_send_fn)(void *, int);

/* A scan can restore firmware-owned filtering. Keep the lease until an
 * explicit disable was submitted or the firmware epoch actually changes. */
static inline void qwz_radio_rx_invalidate(struct qwz_radio_rx_state *s)
{
	s->dirty = 1;
	s->failures = 0;
	s->retry_ns = 0;
	++s->invalidations;
}

static inline void qwz_radio_rx_reconcile(struct qwz_radio_rx_state *s,
    const struct qwz_radio_rx_facts *f, uint64_t now,
    qwz_radio_rx_send_fn send, void *arg)
{
	const int want = f->requested && f->native_listener &&
	    f->same_channel && f->supported;
	if (!s->have_epoch || s->epoch != f->epoch) {
		s->have_epoch = 1;
		s->epoch = f->epoch;
		s->lease = 0; /* The previous firmware cannot own a new epoch. */
		s->wanted = 0;
		s->dirty = 1;
		s->failures = 0;
		s->retry_ns = 0;
		s->last_error = 0;
	}
	if (s->wanted != want || s->request_generation != f->request_generation) {
		s->wanted = want;
		s->request_generation = f->request_generation;
		s->dirty = 1;
		s->failures = 0;
		s->retry_ns = 0;
		s->last_error = 0;
	}
	if (!f->ready) { s->status = QWZ_RADIO_RX_NO_FIRMWARE; return; }
	if (f->external_owner) { s->status = QWZ_RADIO_RX_EXTERNAL_OWNER; return; }
	if (!want && !s->lease) {
		s->status = !f->requested ? QWZ_RADIO_RX_OFF :
		    !f->native_listener ? QWZ_RADIO_RX_NO_LISTENER :
		    !f->same_channel ? QWZ_RADIO_RX_OTHER_CHANNEL : QWZ_RADIO_RX_UNSUPPORTED;
		return;
	}
	if (want && !s->dirty) { s->status = QWZ_RADIO_RX_ENABLE_SUBMITTED; return; }
	if (f->scanning) { s->status = QWZ_RADIO_RX_SCAN; return; }
	if (s->failures >= 4) { s->status = QWZ_RADIO_RX_FAILED; return; }
	if (now < s->retry_ns) { s->status = QWZ_RADIO_RX_RETRY; return; }
	if (!f->credits || !send) { s->status = QWZ_RADIO_RX_CREDITS; return; }
	/* Conservatively retain restoration responsibility even on a send error.
	 * This never runs for default-off, unsupported or unavailable firmware. */
	if (want) s->lease = 1;
	const int ret = send(arg, want);
	s->last_error = ret;
	if (ret) {
		++s->errors;
		++s->failures;
		s->dirty = 1;
		s->retry_ns = now + 1000000000ULL;
		s->status = QWZ_RADIO_RX_RETRY;
		return;
	}
	s->dirty = 0;
	s->failures = 0;
	s->retry_ns = 0;
	if (want) {
		++s->enable_submissions;
		s->status = QWZ_RADIO_RX_ENABLE_SUBMITTED;
	} else {
		++s->disable_submissions;
		s->lease = 0;
		s->status = QWZ_RADIO_RX_DISABLE_SUBMITTED;
	}
}

static inline const char *qwz_radio_rx_status_name(enum qwz_radio_rx_status status)
{
	switch (status) {
	case QWZ_RADIO_RX_OFF: return "off";
	case QWZ_RADIO_RX_NO_FIRMWARE: return "firmware-unavailable";
	case QWZ_RADIO_RX_NO_LISTENER: return "no-native-listener";
	case QWZ_RADIO_RX_OTHER_CHANNEL: return "not-home-channel";
	case QWZ_RADIO_RX_UNSUPPORTED: return "service-145-absent";
	case QWZ_RADIO_RX_EXTERNAL_OWNER: return "legacy-owner";
	case QWZ_RADIO_RX_SCAN: return "waiting-for-scan";
	case QWZ_RADIO_RX_CREDITS: return "waiting-for-credits";
	case QWZ_RADIO_RX_ENABLE_SUBMITTED: return "enable-submitted-unverified";
	case QWZ_RADIO_RX_DISABLE_SUBMITTED: return "disable-submitted-unverified";
	case QWZ_RADIO_RX_RETRY: return "retry-pending";
	case QWZ_RADIO_RX_FAILED: return "transport-failed";
	}
	return "unknown";
}
#endif
