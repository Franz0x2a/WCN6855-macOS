#include "QcaBluetoothHci.hpp"
#include <array>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <vector>

using namespace QcaBluetooth;

static Action parameters(State &state, uint8_t handle, uint8_t ownType = 1) {
    uint8_t bytes[28] = {0x36, 0x20, 25, handle};
    bytes[13] = ownType;
    return submitted(state, bytes, sizeof(bytes));
}

static State configured(unsigned sets = 1) {
    State state {};
    const uint8_t general[] = {5, 0x20, 6, 1, 2, 3, 4, 5, 0xc6};
    submitted(state, general, sizeof(general));
    for (unsigned handle = 0; handle < sets; ++handle) {
        const auto address = parameters(state, uint8_t(handle));
        assert(address.size == 10);
        addressSubmitted(state, address);
    }
    return state;
}

int main() {
    uint8_t enable[] = {0x39, 0x20, 6, 1, 1, 0, 0, 0, 0};
    State state = configured();
    auto plan = beforeEnable(state, enable, sizeof(enable));
    assert(plan.count == 1 && state.pendingEnable == 1);
    enableSubmitted(state, plan, 0);
    assert(beforeEnable(state, enable, sizeof(enable)).count == 1);
    enableSubmitted(state, plan, 1);
    assert(!state.pendingEnable && beforeEnable(state, enable, sizeof(enable)).count == 0);

    state = configured();
    uint8_t own[] = {0x35, 0x20, 7, 0, 6, 5, 4, 3, 2, 0xc1};
    submitted(state, own, sizeof(own));
    assert(!state.pendingEnable && !beforeEnable(state, enable, sizeof(enable)).count);
    state = State{};
    submitted(state, own, sizeof(own));
    auto address = parameters(state, 0);
    assert(address.size == 10 && !std::memcmp(address.bytes + 4, own + 4, 6));
    plan = beforeEnable(state, enable, sizeof(enable));
    assert(plan.count == 1 && !std::memcmp(plan.addresses[0].bytes + 4, own + 4, 6));
    assert(parameters(state, 1).size == 0);

    for (unsigned type : {0U, 2U, 3U, 255U}) {
        state = configured();
        parameters(state, 0, uint8_t(type));
        assert(!beforeEnable(state, enable, sizeof(enable)).count);
    }
    for (const auto &reset : {std::vector<uint8_t>{3, 0x0c, 0},
                             std::vector<uint8_t>{0x3c, 0x20, 1, 0},
                             std::vector<uint8_t>{0x3d, 0x20, 0}}) {
        state = configured();
        submitted(state, reset.data(), reset.size());
        assert(!beforeEnable(state, enable, sizeof(enable)).count);
    }

    state = configured(32);
    std::vector<uint8_t> maximum(257);
    maximum[0] = 0x39; maximum[1] = 0x20; maximum[2] = 254;
    maximum[3] = 1; maximum[4] = 63;
    for (unsigned index = 0; index < 63; ++index)
        maximum[5 + index * 4] = uint8_t(index);
    plan = beforeEnable(state, maximum.data(), maximum.size());
    assert(plan.count == 32 && plan.addresses[31].bytes[3] == 31);
    enableSubmitted(state, plan, 0x80000001U);
    assert(state.pendingEnable == 0x7ffffffeU);
    maximum[5] = 200;
    assert(beforeEnable(state, maximum.data(), maximum.size()).count == 30);
    maximum[5] = 255;
    assert(!beforeEnable(state, maximum.data(), maximum.size()).count);
    maximum[5] = 1;
    assert(!beforeEnable(state, maximum.data(), maximum.size()).count);
    maximum[5] = 200;
    for (size_t size = 0; size < maximum.size(); ++size)
        assert(!beforeEnable(state, maximum.data(), size).count);
    for (unsigned count = 0; count < 256; ++count) {
        maximum[4] = uint8_t(count);
        if (count != 63) assert(!beforeEnable(state, maximum.data(), maximum.size()).count);
    }
    assert(!beforeEnable(state, nullptr, 0).count);

    state = configured();
    plan = beforeEnable(state, enable, sizeof(enable));
    state.general[0] ^= 1;
    enableSubmitted(state, plan, 1);
    assert(state.pendingEnable == 1);
    enable[3] = 0;
    assert(!beforeEnable(state, enable, sizeof(enable)).count);

    for (unsigned enabled = 0; enabled < 256; ++enabled) {
        for (unsigned filter = 0; filter < 256; ++filter) {
            std::array<uint8_t, 9> commandBytes {{0x42, 0x20, 6, uint8_t(enabled), uint8_t(filter), 1, 0, 2, 0}};
            const auto original = commandBytes;
            const bool changed = disableDuplicateFilter(commandBytes.data(), commandBytes.size());
            assert(changed == (enabled == 1 && (filter == 1 || filter == 2)));
            for (size_t index = 0; index < commandBytes.size(); ++index)
                assert(commandBytes[index] == (changed && index == 4 ? 0 : original[index]));
        }
    }
    for (const auto &bytes : {std::array<uint8_t, 9>{{0x42, 0x20, 6, 1, 2, 0, 0, 1, 0}},
                             std::array<uint8_t, 9>{{0x42, 0x20, 6, 1, 2, 1, 0, 0, 0}},
                             std::array<uint8_t, 9>{{0x42, 0x20, 6, 1, 1, 128, 0, 1, 0}}}) {
        auto invalid = bytes;
        assert(!disableDuplicateFilter(invalid.data(), invalid.size()) && invalid == bytes);
    }
    std::array<uint8_t, 9> scan {{0x42, 0x20, 6, 1, 1, 0, 0, 0, 0}};
    for (size_t size = 0; size < scan.size(); ++size) assert(!disableDuplicateFilter(scan.data(), size));
    uint8_t legacy[] = {0x0c, 0x20, 2, 1, 1};
    assert(!disableDuplicateFilter(legacy, sizeof(legacy)) && legacy[4] == 1);
    assert(!disableDuplicateFilter(nullptr, 0));
    std::puts("PASS: first-enable policy, 32 sets, malformed lists, rotations and 65,536 scan/filter combinations");
}
