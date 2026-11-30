#!/usr/bin/env python3
"""Port OpenBSD qwx(4) reference sources (upstream-qwx/) into wifi/qwz/ for WCN6855."""
import os
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
UPSTREAM = os.path.join(ROOT, "upstream-qwx")
OUT = os.path.join(ROOT, "wifi", "qwz")


def rename_qwx_to_qwz(text: str, is_var_h: bool = False, is_qwz_c: bool = False) -> str:
    # Protect ATH11K_FW_DIR "qwx" literal
    text = text.replace('#define ATH11K_FW_DIR\t\t\t"qwx"', '__KEEP_ATH11K_FW_DIR__')
    text = re.sub(r'\b(_?)qwx([A-Za-z0-9_]*)\b', r'\1qwz\2', text)
    text = re.sub(r'\bQWX([A-Za-z0-9_]*)\b', r'QWZ\1', text)
    text = text.replace('__KEEP_ATH11K_FW_DIR__', '#define ATH11K_FW_DIR\t\t\t"qwx"')
    if is_qwz_c:
        # WCN6855 hw2.1 uses the hw2.0 firmware directory in linux-firmware
        text = text.replace('.dir = "wcn6855-hw2.1"', '.dir = "wcn6855-hw2.0"')
    return text


def port_qwxreg() -> None:
    s = open(os.path.join(UPSTREAM, "qwxreg.h"), encoding="utf-8").read()
    s = rename_qwx_to_qwz(s)
    with open(os.path.join(OUT, "qwzreg.h"), "w", encoding="utf-8", newline="\n") as f:
        f.write(s)


