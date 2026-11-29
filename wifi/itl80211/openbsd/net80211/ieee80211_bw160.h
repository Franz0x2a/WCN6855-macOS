/*
 * macOS (WCN7850): whether a 5 GHz BSS operates a 160 MHz channel, and where its centre is, from what the access
 * point announces. A plain function of the announced fields, so it is tested on the build machine
 * (tests/test_he160.py).
 *
 * The rules are those of IEEE Std 802.11-2020 Tables 9-272 and 9-274 as Linux mac80211 applies them
 * (ieee80211_chandef_vht_oper, net/mac80211/util.c):
 *   - VHT Operation channel width 1 with a second centre (CCFS1) eight channels from the first (CCFS0);
 *   - the same with the second centre in the HT Operation element (CCFS2), which an access point uses when it
 *     runs 160 MHz with fewer streams than at 80 MHz (Extended NSS BW Support in its VHT capabilities);
 *   - the deprecated channel width 2, where CCFS0 is the 160 MHz centre.
 * One addition: an access point whose HE capabilities offer 160 MHz while its VHT capabilities offer neither
 * 160 MHz nor extended NSS is taken at its word when it announces a second centre.
 *
 * Copyright (c) 2026 Marc051297
 * SPDX-License-Identifier: GPL-2.0-or-later
 */
#ifndef _NET80211_IEEE80211_BW160_H_
#define _NET80211_IEEE80211_BW160_H_

/*
 * ap_vhtcaps: the access point's own VHT capabilities information (not the negotiated value);
 * ap_he160: non-zero when its HE PHY capabilities offer 160 MHz in 5 GHz;
 * op_width, ccfs0, ccfs1: the VHT Operation Information (from the VHT Operation element, or from the HE Operation
 * element when it carries one); ccfs2: from the HT Operation element; primary_mhz: the primary channel.
 * Returns the centre of the 160 MHz channel in MHz, or 0 when the BSS does not run one.
 */
static inline uint16_t
ieee80211_bss_160_center_mhz(uint32_t ap_vhtcaps, int ap_he160, uint8_t op_width, uint8_t ccfs0, uint8_t ccfs1,
    uint8_t ccfs2, uint16_t primary_mhz)
{
	const unsigned supp_chwidth = (ap_vhtcaps >> 2) & 3;	/* Supported Channel Width Set */
	const unsigned ext_nss_bw = (ap_vhtcaps >> 30) & 3;	/* Extended NSS BW Support */
	unsigned ccf1, center_ch = 0, center, d;
	int support_160 = 1;

	switch ((supp_chwidth << 4) | ext_nss_bw) {
	case 0x01:
	case 0x02:
	case 0x03:
		ccf1 = ccfs2;
		break;
	case 0x10:
		ccf1 = ccfs1;
		break;
	case 0x11:
	case 0x12:
		ccf1 = ccfs1 ? ccfs1 : ccfs2;
		break;
	case 0x13:
	case 0x20:
	case 0x23:
		ccf1 = ccfs1;
		break;
	case 0x00:
	default:
		ccf1 = 0;
		support_160 = 0;
		break;
	}
	if (!support_160 && ap_he160) {
		ccf1 = ccfs1 ? ccfs1 : ccfs2;
		support_160 = 1;
	}

	switch (op_width) {
	case 1:		/* 80 MHz, or 160 MHz when a second centre is eight channels away */
		if (support_160 && ccf1 != 0 && (ccf1 > ccfs0 ? ccf1 - ccfs0 : ccfs0 - ccf1) == 8)
			center_ch = ccf1;
		break;
	case 2:		/* 160 MHz, deprecated encoding */
		if (support_160)
			center_ch = ccfs0;
		break;
	default:
		break;
	}
	if (center_ch == 0 || primary_mhz < 5000 || primary_mhz > 5900)
		return 0;
	/* The primary 20 MHz channel is one of the eight inside: 10, 30, 50 or 70 MHz from the centre. */
	center = 5000 + 5 * center_ch;
	d = primary_mhz > center ? primary_mhz - center : center - primary_mhz;
	if (d != 10 && d != 30 && d != 50 && d != 70)
		return 0;
	return (uint16_t)center;
}

#endif /* _NET80211_IEEE80211_BW160_H_ */
