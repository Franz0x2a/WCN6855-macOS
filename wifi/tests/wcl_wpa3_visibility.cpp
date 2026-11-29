// Which networks macOS is shown as WPA3 (WCL.hpp: showsSAE, advertisesSAEH2E, selectWPA2TransitionMode), as
// publishWCLBeacon combines them: the SAE AKM stays visible only with WPA3 on and a password-element method this
// driver has for that AP; otherwise a WPA2/WPA3 network is shown as WPA2, as up to f2v.
#include <WCL.hpp>
#include <cassert>
#include <cstdio>
#include <vector>
namespace AirportWCL { void logJoinRaw(const void *, size_t) {} }

typedef std::vector<uint8_t> Bytes;

static Bytes rsn(std::vector<uint8_t> akms, uint16_t caps) {
    Bytes e = {48, 0, 1, 0, 0, 0x0f, 0xac, 4, 1, 0, 0, 0x0f, 0xac, 4, uint8_t(akms.size()), 0};
    for (uint8_t a : akms) { e.push_back(0); e.push_back(0x0f); e.push_back(0xac); e.push_back(a); }
    e.push_back(uint8_t(caps)); e.push_back(uint8_t(caps >> 8));
    e[1] = uint8_t(e.size() - 2);
    return e;
}
static Bytes join(std::vector<Bytes> parts) {
    Bytes out;
    for (const Bytes &p : parts) out.insert(out.end(), p.begin(), p.end());
    return out;
}
// What publishWCLBeacon hands to macOS for these elements under the two switches.
static Bytes published(Bytes ies, bool wpa3, bool hnp) {
    size_t length = ies.size();
    if (!AirportWCL::showsSAE(wpa3, hnp, AirportWCL::advertisesSAEH2E(ies.data(), ies.size())))
        length = AirportWCL::selectWPA2TransitionMode(ies.data(), ies.size());
    ies.resize(length);
    return ies;
}

int main() {
    const Bytes ssid = {0, 3, 'n', 'e', 't'};
    const Bytes h2e = {244, 1, 0x20}, noh2e = {244, 1, 0x00};
    const Bytes transition = rsn({2, 8}, 0x0080), psk = rsn({2}, 0x0080), wpa3only = rsn({8}, 0x00c0);

    // the rule itself
    assert(!AirportWCL::showsSAE(false, false, false) && !AirportWCL::showsSAE(false, true, true));
    assert(AirportWCL::showsSAE(true, false, true) && !AirportWCL::showsSAE(true, false, false));
    assert(AirportWCL::showsSAE(true, true, false) && AirportWCL::showsSAE(true, true, true));

    // hash-to-element is read from the RSN extension element only
    assert(AirportWCL::advertisesSAEH2E(join({ssid, transition, h2e}).data(), join({ssid, transition, h2e}).size()));
    assert(!AirportWCL::advertisesSAEH2E(join({ssid, transition, noh2e}).data(), join({ssid, transition, noh2e}).size()));
    assert(!AirportWCL::advertisesSAEH2E(join({ssid, transition}).data(), join({ssid, transition}).size()));

    const Bytes withH2E = join({ssid, transition, h2e}), without = join({ssid, transition});
    // WPA3 off: every transition network is shown as WPA2, with or without hash-to-element (as up to f2v)
    for (bool hnp : {false, true}) {
        assert(published(withH2E, false, hnp) == join({ssid, psk}));
        assert(published(without, false, hnp) == join({ssid, psk}));
    }
    // WPA3 on: a network with hash-to-element keeps its elements
    assert(published(withH2E, true, false) == withH2E && published(withH2E, true, true) == withH2E);
    // WPA3 on, an AP without hash-to-element: as it is only when hunting-and-pecking is allowed
    assert(published(without, true, true) == without);
    assert(published(without, true, false) == join({ssid, psk}));
    // a WPA3-only network is never rewritten into a WPA2 one, whatever the switches say
    const Bytes only = join({ssid, wpa3only, h2e});
    for (bool wpa3 : {false, true})
        for (bool hnp : {false, true})
            assert(published(only, wpa3, hnp) == only);
    // a plain WPA2 network is untouched
    const Bytes plain = join({ssid, psk});
    assert(published(plain, true, true) == plain && published(plain, false, false) == plain);
    puts("WPA3 visibility: ok");
    return 0;
}
