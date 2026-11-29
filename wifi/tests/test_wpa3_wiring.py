#!/usr/bin/env python3
"""WPA3-Personal (W3): the switches and the gates around the SAE exchange, read from the production sources.

Off (no -itlwmwpa3 boot argument, or debug.qwz.wpa3 0) must mean the released behaviour: no management frame
protection offered, no SAE, every WPA2/WPA3 network shown and joined as WPA2. These checks pin the places that
guarantee it, and the pieces management frame protection needs on this chip (as Linux ath12k does them).
"""
from pathlib import Path
import re

root = Path(__file__).resolve().parents[1]
n80211 = root / 'itl80211/openbsd/net80211'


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


pci, qwz, sysctl, life = text('qwz/if_qwz_pci.c'), text('qwz/qwz.c'), text('qwz/qwz_sysctl.cpp'), text('qwz/qwz_life.h')
node, output, proto = (n80211 / 'ieee80211_node.c').read_text(), (n80211 / 'ieee80211_output.c').read_text(), (n80211 / 'ieee80211_proto.c').read_text()
pae_out, var, ioctl = (n80211 / 'ieee80211_pae_output.c').read_text(), (n80211 / 'ieee80211_var.h').read_text(), (n80211 / 'ieee80211_ioctl.c').read_text()
wcl, v2 = text('airport/WCL/WCL.cpp'), text('airport/AirportItlwmV2.cpp')

# ---- the switch: off by default, on only by the boot argument or the sysctl, applied in one place
assert re.search(r'int qwz_wpa3 = 0, qwz_saehnp = 1;', sysctl)
for name in ('wpa3', 'saehnp'):
    assert 'SYSCTL_INT(_debug_qwz, OID_AUTO, %s, CTLFLAG_RW | CTLFLAG_LOCKED' % name in sysctl
    assert 'sysctl_register_oid(&sysctl__debug_qwz_%s);' % name in sysctl and 'sysctl_unregister_oid(&sysctl__debug_qwz_%s);' % name in sysctl
assert 'extern int qwz_wpa3, qwz_saehnp;' in life
sync = function(pci, 'qwz_wpa3_sync')
assert 'ic->ic_wpa3 = qwz_wpa3 != 0;' in sync and 'ic->ic_caps |= IEEE80211_C_MFP;' in sync and 'ic->ic_caps &= ~IEEE80211_C_MFP;' in sync
attach = function(pci, 'qwz_pci_attach')
assert 'qwz_wpa3 = PE_parse_boot_argn("-itlwmwpa3", &wpa3, sizeof(wpa3)) ? 1 : 0;' in attach and 'qwz_wpa3_sync(ic);' in attach
# nothing else in the driver grants the capability or sets the stack's switch
others = ''.join(text(str(p.relative_to(root))) for d in ('qwz', 'airport', 'controller', 'itl80211') for p in (root / d).rglob('*')
                 if p.suffix in ('.c', '.cpp', '.h', '.hpp') and p.name != 'if_qwz_pci.c')
assert 'ic_caps |= IEEE80211_C_MFP' not in others and not re.search(r'ic_wpa3\s*=[^=]', others)
# a join applies the switch after leaving the old association and before any of the new one's setup
join = wcl[wcl.index('IOReturn AirportItlwmSkywalkInterface::startWCLJoin('):]
assert join.index('leaveWCLNetwork();') < join.index('qwz_wpa3_sync(ic);') < join.index('ieee80211_disable_rsn(ic);') < join.index('ieee80211_ioctl_setwpaparms(ic, &wpa)')
# macOS is told the card does SAE, and shown SAE networks as such, only with the switch on
assert 'if (qwz_capsae == 1 || qwz_capsae == 3 || qwz_wpa3 != 0) {' in v2
assert re.search(r'if \(!AirportWCL::showsSAE\(qwz_wpa3 != 0, qwz_saehnp != 0,\s*AirportWCL::advertisesSAEH2E\(', wcl)
# an SAE join with the switch off is refused, not turned into something else
sae_join = join[join.index('if (sae) {'):join.index('} else if (personal) {')]
assert 'if (!ic->ic_wpa3 ||' in sae_join and 'return kIOReturnUnsupported;' in sae_join

# ---- the stack: every SAE step sits behind ieee80211_node_allow_wpa3, which starts with the switch
allow = function(node, 'ieee80211_node_allow_wpa3')
assert allow.index('if (!ic->ic_wpa3)') < allow.index('return 0;') < allow.index('ieee80211_sae_method(ic, ni)')
for needed in ('(ic->ic_caps & IEEE80211_C_MFP) == 0', '(ni->ni_rsncaps & IEEE80211_RSNCAP_MFPC) == 0', '(ni->ni_rsnakms & IEEE80211_AKM_SAE) == 0'):
    assert needed in allow, needed
assert 'if (ieee80211_node_allow_wpa3(ic, ni) && status == IEEE80211_STATUS_SUCCESS) {' in function(output, 'ieee80211_get_auth')
assert '!ieee80211_node_allow_wpa3(ic, ni))\n\t\tgoto discard;' in function(proto, 'ieee80211_auth_sae')
choose = function(node, 'ieee80211_choose_rsnparams')
assert re.search(r'if \(ic->ic_wpa3 && \(ni->ni_rsnakms & IEEE80211_AKM_SAE\) &&\s*ieee80211_sae_method\(ic, ni\) != IEEE80211_SAE_METHOD_NONE &&', choose)
# without management frame protection SHA-256 PSK is chosen only when it is the AP's only PSK form (plain PSK otherwise)
assert '((ic->ic_caps & IEEE80211_C_MFP) || !(ni->ni_rsnakms & IEEE80211_AKM_PSK)))' in choose

