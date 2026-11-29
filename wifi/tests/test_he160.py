#!/usr/bin/env python3
"""160 MHz (W160): whether a BSS runs a 160 MHz channel and where its centre is (ieee80211_bw160.h, built on the
build machine), and the places that decide whether an 802.11ax join uses it, read from the production sources.

Off (no -qwzhe160 boot argument, or debug.qwz.he160 0) must mean the behaviour of w2: this station's HE
capabilities hold no 160 MHz, no join is wider than 80 MHz, and the frames it sends are the same.
"""
from pathlib import Path
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
n80211 = root / 'itl80211/openbsd/net80211'

HARNESS = r'''
#include <stdint.h>
#include <stdio.h>
#include "ieee80211_bw160.h"
int main(void) {
	unsigned caps, he, w, c0, c1, c2, mhz;
	while (scanf("%x %u %u %u %u %u %u", &caps, &he, &w, &c0, &c1, &c2, &mhz) == 7) {
		printf("%u\n", (unsigned)ieee80211_bss_160_center_mhz(caps, (int)he, (uint8_t)w, (uint8_t)c0, (uint8_t)c1, (uint8_t)c2, (uint16_t)mhz));
		fflush(stdout);
	}
	return 0;
}
'''


def vht(width_set, ext_nss):
    """An access point's VHT capabilities with these two fields; the other bits are set to show they do not matter."""
    return 0x3391f9b2 & ~0xc000000c | (width_set << 2) | (ext_nss << 30)


CH = lambda c: 5000 + 5 * c
# (AP VHT caps, AP offers HE 160, VHT op width, ccfs0, ccfs1, HT op ccfs2, primary MHz) -> centre MHz or 0
CASES = [
    # channel 44 inside 36-64, centre channel 50: the three ways an access point announces it
    ((vht(1, 0), 1, 1, 42, 50, 0, CH(44)), CH(50), 'second centre in the VHT Operation element'),
    ((vht(0, 1), 1, 1, 42, 0, 50, CH(44)), CH(50), 'second centre in the HT Operation element (fewer streams at 160 MHz)'),
    ((vht(0, 2), 1, 1, 42, 0, 50, CH(44)), CH(50), 'the same, extended NSS value 2'),
    ((vht(0, 3), 1, 1, 42, 0, 50, CH(44)), CH(50), 'the same, extended NSS value 3'),
    ((vht(1, 0), 1, 2, 50, 0, 0, CH(44)), CH(50), 'deprecated channel width 2'),
    ((vht(1, 0), 0, 1, 42, 50, 0, CH(44)), CH(50), 'the VHT rule does not depend on the HE capabilities'),
    # every primary channel of the block gives the same centre
    *[((vht(1, 0), 1, 1, 42 if c <= 48 else 58, 50, 0, CH(c)), CH(50), 'primary %d' % c) for c in (36, 40, 44, 48, 52, 56, 60, 64)],
    # the other 5 GHz blocks
    ((vht(1, 0), 1, 1, 106, 114, 0, CH(100)), CH(114), '100-128'),
    ((vht(1, 0), 1, 1, 122, 114, 0, CH(128)), CH(114), '100-128 from the upper half'),
    ((vht(1, 0), 1, 1, 155, 163, 0, CH(149)), CH(163), '149-177'),
    # which second centre counts, by the access point's own VHT capabilities (IEEE 802.11-2020 Table 9-272)
    ((vht(1, 1), 1, 1, 42, 50, 0, CH(44)), CH(50), '0x11: the VHT one when present'),
    ((vht(1, 1), 1, 1, 42, 0, 50, CH(44)), CH(50), '0x11: else the HT one'),
    ((vht(1, 2), 1, 1, 42, 0, 50, CH(44)), CH(50), '0x12: else the HT one'),
    ((vht(1, 3), 1, 1, 42, 0, 50, CH(44)), 0, '0x13: the VHT one only'),
    ((vht(2, 0), 1, 1, 42, 50, 0, CH(44)), CH(50), '0x20: the VHT one'),
    ((vht(2, 0), 1, 1, 42, 0, 50, CH(44)), 0, '0x20: the HT one does not count'),
    ((vht(1, 0), 1, 1, 42, 0, 50, CH(44)), 0, '0x10: the HT one does not count'),
    ((vht(0, 1), 1, 1, 42, 50, 0, CH(44)), 0, '0x01: the VHT one does not count'),
    # an access point whose VHT capabilities offer neither: only its HE capabilities make a second centre count
    ((vht(0, 0), 1, 1, 42, 50, 0, CH(44)), CH(50), 'HE offers 160 MHz, second centre in the VHT element'),
    ((vht(0, 0), 1, 1, 42, 0, 50, CH(44)), CH(50), 'HE offers 160 MHz, second centre in the HT element'),
    ((vht(0, 0), 0, 1, 42, 50, 0, CH(44)), 0, 'neither VHT nor HE offers 160 MHz'),
    ((vht(0, 0), 0, 2, 50, 0, 0, CH(44)), 0, 'the same with the deprecated width'),
    # not a 160 MHz BSS
    ((vht(1, 0), 1, 1, 42, 0, 0, CH(44)), 0, 'plain 80 MHz'),
    ((vht(0, 1), 1, 1, 42, 0, 0, CH(44)), 0, 'plain 80 MHz, extended NSS access point'),
    ((vht(1, 0), 1, 0, 0, 0, 0, CH(44)), 0, '20/40 MHz'),
    ((vht(2, 0), 1, 1, 42, 106, 0, CH(44)), 0, '80+80 MHz'),
    ((vht(1, 0), 1, 3, 42, 106, 0, CH(44)), 0, '80+80 MHz, deprecated width 3'),
    ((vht(1, 0), 1, 1, 42, 46, 0, CH(44)), 0, 'a second centre that is not eight channels away'),
    # a centre the primary channel does not lie in, or a channel outside 5 GHz
    ((vht(1, 0), 1, 1, 155, 163, 0, CH(44)), 0, 'primary channel outside the announced block'),
    ((vht(1, 0), 1, 2, 114, 0, 0, CH(44)), 0, 'the same with the deprecated width'),
    ((vht(1, 0), 1, 1, 42, 50, 0, CH(46)), 0, 'a primary frequency that is no channel of the block'),
    ((vht(1, 0), 1, 1, 42, 50, 0, 2437), 0, '2.4 GHz'),
]