def port_qwxvar() -> None:
    s = open(os.path.join(UPSTREAM, "qwxvar.h"), encoding="utf-8").read()
    s = rename_qwx_to_qwz(s, is_var_h=True)

    # Compatibility includes and macros for macOS helpers
    compat_hdr = '''#include "qwz_life.h"
#include "qwz_signal.h"
#include "qwz_awdl.h"

#define ath12k_peer ath11k_peer
#define ATH12K_HTC_EP_COUNT ATH11K_HTC_EP_COUNT
#define ATH12K_FLAG_CRASH_FLUSH ATH11K_FLAG_CRASH_FLUSH
#define ATH12K_WMI_FW_HANG_ASSERT_TYPE 1
#define ATH12K_WMI_FW_HANG_DELAY 0

#define QWZ_STAT_MAX		24
#define QWZ_STAT_HTT0		0
#define QWZ_STAT_TQM0		8
#define QWZ_STAT_ENOSPC		16
#define QWZ_STAT_TXWALL		17
#define QWZ_STAT_AWDL_TX	18
#define QWZ_STAT_AWDL_DONE	19
#define QWZ_STAT_AWDL_CAP	20
#define QWZ_STAT_AWDL_DROP	21
#define QWZ_STAT_PM_OK		22
#define QWZ_STAT_PM_FAIL	23
#define QWZ_TXF_AWDL		0x01
#define QWZ_TXF_EAPOL		0x02
#define QWZ_AWDL_INFLIGHT_MAX	32
struct qwz_flight_ent { uint32_t t_ms; uint32_t id; };
#define QWZ_MON_RS_MAX		64

struct qwz_awdl_slot {
	bus_dmamap_t	map;
	struct mbuf	*m;
	uint64_t	t_ns;
	uint32_t	cookie;
	uint32_t	epoch;
	uint16_t	len, seq;
	uint8_t		cls, fmt;
	uint8_t		stuck;
	uint8_t		pad;
};
struct qwz_awdl_pool {
	struct qwz_awdl_slot	slot[QWZ_AWDL_POOL];
	int			ready;
	int			inflight, inflight_data;
	uint64_t		scan_end_ns;
	struct {
		uint8_t		ta[6];
		uint8_t		used, pad;
		uint16_t	next;
	}			seq[2];
	uint32_t		sub[QWZ_AWDL_CLS_MAX];
	uint32_t		cmp[QWZ_AWDL_CLS_MAX][5];
	uint32_t		ref[QWZ_AWDL_CLS_MAX][4];
	uint32_t		fmtn[3];
	uint32_t		reaped, stray, degraded, injected;
	uint32_t		disc_run;
	uint64_t		disc_first_ns;
	uint32_t		force_noack;
	unsigned int		log_ref, log_tx[QWZ_AWDL_CLS_MAX], log_cmp, log_cmp_bad, log_stray, log_ens, log_svc;
	uint32_t		log_sig;
	uint64_t		log_ns;
	qwz_awdl_txdone_fn	done_fn;
	void			*done_arg;
};
'''
    s = s.replace("struct qwz_softc;", compat_hdr + "\nstruct qwz_softc;", 1)

    # Use qwz_timeout_t for OpenBSD struct timeout
    s = s.replace("\tstruct timeout timeout;", "\tqwz_timeout_t timeout;")
    s = s.replace("\tstruct timeout\t\t\t mon_reap_timer;", "\tqwz_timeout_t\t\t\t mon_reap_timer;")

    # Add t_ms to struct qwz_tx_data
    s = s.replace(
        "\tuint8_t eid;\n\tuint8_t flags;\n\tuint32_t cipher;\n};",
        "\tuint8_t eid;\n\tuint8_t flags;\n\tuint32_t cipher;\n\tuint32_t t_ms;\n};",
        1,
    )

    # Add rx_tid_retire to struct qwz_dp
    s = s.replace(
        "\tint htt_tgt_version_received;",
        "\tint htt_tgt_version_received;\n\tint rx_tid_retire[1];",
        1,
    )

    # Add hw_mode_ready to struct qwz_wmi_base
    s = s.replace(
        "\tint unified_ready;",
        "\tint unified_ready;\n\tint hw_mode_ready;",
        1,
    )

    # Expand qwz_txmgmt_queue to 64 slots and add vdev_addr to qwz_vif
    s = s.replace("struct qwz_tx_data data[8];", "struct qwz_tx_data data[64];", 1)
    s = s.replace(
        "struct qwz_vif {\n\tuint32_t vdev_id;",
        "struct qwz_vif {\n\tuint32_t vdev_id;\n\tuint8_t vdev_addr[IEEE80211_ADDR_LEN];",
        1,
    )

    txmgmt_helper = '''
static inline int
qwz_txmgmt_find_free(const struct qwz_txmgmt_queue *q, int first, int limit)
{
	int i, slot;
	if (first < 0 || limit <= first ||
	    limit > (int)(sizeof(q->data) / sizeof(q->data[0])))
		return -1;
	slot = q->cur >= first && q->cur < limit ? q->cur : first;
	for (i = 0; i < limit - first; ++i) {
		if (q->data[slot].m == NULL)
			return slot;
		if (++slot == limit)
			slot = first;
	}
	return -1;
}
'''
    s = s.replace("struct qwz_vif {", txmgmt_helper + "\nstruct qwz_vif {", 1)

    # Add macOS softc fields
    sc_extra = '''\tvolatile uint32_t\t\tsc_life;
\tvolatile uint32_t\t\tsc_dead_reason;
\tuint32_t\t\t\tsc_dead_episodes, sc_dead_dups;
\tuint64_t\t\t\tsc_dead_ns;
\tvolatile uint32_t\t\tsc_fw_rx_events;
\tuint32_t\t\t\tsc_fw_epoch;
\tvolatile uint64_t\t\tsc_gate_ok_ns;
\tuint32_t\t\t\tsc_silent_count;
\tuint64_t\t\t\tsc_silent_first_ns;
\tvolatile uint32_t\t\tsc_inject;
\tuint32_t\t\t\tsc_inject_hold_ms;
\tuint32_t\t\t\tsc_inject_powerup_fail;
\tvolatile uint64_t\t\tsc_inject_ones_until_ns;
\tvolatile uint32_t\t\tsc_awdl_quiesce;
\tint\t\t\t\tsc_awdl_inflight;
\tuint8_t\t\t\t\tsc_awdl_pmask;
\tstruct ieee80211_node\t\t*sc_awdl_zombie[16];
\tint\t\t\t\tsc_awdl_nzombie;
\tstruct qwz_awdl_pool\t\tsc_awdl_pool;
\tuint32_t\t\t\tsc_stall_mgmt_seen, sc_stall_data_seen;
\tuint32_t\t\t\tsc_stat[QWZ_STAT_MAX];
\tstruct qwz_flight_ent\t\tsc_flight[2][32];
\tuint32_t\t\t\tsc_flight_n[2];
\tuint64_t\t\t\tsc_runup_ns;
\tunsigned int\t\t\tsc_log_htt, sc_log_tx, sc_log_evt;
\tvoid\t\t\t\t(*sc_fault_cb)(void *arg, uint32_t reason);
\tvoid\t\t\t\t*sc_fault_arg;
\tint\t\t\t\tfw_initialized;
\tint\t\t\t\tfw_ready;
\tchar\t\t\t\treg_country[3], reg_country_requested[3];
\tchar\t\t\t\treg_chan_cc[3];
\tint\t\t\t\treg_country_pending, reg_country_request_error;
\tint\t\t\t\treg_country_rules_valid;
\tuint32_t\t\t\treg_country_status, reg_country_updates;
\tQwzSignal::Reading\t\tsc_signal[IEEE80211_CHAN_MAX];
\tuint32_t\t\t\tsc_signal_events, sc_signal_noise_samples, sc_signal_busy_samples;
\tuint32_t\t\t\tsc_signal_rejected, sc_signal_last_freq, sc_signal_last_raw_noise;
\tuint32_t\t\t\tsc_signal_wmi_events, sc_signal_last_flags, sc_signal_last_error;
\tuint32_t\t\t\tsc_rx_rate_kbps;
\tint\t\t\t\tsc_rx_rate_mcs;
\tint\t\t\t\tsc_rx_rate_nss;
\tint\t\t\t\tsc_rx_rate_sgi;
\tint8_t\t\t\t\tsc_rx_rssi;
\tint\t\t\t\tsc_bss_rssi_fx;
\tint\t\t\t\tsc_bss_rssi_valid;
\tuint8_t\t\t\t\tsc_bss_rssi_bssid[IEEE80211_ADDR_LEN];
\tuint32_t\t\t\tsc_bss_rssi_nsamples;
\tuint64_t\t\t\tsc_bss_rssi_ns;
\tuint32_t\t\t\tsc_peer_del_fail;
\tint\t\t\t\tvdev_delete_done;
\tint\t\t\t\tsc_awdl_listening;
\tvoid\t\t\t\t(*sc_awdl_rx)(void *arg, const uint8_t *frame, size_t len, int rssi, uint32_t freq, uint32_t chan, uint32_t rate);
\tvoid\t\t\t\t*sc_awdl_rx_arg;
\tvoid\t\t\t\t(*sc_awdl_data_rx)(void *arg, const uint8_t *frame, size_t len, int rssi);
\tvoid\t\t\t\t*sc_awdl_data_rx_arg;
\tuint8_t\t\t\t\tsc_awdl_addr[IEEE80211_ADDR_LEN];
\tint\t\t\t\tsc_awdl_addr_valid;
\tuint32_t\t\t\tsc_awdl_peer_gen;
\tint\t\t\t\tsc_awdl_npeers;
\tint\t\t\t\tsc_awdl_nzombie;
\tint\t\t\t\tsc_awdltest_active;
\tuint8_t\t\t\t\tsc_awdltest_txmask;
\tuint32_t\t\t\tsc_awdl_mgmt_action, sc_awdl_mgmt_bssid, sc_awdl_data_bssid;
\tstruct {\n\t\tuint32_t hw_mode_id, phy_id_map, cfg_type;\n\t} hwm_modes[8];
\tuint8_t hwm_nmodes;
\tuint32_t hwm_nmodes_total;
\tstruct {\n\t\tuint32_t hw_mode_id, pdev_id, phy_id, lmac_id, bands, tx2g, rx2g, tx5g, rx5g;\n\t} hwm_phys[8];
\tuint8_t hwm_nphys;
\tuint32_t hwm_nphys_total;
\tint hwm_asked, hwm_asked_set, hwm_resp_seen, hwm_resp_have_ev;
\tuint32_t hwm_resp_len, hwm_resp_ntlv, hwm_resp_w0, hwm_resp_w1, hwm_resp_w2, hwm_resp_w3, hwm_resp_ev_tlen;
\tuint8_t hwm_resp_nent;
\tstruct {\n\t\tuint32_t vdev_id, pdev_id;\n\t} hwm_resp_ent[4];
\tuint32_t hwm_resp_raw[6];
\tint hwm_map_have_ev;
\tuint32_t hwm_map_status, hwm_map_index, hwm_map_declared, hwm_map_pdev, hwm_map_tlen, hwm_map_w[3], hwm_map_trailing;
\tuint8_t hwm_map_n;
\tstruct {\n\t\tuint32_t vdev_id, mac_id;\n\t} hwm_map[8];
\tstruct qwz_vif\t\t\tsc_monvif;
\tint\t\t\t\tmon_active, mon_coex, mon_coex_probe, mon_fw_dirty, mon_chan;
\tstruct {\n\t\tuint32_t frames, mgmt, reo, rx_psf, tx_sent, tx_ok, tx_fail, ufr_inflight;\n\t\tuint32_t coex_cell_mgmt, coex_st_mgmt, coex_cell_data, coex_st_data, coex_drop;\n\t} mon_stats;
'''
    # Notice sc_awdl_nzombie was listed twice above - deduplicate!
    sc_extra = sc_extra.replace("\tint\t\t\t\tsc_awdl_nzombie;\n\tstruct qwz_awdl_pool", "\tstruct qwz_awdl_pool", 1)
    s = s.replace(
        "struct qwz_softc {\n\tstruct device\t\t\tsc_dev;",
        "struct qwz_softc {\n\tstruct device\t\t\tsc_dev;\n" + sc_extra,
        1,
    )

    # Declarations at end of qwzvar.h
    decls = '''
int	qwz_init(struct ifnet *);
void	qwz_dp_free(struct qwz_softc *);
int	qwz_wmi_pdev_set_param(struct qwz_softc *, uint32_t, uint32_t, uint8_t);
int	qwz_mac_vdev_delete_wait(struct qwz_softc *, struct qwz_vif *);
int	qwz_awdl_listen_test(struct qwz_softc *, int);
int	qwz_awdl_tx(struct qwz_softc *, const uint8_t *, size_t);
int	qwz_awdl_peer_add(struct qwz_softc *, const uint8_t *);
int	qwz_awdl_data_tx(struct qwz_softc *, const uint8_t *, size_t);
int	qwz_awdl_data_tx_ex(struct qwz_softc *, const uint8_t *, size_t, uint32_t);
int	qwz_awdl_pool_ensure(struct qwz_softc *);
void	qwz_awdl_pool_destroy(struct qwz_softc *);
int	qwz_awdl_pool_tx(struct qwz_softc *, const uint8_t *, size_t, uint32_t);
void	qwz_awdl_slot_complete(struct qwz_softc *, const struct wmi_mgmt_tx_compl_event *);
void	qwz_awdl_pool_reap(struct qwz_softc *);
void	qwz_awdl_lane_info(struct qwz_softc *, struct qwz_awdl_lane *);
void	qwz_awdl_pool_log(struct qwz_softc *);
int	qwz_awdl_vdev_params(struct qwz_softc *, const char *);
void	qwz_declare_dead(struct qwz_softc *, uint32_t reason, const char *detail);
void	qwz_clear_dead(struct qwz_softc *, const char *where);
void	qwz_wake_all_waiters(struct qwz_softc *);
void	qwz_fw_epoch_reset(struct qwz_softc *);
void	qwz_note_wait_timeout(struct qwz_softc *, const char *what, uint32_t ev0);
void	qwz_flight_note(struct qwz_softc *, int dir, uint32_t id);
void	qwz_flight_dump(struct qwz_softc *);
void	qwz_health_log(struct qwz_softc *, unsigned int wdskip);
void	qwz_evt_note(struct qwz_softc *, uint32_t id, struct mbuf *, const char *what);
void	qwz_dossier(struct qwz_softc *);
int	qwz_inject(struct qwz_softc *, int mode, int arg);
int	qwz_wmi_force_fw_hang(struct qwz_softc *, uint32_t type, uint32_t delay_ms);
struct ath11k_peer *qwz_peer_find_bss(struct qwz_softc *, struct qwz_vif *, const uint8_t *bssid);
void	qwz_pci_wake_all(struct qwz_softc *);
void	qwz_pci_cached_ee_state(struct qwz_softc *, uint32_t *ee, uint32_t *state);
int	qwz_pci_link_alive(struct qwz_softc *);
int	qwz_inject_hold(struct qwz_softc *, const char *where);
int	qwz_inject_ones_active(struct qwz_softc *);
static inline int
qwz_is_dead(struct qwz_softc *sc)
{
	return (__atomic_load_n(&sc->sc_life, __ATOMIC_ACQUIRE) & QWZ_LIFE_DEAD) != 0;
}
#define QWZ_CRASHED(sc)	((((sc)->sc_flags) & (1 << ATH11K_FLAG_CRASH_FLUSH)) || qwz_is_dead(sc))
'''
    s += decls
    with open(os.path.join(OUT, "qwzvar.h"), "w", encoding="utf-8", newline="\n") as f:
        f.write(s)