# ---- the two password-element methods
m = function(var, 'ieee80211_sae_method')
assert 'if (ni->ni_rsnxecaps & IEEE80211_RSNXECAP_H2E)' in m and 'ic->ic_sae_pt_valid ? IEEE80211_SAE_METHOD_H2E' in m
assert 'ic->ic_sae_password_len != 0 ? IEEE80211_SAE_METHOD_HNP' in m
jb = function(node, 'ieee80211_node_join_bss')
assert jb.index('ieee80211_sae_derive_password_elem(ic->ic_sae_pwe,') < jb.index('sae_pwe_hunt_and_peck(ic->ic_sae_pwe,')
assert 'ic->ic_sae_password, ic->ic_sae_password_len) == SAE_OK ? 0 : -1;' in jb
# the raw password is kept only when hunting-and-pecking is allowed, and erased with the token
assert re.search(r'if \(qwz_saehnp != 0 && join\.keyLength <= sizeof\(ic->ic_sae_password\)\) \{\s*memcpy\(ic->ic_sae_password, join\.key, join\.keyLength\);', sae_join)
dis = function(ioctl, 'ieee80211_disable_rsn')
assert 'explicit_bzero(ic->ic_sae_password, sizeof(ic->ic_sae_password));' in dis and 'ic->ic_sae_password_len = 0;' in dis
assert 'explicit_bzero(ic->ic_sae_pt, sizeof(ic->ic_sae_pt));' in dis
# this station's own RSN extension element goes only to an AP that offers hash-to-element, in both places it appears
assert output.count('(ni->ni_rsnakms & IEEE80211_AKM_SAE) &&\n\t      (ni->ni_rsnxecaps & IEEE80211_RSNXECAP_H2E) ?') == 1
assert '(ni->ni_rsnakms & IEEE80211_AKM_SAE) &&\n\t    (ni->ni_rsnxecaps & IEEE80211_RSNXECAP_H2E))\n\t\tfrm = ieee80211_add_rsnxe_h2e(frm);' in output
assert re.search(r'ni->ni_sae\.sae_state == SAE_STATE_ACCEPTED &&\s*\(ni->ni_rsnxecaps & IEEE80211_RSNXECAP_H2E\)\)[^\n]*\n\s*frm = ieee80211_add_rsnxe_h2e\(frm\);', pae_out)
# the build takes the hunting-and-pecking code in
build = text('build.sh')
assert 'CORE=$(find itl80211 include/HAL qwz firmware sae -name' in build and ' -I sae\n' in build

# ---- management frame protection on this chip
for fn in ('qwz_set_key', 'qwz_delete_key'):
    assert 'k->k_cipher == IEEE80211_CIPHER_BIP' in function(qwz, fn), fn + ': the group management key stays in software'
tx = function(qwz, 'qwz_tx')
assert tx.index('if (wh->i_fc[1] & IEEE80211_FC1_PROTECTED) {') < tx.index('qwz_mgmt_tx_protect(ni, m)') < tx.index('return qwz_mac_mgmt_tx_wmi(sc, arvif, pdev_id, ni, m);')
protect = function(qwz, 'qwz_mgmt_tx_protect')
assert 'pn = ++k->k_tsc;' in protect and '(k->k_id << 6) | IEEE80211_WEP_EXTIV' in protect
assert 'len + IEEE80211_CCMP_HDRLEN + IEEE80211_CCMP_MICLEN' in protect
# a lengthened frame may be a chain: its head is copied, not read from the first mbuf
send = function(qwz, 'qwz_wmi_mgmt_send')
assert 'm_copydata(frame, 0, buf_len, frame_tlv->value);' in send and 'mtod(frame, void *)' not in send
rx = function(qwz, 'qwz_mgmt_rx_event')
assert 'rxi.rxi_flags |= IEEE80211_RXI_HWDEC;' in rx and 'm_adj(m, -IEEE80211_CCMP_MICLEN);' in rx
assert rx.index('rxi.rxi_flags |= IEEE80211_RXI_HWDEC;') < rx.rindex('ieee80211_input(ifp, m, ni, &rxi);')

# ---- the evidence lines never carry secrets: no format of a scalar, element, key or password next to an SAE line
for src in (node, output, proto, wcl):
    for line in re.findall(r'qwz_log\("airport: (?:sae|WCL join: WPA3)[^;]*;', src, re.S):
        assert not re.search(r'sae_(scalar|element|rand|kck|pmk\b)|ic_sae_p(t|we|assword)\b[^_]|join\.key\b[^L]', line), line

# ---- the public documentation names the switches
docs = (root.parent / 'docs/boot-arguments.md').read_text()
for word in ('-itlwmwpa3', 'debug.qwz.wpa3', 'debug.qwz.saehnp'):
    assert word in docs, 'docs/boot-arguments.md does not mention ' + word
print('ok')