with tempfile.TemporaryDirectory() as tmp:
    (Path(tmp) / 'main.c').write_text(HARNESS)
    exe = Path(tmp) / 'bw160'
    subprocess.run(['cc', '-O1', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                    '-I', str(n80211), '-o', str(exe), str(Path(tmp) / 'main.c')], check=True)
    feed = ''.join('%x %u %u %u %u %u %u\n' % args for args, _, _ in CASES)
    out = subprocess.run([str(exe)], input=feed, capture_output=True, text=True, check=True).stdout.split()
    assert len(out) == len(CASES)
    for (args, want, why), got in zip(CASES, out):
        assert int(got) == want, '%s: got %s, want %s' % (why, got, want)


def text(rel):
    return (root / rel).read_text()


def function(source, name):
    m = re.search(r'^' + re.escape(name) + r'\(', source, re.M)
    assert m, name
    end = source.index('{', m.start()) + 1
    depth = 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[m.start():end]


qwz, pci, sysctl, life, wcl = text('qwz/qwz.c'), text('qwz/if_qwz_pci.c'), text('qwz/qwz_sysctl.cpp'), text('qwz/qwz_life.h'), text('airport/WCL/WCL.cpp')
proto, output, node = (n80211 / 'ieee80211_proto.c').read_text(), (n80211 / 'ieee80211_output.c').read_text(), (n80211 / 'ieee80211_node.c').read_text()