def apply_common_cxx_fixes(s: str) -> str:
    # C++-safe container_of
    s = re.sub(
        r'#define container_of\(ptr, type, member\) \(\{\s*\\\n\s*const __typeof\( \(\(type \*\)0\)->member \) \*__mptr = \(ptr\);\s*\\\n\s*\(type \*\)\( \(char \*\)__mptr - offsetof\(type,member\) \);\}\)',
        '#define container_of(ptr, type, member) \\\n\t((type *)((char *)(ptr) - offsetof(type, member)))',
        s,
    )
    # Implicit casts from void * fields commonly used in OpenBSD
    s = s.replace("struct qwz_softc *sc = ifp->if_softc;", "struct qwz_softc *sc = (struct qwz_softc *)(ifp->if_softc);")
    s = s.replace("struct qwz_softc *sc = ic->ic_softc;", "struct qwz_softc *sc = (struct qwz_softc *)(ic->ic_softc);")
    s = s.replace("struct qwz_softc *sc = arg;", "struct qwz_softc *sc = (struct qwz_softc *)(arg);")
    s = s.replace("struct qwz_softc *sc = (void *)psc;", "struct qwz_softc *sc = (struct qwz_softc *)((void *)psc);")
    s = s.replace("struct qwz_softc *sc = (void *)self;", "struct qwz_softc *sc = (struct qwz_softc *)((void *)self);")
    s = s.replace("struct qwz_pci_softc *psc = arg;", "struct qwz_pci_softc *psc = (struct qwz_pci_softc *)(arg);")
    s = s.replace("struct pci_attach_args *pa = aux;", "struct pci_attach_args *pa = (struct pci_attach_args *)(aux);")
    s = s.replace("struct ieee80211_node *ni = (void *)ic->ic_bss;", "struct ieee80211_node *ni = (struct ieee80211_node *)((void *)ic->ic_bss);")
    s = s.replace("strnlen(input, input_len)", "strnlen((const char *)input, input_len)")
    s = s.replace("return QWZ_DMA_KVA(ring->dmamem) + offset;", "return (uint8_t *)QWZ_DMA_KVA(ring->dmamem) + offset;")
    s = s.replace("return addr + offset;", "return ((uint8_t *)addr) + offset;")
    s = s.replace("vec = QWZ_DMA_KVA(psc->amss_vec);", "vec = (struct qwz_dma_vec_entry *)(QWZ_DMA_KVA(psc->amss_vec));")
    s = s.replace("vec = QWZ_DMA_KVA(vec_adm);", "vec = (struct qwz_dma_vec_entry *)(QWZ_DMA_KVA(vec_adm));")
    s = s.replace("e = qwz_pci_cmd_ring_get_elem(", "e = (struct qwz_mhi_ring_element *)(qwz_pci_cmd_ring_get_elem(")
    s = s.replace("e = qwz_pci_xfer_ring_get_elem(", "e = (struct qwz_mhi_ring_element *)(qwz_pci_xfer_ring_get_elem(")
    s = s.replace("e = qwz_pci_event_ring_get_elem(", "e = (struct qwz_mhi_ring_element *)(qwz_pci_event_ring_get_elem(")
    s = re.sub(r'(e = \(struct qwz_mhi_ring_element \*\)\(qwz_pci_[a-z_]+_get_elem\([^\n;]+)\);', r'\1));', s)
    s = s.replace('qwz_pcic_get_user_msi_vector(sc, "CE", &msi_data_count,', 'qwz_pcic_get_user_msi_vector(sc, "CE", (int *)&msi_data_count,')
    return s


