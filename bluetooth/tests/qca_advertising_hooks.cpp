#include "qca_kernel_mock.hpp"
#define QCABT_HOST_TEST 1
#include "../compat/QcaBluetoothHooks.inc"
#include <cstdio>
#include <utility>

struct Result {
    unsigned calls = 0;
    IOReturn status = 99;
    uint32_t bytes = 0;
    static void complete(void *owner, void *parameter, IOReturn status, uint32_t bytes) {
        auto *result = static_cast<Result *>(owner);
        assert(parameter == result);
        ++result->calls; result->status = status; result->bytes = bytes;
    }
};

static IOService device, provider;
static const std::vector<uint8_t> enable {0x39, 0x20, 6, 1, 1, 0, 0, 0, 0};

static void idle() {
    assert(pending.empty() && liveContexts == 0 && liveBuffers == 0);
    assert(device.references == 1 && provider.references == 1 && !qcaBusy);
}

static void configure(unsigned sets = 1, bool retry = true, bool noDuplicates = false) {
    idle();
    if (qcaStateLock) delete qcaStateLock;
    qcaStateLock = nullptr;
    bootArguments = {"-qcaadv"};
    if (!retry) bootArguments.push_back("-qcaadvretryoff");
    if (noDuplicates) bootArguments.push_back("-qcanodupfilter");
    KernelPatcher patcher; qcaInit(patcher);
    assert(qcaEnableRetry == retry && qcaNoDuplicateFilter == noDuplicates);
    qcaState = QcaBluetooth::State{};
    qcaOwner = device.identifier;
    ++qcaGeneration; ++qcaAdvertisingEpoch;
    const uint8_t general[] = {5, 0x20, 6, 1, 2, 3, 4, 5, 0xc6};
    QcaBluetooth::submitted(qcaState, general, sizeof(general));
    for (unsigned handle = 0; handle < sets; ++handle) {
        uint8_t parameters[28] = {0x36, 0x20, 25, uint8_t(handle)};
        parameters[13] = 1;
        const auto address = QcaBluetooth::submitted(qcaState, parameters, sizeof(parameters));
        QcaBluetooth::addressSubmitted(qcaState, address);
    }
    submissions.clear();
    rejectOpcode = 0; rejectStatus = kIOReturnError;
    inlineCompletion = false;
    device.inactive = provider.inactive = false;
}

static IOReturn start(const std::vector<uint8_t> &bytes, Result &result) {
    StandardUSB::DeviceRequest request; request.wLength = uint16_t(bytes.size());
    IOUSBHostCompletion completion {&result, Result::complete, &result};
    unsigned length = 999;
    const auto status = qcaRequest(&device, &provider, request, const_cast<uint8_t *>(bytes.data()),
                                   nullptr, length, &completion, 4000);
    assert(length == 999);
    return status;
}

static void completed(const Result &result, IOReturn status = kIOReturnSuccess, uint32_t bytes = 9) {
    assert(result.calls == 1 && result.status == status && result.bytes == bytes);
    idle();
}