# ---- the switch: off by default, on by the boot argument or the sysctl, applied to the capabilities in one place
assert re.search(r'^int qwz_he160 = 0;', sysctl, re.M) and 'extern int qwz_he160;' in life
assert 'SYSCTL_INT(_debug_qwz, OID_AUTO, he160, CTLFLAG_RW | CTLFLAG_LOCKED' in sysctl
assert 'sysctl_register_oid(&sysctl__debug_qwz_he160);' in sysctl and 'sysctl_unregister_oid(&sysctl__debug_qwz_he160);' in sysctl
assert 'qwz_he160 = PE_parse_boot_argn("-qwzhe160", &wpa3, sizeof(wpa3)) ? 1 : 0;' in function(pci, 'qwz_pci_attach')
sync = function(qwz, 'qwz_he160_sync')
on, off = sync[sync.index('if (qwz_he160 != 0 && sc->he160_fw && (ic->ic_flags & IEEE80211_F_HEON)) {'):sync.index('} else {')], sync[sync.index('} else {'):]
assert 'he->phy_cap_info[0] |= IEEE80211_HE_PHY_CAP0_CHANNEL_WIDTH_SET_160MHZ_IN_5G;' in on and 'ic->ic_vhtcaps_he160 = sc->vht160_bits;' in on
assert 'he->phy_cap_info[0] &= ~IEEE80211_HE_PHY_CAP0_CHANNEL_WIDTH_SET_160MHZ_IN_5G;' in off and 'ic->ic_vhtcaps_he160 = 0;' in off
assert 'uint16_t tx = 0xffff, rx = 0xffff;' in sync                     # off: no stream supports any rate at 160 MHz
# nothing else puts 160 MHz into this station's capabilities; ic_vhtcaps itself never holds it
setup = function(qwz, 'qwz_mac_setup_he_cap')
assert 'qwz_he160_sync(ic);' in setup and '|= IEEE80211_HE_PHY_CAP0_CHANNEL_WIDTH_SET_160MHZ_IN_5G' not in setup
assert 'vht_cap &= ~IEEE80211_VHTCAP_SUPP_CHAN_WIDTH_MASK;' in function(qwz, 'qwz_mac_setup_ht_vht_cap')
assert len(re.findall(r'ic_vhtcaps_he160\s*=[^=]', qwz + pci + wcl + proto + output + node)) == 2
join = wcl[wcl.index('IOReturn AirportItlwmSkywalkInterface::startWCLJoin('):]
assert join.index('leaveWCLNetwork();') < join.index('qwz_he160_sync(ic);') < join.index('ieee80211_disable_rsn(ic);')
# the stream count at 160 MHz is the firmware's ratio, as ath12k_get_nss_160mhz
nss = function(qwz, 'qwz_get_nss_160mhz')
assert re.search(r'case WMI_NSS_RATIO_1BY2_NSS:\s*return \(uint8_t\)\(max_nss >> 1\);', nss) and re.search(r'case WMI_NSS_RATIO_1_NSS:\s*return \(uint8_t\)max_nss;', nss)

# ---- the decision: both sides, at least one stream each way, and the access point's announcement
center = function(proto, 'ieee80211_he_160_center')
first = center[:center.index('uint16_t tx160')]
for needed in ('!(ic->ic_he_cap_elem.phy_cap_info[0] & IEEE80211_HE_PHY_CAP0_CHANNEL_WIDTH_SET_160MHZ_IN_5G)', '!IEEE80211_IS_CHAN_5GHZ(ni->ni_chan)',
               '!ieee80211_he_supported(ic, ni)', '!(ni->ni_he_cap_elem.phy_cap_info[0] & IEEE80211_HE_PHY_CAP0_CHANNEL_WIDTH_SET_160MHZ_IN_5G)'):
    assert needed in first, needed
assert 'if ((tx160 & 3) == 3 || (rx160 & 3) == 3)\n        return 0;' in center
assert 'ieee80211_bss_160_center_mhz(ni->ni_vhtcaps_peer, 1, width, ccfs0, ccfs1, ccfs2, ni->ni_chan->ic_freq)' in center
assert 'ni->ni_vhtcaps_peer = peer_vhtcap;' in function(node, 'ieee80211_setup_vhtcaps')      # the AP's own value, not the intersection
# the driver asks once, before the vdev starts, and everything else follows its record
auth = function(qwz, 'qwz_auth')
a0 = auth.index('ni->ni_he160_cf = 0;')
assert a0 < auth.index('uint16_t cf160 = ieee80211_he_160_center(ic, ni);') < auth.index('ni->ni_he160_cf = cf160;') < auth.index('ret = qwz_mac_vdev_start(sc, arvif, pdev->pdev_id);')
assert auth.index('if (arvif->he_bss) {', a0) < auth.index('uint16_t cf160 = ieee80211_he_160_center(ic, ni);')
# a firmware that refuses the 160 MHz vdev, or 160 MHz joins that do not complete, leave the station on 80 MHz
assert re.search(r'ret = qwz_mac_vdev_start\(sc, arvif, pdev->pdev_id\);\s*if \(ret && ni->ni_he160_cf != 0\) \{', auth)
fb = auth[auth.index('if (ret && ni->ni_he160_cf != 0) {'):]
assert fb.index('ni->ni_he160_cf = 0;') < fb.index('ni->ni_chw = IEEE80211_CHAN_WIDTH_80;') < fb.index('ret = qwz_mac_vdev_start(sc, arvif, pdev->pdev_id);')
assert 'ni->ni_chan->ic_center_freq1 = ni->ni_chan->ic_freq > cf160 ? cf160 + 40 : cf160 - 40;' in fb
assert 'if (cf160 != 0 && sc->he160_strikes >= 3)' in auth and 'sc->he160_strikes++;' in auth
assert re.search(r'/\* 4-way handshake done; authorize the BSS peer now\. \*/\s*sc->he160_strikes = 0;', qwz)
neg = function(proto, 'ieee80211_he_negotiate')
assert re.search(r'if \(ni->ni_he160_cf != 0 && ni->ni_chw == IEEE80211_CHAN_WIDTH_80 &&\s*ieee80211_he_160_center\(ic, ni\) == ni->ni_he160_cf\) \{\s*ni->ni_chw = IEEE80211_CHAN_WIDTH_160;', neg)