def port_qwx_c() -> None:
    s = open(os.path.join(UPSTREAM, "qwx.c"), encoding="utf-8").read()
    s = rename_qwx_to_qwz(s, is_qwz_c=True)

    # Replace OpenBSD header includes
    hdr_pat = re.compile(r'#include "bpfilter\.h".*?#include <net80211/ieee80211_radiotap\.h>', re.S)
    s, n = hdr_pat.subn('#include "qwz_compat.h"\n#include "qwz_mon.h"\n#include "qwz_signal.h"\n#include "qwz_awdlx.h"', s, count=1)
    assert n == 1, "Failed to replace qwx.c headers"

    s = s.replace('#include <dev/ic/qwzreg.h>', '#include "qwzreg.h"')
    s = s.replace('#include <dev/ic/qwzvar.h>', '#include "qwzvar.h"')
    s = s.replace("RBT_FOREACH(", "RB_FOREACH(")
    s = s.replace(
        "ieee80211_media_init(ifp, ieee80211_media_change,\n\t\t    ieee80211_media_status);",
        "ieee80211_media_init(ifp);",
    )
    s = s.replace(
        "struct cfdriver qwz_cd = {\n\tNULL, \"qwz\", DV_IFNET\n};",
        "#ifndef __APPLE__\nstruct cfdriver qwz_cd = {\n\tNULL, \"qwz\", DV_IFNET\n};\n#endif",
    )
    # Define qwz_debug unconditionally for qwz_sysctl.cpp
    s = s.replace(
        "#ifdef QWZ_DEBUG\nuint32_t\tqwz_debug",
        "uint32_t\tqwz_debug = 0;\n#ifdef QWZ_DEBUG_UNUSED",
    )
    # Track fw_initialized / sc_fw_epoch in qwz_init and qwz_core_deinit
    s = s.replace(
        "\terror = qwz_qmi_event_server_arrive(sc);\n\tif (error) {\n\t\tsplx(s);\n\t\treturn error;\n\t}",
        "\terror = qwz_qmi_event_server_arrive(sc);\n\tif (error) {\n\t\tsplx(s);\n\t\treturn error;\n\t}\n\tsc->fw_initialized = 1;\n\tsc->sc_fw_epoch++;",
        1,
    )
    s = s.replace(
        "\thal->num_shadow_reg_configured = 0;\n\n\tsplx(s);\n}",
        "\thal->num_shadow_reg_configured = 0;\n\tqwz_fw_epoch_reset(sc);\n\tsc->fw_initialized = 0;\n\n\tsplx(s);\n}",
        1,
    )
    s = apply_common_cxx_fixes(s)
    with open(os.path.join(OUT, "qwz.c"), "w", encoding="utf-8", newline="\n") as f:
        f.write(s)


