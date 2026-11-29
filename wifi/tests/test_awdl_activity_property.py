#!/usr/bin/env python3
"""W4: the AirDrop activity signal the Wi-Fi driver publishes for the Bluetooth side (QwzAWDLRadio.cpp).

QwzAWDLDataActive is true from the first native AWDL unicast data frame until three seconds without one, and is
written only when it changes; QwzAWDLDataActiveChanged carries the uptime of that change in milliseconds. The pacing
of the radio keeps its own one-second rule.
"""
from pathlib import Path
import re

root = Path(__file__).resolve().parents[1]
src = (root / 'airport/awdlnative/QwzAWDLRadio.cpp').read_text()
assert 'constexpr uint64_t kDataActivePublishHoldUS = 3000000;' in src and 'constexpr uint64_t kDataActiveUS = 1000000;' in src
assert 'awdlNativeDataActivePublished = -1;' in src                                  # nothing published before the radio runs
m = re.search(r'const int dataHeld = self->awdlNativeLastDataUS != 0 && now - self->awdlNativeLastDataUS < kDataActivePublishHoldUS;\s*'
              r'if \(dataHeld != self->awdlNativeDataActivePublished\) \{[^}]*\}', src)
assert m, 'the publication is not tied to a change of the held state'
block = m.group(0)
assert 'self->awdlNativeDataActivePublished = dataHeld;' in block
assert 'self->setProperty("QwzAWDLDataActive", dataHeld != 0);' in block
assert 'self->setProperty("QwzAWDLDataActiveChanged", now / 1000, 64);' in block
assert src.count('"QwzAWDLDataActive"') == 1 and src.count('"QwzAWDLDataActiveChanged"') == 1
# the same clock on every path that stamps data: sent and received
assert len(re.findall(r'awdlNativeLastDataUS = (now|nowUS\(\));', src)) >= 3
# pacing still uses the one-second rule
assert '(dataActive || pending) ? 1 : 20' in src and 'now - self->awdlNativeLastDataUS < kDataActiveUS' in src
print('ok')
