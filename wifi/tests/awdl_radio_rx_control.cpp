#include "../qwz/qwz_radio_rx.h"
#include <cassert>
#include <cerrno>
#include <cstdio>
#include <vector>

struct Harness {
    qwz_radio_rx_state state{};
    qwz_radio_rx_facts facts{7,0,0,1,1,1,1,0,0,1};
    uint64_t now=1000000000;
    int result=0;
    std::vector<int> sent;
    static int send(void *arg,int enable) {
        auto &h=*static_cast<Harness *>(arg);
        assert(h.facts.ready && !h.facts.external_owner && !h.facts.scanning && h.facts.credits);
        if(enable) assert(h.facts.requested && h.facts.native_listener && h.facts.same_channel && h.facts.supported);
        else assert(h.state.lease);
        h.sent.push_back(enable);
        return h.result;
    }
    void tick() { qwz_radio_rx_reconcile(&state,&facts,now,send,this); }
};

int main() {
    // Default-off must never touch firmware, for every combination of facts.
    for(unsigned flags=0;flags<256;++flags) {
        Harness h;
        h.facts.ready=flags&1;h.facts.native_listener=flags&2;h.facts.same_channel=flags&4;
        h.facts.supported=flags&8;h.facts.external_owner=flags&16;
        h.facts.scanning=flags&32;h.facts.credits=flags&64;
        h.tick();qwz_radio_rx_invalidate(&h.state);h.tick();
        assert(h.sent.empty() && !h.state.lease);
    }
    // Each missing admission prerequisite prevents an initial enable.
    for(int scenario=0;scenario<7;++scenario) {
        Harness h;h.facts.requested=1;
        switch(scenario) {
        case 0:h.facts.ready=0;break;case 1:h.facts.native_listener=0;break;
        case 2:h.facts.same_channel=0;break;case 3:h.facts.supported=0;break;
        case 4:h.facts.external_owner=1;break;case 5:h.facts.scanning=1;break;
        case 6:h.facts.credits=0;break;
        }
        h.tick();assert(h.sent.empty() && !h.state.lease);
    }
    {
        Harness h;h.facts.requested=1;h.tick();
        assert(h.sent==std::vector<int>{1} && h.state.lease && !h.state.dirty);
        for(unsigned i=0;i<1000;++i)h.tick();
        assert(h.sent.size()==1); // no per-tick command traffic
        h.facts.scanning=1;qwz_radio_rx_invalidate(&h.state);h.tick();
        assert(h.sent.size()==1 && h.state.dirty);
        h.facts.scanning=0;h.tick();
        assert(h.sent.size()==2 && h.sent.back()==1 && h.state.enable_submissions==2);
        h.facts.requested=0;h.tick();
        assert(h.sent.back()==0 && !h.state.lease && h.state.disable_submissions==1);
        h.tick();assert(h.sent.size()==3);
    }
    {
        Harness h;h.facts.requested=1;h.result=ENOMEM;
        for(unsigned attempt=0;attempt<4;++attempt) {
            h.tick();assert(h.sent.size()==attempt+1 && h.state.lease);
            h.tick();assert(h.sent.size()==attempt+1); // one-second retry spacing
            h.now+=1000000000;
        }
        h.now+=100000000000ULL;h.tick();assert(h.sent.size()==4 && h.state.status==QWZ_RADIO_RX_FAILED);
        ++h.facts.request_generation;h.result=0;h.tick();
        assert(h.sent.size()==5 && h.state.enable_submissions==1);
        h.facts.ready=0;h.facts.requested=0;h.tick();
        assert(h.sent.size()==5 && h.state.lease); // unavailable transport is not a successful restore
        h.facts.ready=1;h.facts.credits=0;h.tick();assert(h.state.lease);
        h.facts.credits=1;h.facts.scanning=1;h.tick();assert(h.state.lease);
        h.facts.scanning=0;h.facts.external_owner=1;h.tick();assert(h.state.lease);
        h.facts.external_owner=0;h.facts.supported=0;h.tick();
        assert(h.sent.back()==0 && !h.state.lease); // still clean up our earlier lease
    }
    {
        Harness h;h.facts.requested=1;h.tick();
        h.facts.same_channel=0;h.result=EAGAIN;h.tick();
        assert(h.state.lease && h.state.last_error==EAGAIN);
        h.now+=1000000000;h.result=0;h.tick();
        assert(!h.state.lease && h.sent.back()==0);
        h.facts.same_channel=1;h.tick();
        const auto n=h.sent.size();
        ++h.facts.epoch;h.facts.native_listener=0;h.tick();
        assert(h.sent.size()==n && !h.state.lease); // no old-epoch disable or stale re-enable
        h.facts.native_listener=1;h.facts.supported=0;h.tick();assert(h.sent.size()==n);
        h.facts.supported=1;h.tick();assert(h.sent.size()==n+1 && h.sent.back()==1);
    }
    // Random transitions exercise cross-products of shutdown, scan, credits,
    // unsupported firmware and epoch changes against the sender invariants.
    Harness h;uint32_t random=1;
    for(unsigned i=0;i<25000;++i) {
        random=random*1664525+1013904223;
        h.facts.requested=random&1;h.facts.ready=random&2;h.facts.native_listener=random&4;
        h.facts.same_channel=random&8;h.facts.supported=random&16;h.facts.external_owner=random&32;
        h.facts.scanning=random&64;h.facts.credits=random&128;
        if(random&256)qwz_radio_rx_invalidate(&h.state);
        if(random&512)++h.facts.request_generation;
        if(random&1024)++h.facts.epoch;
        h.result=random&2048 ? EAGAIN : 0;h.now+=2000000000ULL;h.tick();
    }
    assert(qwz_radio_service_bit(145)==QWZ_RADIO_SVC_RX_PROMISC);
    assert(!qwz_radio_service_bit(146) && !qwz_radio_service_bit(UINT32_MAX));
    puts("Qualcomm persistent RX control: passed (offline, no firmware/RF verification)");
}