int main() {
    mockPatcher.oldHostDeviceRequest = mockUsb;
    configure();
    Result first;
    assert(start(enable, first) == 0 && submissions.back()[0] == 0x35 && first.calls == 0);
    drainOne();
    assert(submissions.back() == enable && first.calls == 0 && qcaState.pendingEnable == 1);
    drainOne(); completed(first);
    assert(qcaState.pendingEnable == 0);
    Result second;
    assert(start(enable, second) == 0 && submissions.back() == enable);
    drainOne(); completed(second);

    for (const auto fault : {kIOReturnError, kIOReturnUnderrun}) {
        configure();
        Result failedExtra;
        assert(start(enable, failedExtra) == 0);
        if (fault == kIOReturnUnderrun) drainOne(0, 5);
        else drainOne(fault, 0);
        assert(submissions.back() == enable);
        drainOne(); completed(failedExtra);
        assert(qcaState.pendingEnable == 1);
        Result retry;
        assert(start(enable, retry) == 0 && submissions.back()[0] == 0x35);
        drainOne(); drainOne(); completed(retry);
        assert(qcaState.pendingEnable == 0);
    }

    configure(); rejectOpcode = 0x2035;
    Result submissionFailure;
    assert(start(enable, submissionFailure) == 0 && submissions.size() == 1 && submissions.back() == enable);
    drainOne(); completed(submissionFailure);
    assert(qcaState.pendingEnable == 1);

    configure(); IOBufferMemoryDescriptor::failAfterAllocations = 1;
    Result allocationFailure;
    assert(start(enable, allocationFailure) == 0 && submissions.size() == 1 && submissions.back() == enable);
    drainOne(); completed(allocationFailure);
    assert(qcaState.pendingEnable == 1);

    configure(); rejectOpcode = 0x2039;
    Result originalRejected;
    assert(start(enable, originalRejected) == 0);
    drainOne(); completed(originalRejected, kIOReturnError, 0);
    assert(qcaState.pendingEnable == 1);

    for (const auto fault : {kIOReturnError, kIOReturnUnderrun}) {
        configure();
        Result failedEnable;
        assert(start(enable, failedEnable) == 0); drainOne();
        if (fault == kIOReturnUnderrun) { drainOne(0, 4); completed(failedEnable, 0, 4); }
        else { drainOne(fault, 0); completed(failedEnable, fault, 0); }
        assert(qcaState.pendingEnable == 1);
    }

    for (const auto fault : {kIOReturnAborted, kIOReturnNotOpen, kIOReturnNoDevice}) {
        configure();
        Result closing;
        assert(start(enable, closing) == 0); drainOne(fault, 0);
        completed(closing, fault, 0);
        assert(submissions.size() == 1 && qcaState.pendingEnable == 1);
        configure(); rejectOpcode = 0x2035; rejectStatus = fault;
        Result rejectedClosing;
        assert(start(enable, rejectedClosing) == fault && rejectedClosing.calls == 0);
        idle();
    }

    for (bool resetFirst : {false, true}) {
        configure();
        Result stale, reset;
        assert(start(enable, stale) == 0);
        assert(start({3, 0x0c, 0}, reset) == 0);
        if (resetFirst) std::swap(pending[0], pending[1]);
        drainOne(); drainOne();
        assert(stale.calls == 1 && stale.status == kIOReturnAborted && stale.bytes == 0);
        assert(reset.calls == 1 && reset.status == 0 && reset.bytes == 3);
        assert(submissions.size() == 2 && !qcaState.pendingEnable);
        idle();
    }

    configure();
    Result rotated, rotation;
    assert(start(enable, rotated) == 0);
    assert(start({5, 0x20, 6, 6, 5, 4, 3, 2, 0xc1}, rotation) == 0);
    drainOne(); drainOne();
    assert(rotated.calls == 1 && rotated.status == kIOReturnAborted);
    assert(rotation.calls == 1 && rotation.bytes == 9 && submissions.size() == 2);
    idle();

    configure();
    Result removed;
    assert(start(enable, removed) == 0);
    provider.inactive = true;
    drainOne(); completed(removed, kIOReturnAborted, 0);
    assert(submissions.size() == 1);

    configure(2);
    const std::vector<uint8_t> multiple {0x39, 0x20, 10, 1, 2, 0, 0, 0, 0, 1, 0, 0, 0};
    Result partial;
    assert(start(multiple, partial) == 0); drainOne(kIOReturnError, 0);
    assert(submissions.back()[0] == 0x35 && submissions.back()[3] == 1);
    drainOne(); assert(submissions.back() == multiple);
    drainOne(); completed(partial, 0, 13);
    assert(qcaState.pendingEnable == 1);

    configure(32);
    std::vector<uint8_t> maximum(257);
    maximum[0] = 0x39; maximum[1] = 0x20; maximum[2] = 254; maximum[3] = 1; maximum[4] = 63;
    for (unsigned index = 0; index < 63; ++index) maximum[5 + index * 4] = uint8_t(index);
    inlineCompletion = true;
    Result allSets;
    assert(start(maximum, allSets) == 0);
    completed(allSets, 0, 257);
    assert(submissions.size() == 33 && submissions.back() == maximum && !qcaState.pendingEnable);

    configure(1, false);
    Result off;
    assert(start(enable, off) == 0 && submissions.back() == enable);
    drainOne(); completed(off);
    assert(qcaState.pendingEnable == 1);

    const std::vector<uint8_t> scan {0x42, 0x20, 6, 1, 1, 1, 0, 2, 0};
    for (bool enabled : {false, true}) {
        configure(1, true, enabled);
        const auto original = scan;
        Result discovery;
        assert(start(scan, discovery) == 0 && scan == original);
        auto expected = scan;
        if (enabled) expected[4] = 0;
        assert(submissions.back() == expected);
        drainOne(); completed(discovery);
        for (const auto &unchanged : {std::vector<uint8_t>{0x0c, 0x20, 2, 1, 1},
                                     std::vector<uint8_t>{0x42, 0x20, 6, 0, 1, 0, 0, 0, 0},
                                     std::vector<uint8_t>{0x16, 0x20, 2, 1, 0}}) {
            Result preserved;
            assert(start(unchanged, preserved) == 0 && submissions.back() == unchanged);
            drainOne(); completed(preserved, 0, uint32_t(unchanged.size()));
        }
    }
    bootArguments.push_back("-qcadupfilteroff");
    delete qcaStateLock;
    KernelPatcher patcher; qcaInit(patcher);
    assert(!qcaNoDuplicateFilter);

    configure(1, true, true);
    StandardUSB::DeviceRequest request; request.wLength = uint16_t(scan.size());
    unsigned length = 999;
    auto original = scan;
    assert(qcaRequest(&device, &provider, request, const_cast<uint8_t *>(scan.data()),
                       nullptr, length, nullptr, 4000) == 0);
    assert(length == scan.size() && scan == original && submissions.back()[4] == 0);
    request.wLength = uint16_t(enable.size()); length = 999;
    assert(qcaRequest(&device, &provider, request, const_cast<uint8_t *>(enable.data()),
                       nullptr, length, nullptr, 4000) == 0);
    assert(length == enable.size() && submissions[submissions.size() - 2][0] == 0x35 &&
           submissions.back() == enable && !qcaState.pendingEnable);
    idle();
    delete qcaStateLock;
    std::puts("PASS: actual advertising hooks; ordering, 32 sets, rollback switches, scan copies, reset/rotation/close, faults and exactly-once completion");
}