def port_if_qwx_pci_c() -> None:
    s = open(os.path.join(UPSTREAM, "if_qwx_pci.c"), encoding="utf-8").read()
    s = rename_qwx_to_qwz(s)

    hdr_pat = re.compile(r'#include "bpfilter\.h".*?#include <dev/pci/pcidevs\.h>', re.S)
    s, n = hdr_pat.subn('#include "qwz_compat.h"', s, count=1)
    assert n == 1, "Failed to replace if_qwx_pci.c headers"

    s = s.replace('#include <dev/ic/qwzreg.h>', '#include "qwzreg.h"')
    s = s.replace('#include <dev/ic/qwzvar.h>', '#include "qwzvar.h"')
    s = s.replace("#ifdef QWZ_DEBUG \n/* Headers needed for RDDM dump */", "#if defined(QWZ_DEBUG) && !defined(__APPLE__)\n/* Headers needed for RDDM dump */")
    s = s.replace(
        "int\t\t\t rddm_triggered;",
        "int\t\t\t rddm_triggered;\n\tint\t\t\t sc_powered_down;",
        1,
    )
    s = s.replace(
        "const struct cfattach qwz_pci_ca = {",
        "#ifndef __APPLE__\nconst struct cfattach qwz_pci_ca = {",
        1,
    )
    s = s.replace(
        "int\nqwz_pci_match(struct device *parent, void *match, void *aux)\n{\n\treturn pci_matchbyid(aux, qwz_pci_devices, nitems(qwz_pci_devices));\n}",
        "#endif /* !__APPLE__ */\n\n#ifndef __APPLE__\nint\nqwz_pci_match(struct device *parent, void *match, void *aux)\n{\n\treturn pci_matchbyid(aux, qwz_pci_devices, nitems(qwz_pci_devices));\n}\n#endif",
        1,
    )
    s = s.replace("IEEE80211_C_ADDBA_OFFLOAD", "IEEE80211_C_TX_AMPDU_SETUP_IN_HW")
    s = s.replace("ieee80211_ifattach(ifp);", "ieee80211_ifattach(ifp, pa->pa_controller);")
    s = s.replace(
        "ieee80211_media_init(ifp, ieee80211_media_change,\n\t    ieee80211_media_status);",
        "ieee80211_media_init(ifp);",
    )
    # m_data -> mbuf_data / mbuf_setdata
    s = s.replace("void *o_data = xfer->m->m_data;", "void *o_data = mbuf_data(xfer->m);")
    s = s.replace(
        "\t\t\t\txfer->m->m_data = o_data;\n\t\t\t\txfer->m->m_len = xfer->m->m_pkthdr.len =\n\t\t\t\t    QWZ_PCI_XFER_MAX_DATA_SIZE;",
        "\t\t\t\tmbuf_setdata(xfer->m, o_data,\n\t\t\t\t    QWZ_PCI_XFER_MAX_DATA_SIZE);\n\t\t\t\tM_SETLEN(xfer->m, QWZ_PCI_XFER_MAX_DATA_SIZE);",
    )
    # Track sc_powered_down in power_up / power_down
    s = s.replace(
        "\tpsc->register_window = 0;\n\tclear_bit(ATH11K_FLAG_DEVICE_INIT_DONE, sc->sc_flags);",
        "\tpsc->sc_powered_down = 0;\n\tpsc->register_window = 0;\n\tclear_bit(ATH11K_FLAG_DEVICE_INIT_DONE, sc->sc_flags);",
        1,
    )
    s = s.replace(
        "\tqwx_pci_sw_reset(sc, false);",
        "\tqwx_pci_sw_reset(sc, false);",
    )
    s = s.replace(
        "\tqwz_pci_sw_reset(sc, false);\n}",
        "\tqwz_pci_sw_reset(sc, false);\n\tpsc->sc_powered_down = 1;\n}",
        1,
    )
    # Disable INTx when MSI is toggled
    s = s.replace(
        "\tpci_conf_write(psc->sc_pc, psc->sc_tag,  psc->sc_msi_off + PCI_MSI_MC,\n\t    val);\n}",
        "\tpci_conf_write(psc->sc_pc, psc->sc_tag,  psc->sc_msi_off + PCI_MSI_MC,\n\t    val);\n"
        "#ifdef __APPLE__\n"
        "\t{\n"
        "\t\tpcireg_t cmd = pci_conf_read(psc->sc_pc, psc->sc_tag, PCI_COMMAND_STATUS_REG);\n"
        "\t\tpci_conf_write(psc->sc_pc, psc->sc_tag, PCI_COMMAND_STATUS_REG,\n"
        "\t\t    (cmd & 0xffff) | PCI_COMMAND_INTERRUPT_DISABLE);\n"
        "\t}\n"
        "#endif\n}",
        1,
    )

    macos_tail = '''
#ifdef __APPLE__
static void
qwz_pci_disestablish_all(struct qwz_pci_softc *psc)
{
	int i;

	for (i = 0; i < QWZ_NUM_MSI_VEC; i++) {
		if (psc->sc_ih[i] != NULL) {
			pci_intr_disestablish(psc->sc_pc, psc->sc_ih[i]);
			psc->sc_ih[i] = NULL;
		}
	}
}

void
qwz_pci_cached_ee_state(struct qwz_softc *sc, uint32_t *ee, uint32_t *state)
{
	struct qwz_pci_softc *psc = (struct qwz_pci_softc *)sc;

	if (ee != NULL)
		*ee = psc != NULL ? psc->bhi_ee : 0;
	if (state != NULL)
		*state = psc != NULL ? psc->mhi_state : 0;
}

int
qwz_pci_link_alive(struct qwz_softc *sc)
{
	struct qwz_pci_softc *psc = (struct qwz_pci_softc *)sc;
	pcireg_t id;

	if (psc == NULL || qwz_inject_ones_active(sc))
		return 0;
	id = pci_conf_read(psc->sc_pc, psc->sc_tag, 0);
	return id != 0xffffffffU && id != 0;
}

void
qwz_pci_wake_all(struct qwz_softc *sc)
{
	struct qwz_pci_softc *psc = (struct qwz_pci_softc *)sc;
	int i;

	if (psc == NULL)
		return;
	wakeup(&psc->bhi_ee);
	wakeup(&psc->mhi_state);
	wakeup(&psc->bhie_off);
	for (i = 0; i < nitems(psc->xfer_rings); i++)
		wakeup(&psc->xfer_rings[i].cmd_status);
}

struct qwz_softc *
qwz_pci_macos_alloc(void)
{
	struct qwz_pci_softc *psc;

	psc = malloc(sizeof(*psc), M_DEVBUF, M_WAITOK | M_ZERO);
	if (psc == NULL)
		return NULL;
	strlcpy(psc->sc_sc.sc_dev.dv_xname, "qwz0",
	    sizeof(psc->sc_sc.sc_dev.dv_xname));
	return &psc->sc_sc;
}

void
qwz_pci_macos_quiesced_detach(struct qwz_softc *sc)
{
	struct qwz_pci_softc *psc = (struct qwz_pci_softc *)sc;

	qwz_pci_disestablish_all(psc);
	free(psc, M_DEVBUF, sizeof(*psc));
}

void
qwz_pci_macos_free(struct qwz_softc *sc)
{
	free(sc, M_DEVBUF, sizeof(struct qwz_pci_softc));
}

int
qwz_pci_macos_attach(struct qwz_softc *sc, struct pci_attach_args *pa)
{
	struct ieee80211com *ic = &sc->sc_ic;

	qwz_pci_attach(NULL, &sc->sc_dev, pa);
	if (ic->ic_if.if_softc != sc)
		return ENXIO;

	qwz_compat_run_mountroot();
	if (qwz_stage_parked())
		return QWZ_EPARKED;
	if (IEEE80211_ADDR_EQ(ic->ic_myaddr, etheranyaddr)) {
		printf("%s: firmware did not report a MAC address\\n",
		    sc->sc_dev.dv_xname);
		return EIO;
	}
	return 0;
}

void
qwz_pci_macos_detach(struct qwz_softc *sc)
{
	struct qwz_pci_softc *psc = (struct qwz_pci_softc *)sc;

	if (sc->sc_ic.ic_if.if_softc == sc)
		qwz_pci_detach(&sc->sc_dev, 0);
	qwz_pci_disestablish_all(psc);
	qwz_compat_set_life(NULL);
	free(psc, M_DEVBUF, sizeof(*psc));
}
#endif /* __APPLE__ */
'''
    s = apply_common_cxx_fixes(s) + macos_tail
    with open(os.path.join(OUT, "if_qwz_pci.c"), "w", encoding="utf-8", newline="\n") as f:
        f.write(s)


if __name__ == "__main__":
    port_qwxreg()
    port_qwxvar()
    port_qwx_c()
    port_if_qwx_pci_c()
    print("Ported qwxreg.h, qwxvar.h, qwx.c, if_qwx_pci.c -> wifi/qwz/")