# ---- the association request offers 160 MHz only for such a join, in both elements
req = function(output, 'ieee80211_get_assoc_req')
assert 'const int he160 = ni->ni_he_requested && ni->ni_he160_cf != 0;' in req
assert 'ieee80211_add_vhtcaps_ext(frm, ic, he160 ? ic->ic_vhtcaps_he160 : 0);' in req and 'ieee80211_add_hecaps_ext(frm, ic, he160);' in req
he = function(output, 'ieee80211_add_hecaps_ext')
assert 'if (!with160)' in he and 'phy_cap_info[0] &= ~IEEE80211_HE_PHY_CAP0_CHANNEL_WIDTH_SET_160MHZ_IN_5G;' in he
assert 'if (with160 && (ic->ic_he_cap_elem.phy_cap_info[0] & IEEE80211_HE_PHY_CAP0_CHANNEL_WIDTH_SET_160MHZ_IN_5G)) {' in he
assert 'return ieee80211_add_vhtcaps_ext(frm, ic, 0);' in function(output, 'ieee80211_add_vhtcaps')    # probe requests: as before
assert 'LE_WRITE_4(frm, ic->ic_vhtcaps | extra);' in function(output, 'ieee80211_add_vhtcaps_ext')

# ---- the firmware: a 160 MHz vdev, and a peer in the 160 MHz mode, only from that record
chan = function(qwz, 'qwz_mac_vdev_chan_args') if re.search(r'^qwz_mac_vdev_chan_args\(', qwz, re.M) else None
src = chan if chan else qwz
assert re.search(r'if \(ni->ni_he160_cf != 0 && ni->ni_chw == IEEE80211_CHAN_WIDTH_160 &&\s*IEEE80211_IS_CHAN_5GHZ\(chan\) && arg->channel\.mode == MODE_11AX_HE80\) \{\s*'
                 r'arg->channel\.mode = MODE_11AX_HE160;\s*arg->channel\.band_center_freq1 = ni->ni_he160_cf;', src)
put = function(qwz, 'qwz_wmi_put_wmi_channel')      # the firmware gets the primary 80 MHz centre and the 160 MHz centre
assert 'chan->band_center_freq1 = center_freq1 + 40;' in put and 'chan->band_center_freq1 = center_freq1 - 40;' in put
assert 'chan->band_center_freq2 = arg->channel.band_center_freq1;' in put
width = function(qwz, 'qwz_vdev_width')
assert re.search(r'case MODE_11AX_HE160:[^\n]*\n\s*return 160;', width)
mode = function(qwz, 'qwz_peer_assoc_h_phymode')
assert 'width = ((ni->ni_flags & IEEE80211_NODE_HE) && ni->ni_he160_cf != 0) ? 160 : 80;' in mode
assert mode.index('if (vdev_width != 0 && width > vdev_width)') < mode.index('else if (width >= 160)\n\t\t\tphymode = MODE_11AX_HE160;')
pv = function(qwz, 'qwz_peer_assoc_h_vht')
assert re.search(r'if \(arg->peer_phymode == MODE_11AX_HE160\) \{\s*arg->bw_160 = true;', pv)
ph = function(qwz, 'qwz_peer_assoc_h_he')
assert 'switch (arg->peer_phymode == MODE_11AX_HE160 ? IEEE80211_CHAN_WIDTH_160 : IEEE80211_CHAN_WIDTH_80) {' in ph
assert 'arg->peer_bw_rxnss_override = QWZ_BW_NSS_MAP_ENABLE | (uint32_t)(nss_160 - 1);' in ph
assert re.search(r'#define QWZ_BW_NSS_MAP_ENABLE\s+\(1U << 31\)', qwz)
prep = qwz[qwz.index('\tqwz_peer_assoc_h_phymode(sc, ni, arg);'):]
assert prep.index('qwz_peer_assoc_h_phymode(sc, ni, arg);') < prep.index('qwz_peer_assoc_h_vht(sc, ni, arg);') < prep.index('qwz_peer_assoc_h_he(sc, ni, arg);')

# ---- the public documentation names the switch
docs = (root.parent / 'docs/boot-arguments.md').read_text()
for word in ('-qwzhe160', 'debug.qwz.he160'):
    assert word in docs, 'docs/boot-arguments.md does not mention ' + word
print('ok')
