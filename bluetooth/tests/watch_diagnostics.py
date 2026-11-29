#!/usr/bin/env python3
"""Check Watch control-log selection without starting a recorder or authentication."""
import importlib.util
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('watch_recorder', root/'tools/record-watch.py')
watch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watch)


def event(process, category, message):
    return dict(processImagePath='/mock/'+process, category=category, eventMessage=message)


assert watch.watch_event(event('sharingd', 'AutoUnlock', 'Checking enable state'))
assert watch.watch_event(event('coreauthd', 'SFApproveDiscovery', 'Device changed'))
assert watch.watch_event(event('coreauthd', 'evaluation', 'Policy 3 returned error -11'))
assert watch.watch_event(event('bluetoothd', 'CBStackBLEScanner', 'nbIF < Ranging AUE AT >'))
assert watch.watch_event(event('rapportd', 'control', 'AutoUnlockEnabled'))
assert watch.watch_event(event('loginwindow', 'authentication', 'Apple Watch unavailable'))
assert not watch.watch_event(event('unrelated', 'AutoUnlock', 'Apple Watch'))
assert not watch.watch_event(event('bluetoothd', 'HID', 'Ordinary keyboard report'))
assert not watch.watch_event(event('sharingd', 'AirDropNW', 'Streamed bytes'))
assert watch.base_keep(event('sharingd', 'AirDropNW', 'Streamed bytes') | dict(subsystem='com.apple.sharing'))
assert 'process IN {' in watch.predicate()
assert watch.recorder.predicate is watch.base_predicate
assert watch.recorder.keep_control_event is watch.base_keep


def installed():
    assert watch.recorder.predicate is watch.predicate
    keep = watch.recorder.keep_control_event
    assert keep(event('coreauthd', 'evaluation', 'Policy returned error'))
    assert keep(event('bluetoothd', 'control', 'Connection Complete'))
    assert not keep(event('unrelated', 'AutoUnlock', 'Watch'))


with patch.object(watch.recorder, 'main', installed):
    watch.main()
print('PASS: Watch/approval log selection and unchanged base recorder before explicit run')
