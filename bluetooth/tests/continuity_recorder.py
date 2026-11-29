#!/usr/bin/env python3
"""Exercise the recorder with read-only command fixtures and a stopped log process."""
import importlib.util
import io
import json
import os
from pathlib import Path
import plistlib
import subprocess
import tempfile
import threading
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('recorder', ROOT/'tools/record-continuity.py')
recorder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recorder)
calls = []


def readonly(arguments, **options):
    calls.append(arguments)
    allowed = {
        ('/usr/bin/pmset', '-g', 'assertions'),
        ('/usr/bin/pmset', '-g'),
        ('/usr/bin/pmset', '-g', 'log'),
        ('/usr/sbin/ioreg', '-l', '-w0', '-d', '1'),
        ('/usr/sbin/ioreg', '-a', '-l', '-r', '-c', 'BluetoothWCN7850'),
        ('/usr/sbin/ioreg', '-p', 'IOUSB', '-l', '-w0'),
        ('/usr/sbin/ioreg', '-r', '-c', 'BluetoothWCN7850', '-l', '-w0'),
        ('/usr/sbin/sysctl', '-n', 'kern.bootargs'),
        ('/usr/bin/pgrep', '-x', 'bluetoothd'),
        ('/usr/sbin/ioreg', '-a', '-l', '-r', '-k', 'QwzAWDLDataActive', '-d', '1'),
        ('/usr/sbin/sysctl', 'kern.boottime', 'kern.bootsessionuuid'),
    }
    assert tuple(arguments) in allowed, arguments
    output = b''
    if arguments == ['/usr/sbin/ioreg', '-l', '-w0', '-d', '1']:
        output = b'"Unrelated" = 99\n  "QcaSleepPatchMask" = 7\n'
    if arguments == ['/usr/sbin/ioreg', '-a', '-l', '-r', '-c', 'BluetoothWCN7850']:
        output = plistlib.dumps([{'Stage': 100, 'LastResult': 0, 'PatchVersion': 34151,
                                 'LastAttempt': 'match', 'Excluded': b'not-recorded'}])
    if arguments == ['/usr/sbin/ioreg', '-a', '-l', '-r', '-k', 'QwzAWDLDataActive', '-d', '1']:
        output = plistlib.dumps([])
    return subprocess.CompletedProcess(arguments, 0, output, b'')


class EndedStream:
    returncode = 0

    def __init__(self, arguments, **options):
        assert arguments[:3] == ['/usr/bin/log', 'stream', '--style']
        assert arguments[-2:] == ['--predicate', recorder.predicate()]
        self.stdout = io.BytesIO()

    def poll(self):
        return 0


def event(process, message, category='', subsystem=''):
    return dict(processImagePath='/mock/'+process, eventMessage=message,
                category=category, subsystem=subsystem)


assert recorder.keep_control_event(event('bluetoothd', 'Returning scan parameters: Main:30.00ms/300.00ms'))
assert recorder.keep_control_event(event('bluetoothd', 'Stack.LE found MFGR packet 21, holding power assertion'))
assert not recorder.keep_control_event(event('bluetoothd', 'Found device with data IsCoexDenied0'))
assert not recorder.keep_control_event(event('bluetoothd', 'Unrelated ENAssertion:N'))
assert recorder.keep_control_event(event('powerd', 'Created BTStack', 'assertions'))
assert not recorder.keep_control_event(event('powerd', 'Global levels set to 0x1', 'systemLoad'))
assert recorder.keep_control_event(event('sharingd', 'Transfer started', 'AirDrop', 'com.apple.sharing'))
assert not recorder.keep_control_event(event('sharingd', 'activating connection', 'connection', 'com.apple.xpc'))
assert recorder.keep_control_event(event('kernel', 'Wake from Normal Sleep'))
assert not recorder.keep_control_event(event('unrelated', 'sleep'))
accepted = (json.dumps(event('bluetoothd', 'Connection Complete'))+'\n').encode()
rejected = (json.dumps(event('unrelated', 'sleep'))+'\n').encode()
destination = io.BytesIO()
limit = threading.Event()
recorder.collect_control_events(io.BytesIO(b'filter preamble\n'+rejected+accepted+accepted),
                                destination, limit, len(accepted))
assert destination.getvalue() == accepted and limit.is_set()
progress = (json.dumps(event('sharingd', 'Streamed <private> bytes', 'AirDropNW', 'com.apple.sharing'))+'\n').encode()
destination = io.BytesIO()
stats = {}
with patch.object(recorder.time, 'monotonic', side_effect=[0, 1, 6]):
    recorder.collect_control_events(io.BytesIO(progress * 3), destination, threading.Event(), stats=stats)
assert destination.getvalue() == progress * 2 and stats['coalescedProgressEvents'] == 1


def activity_fixture(entries, status=0, raw=None):
    observed = dict(start='before', end='after', status=status,
                    stdout=plistlib.dumps(entries).decode() if raw is None else raw)
    with patch.object(recorder, 'command', return_value=observed):
        return recorder.awdl_activity()


missing = activity_fixture([])
assert missing['available'] is False and missing['reason'] == 'property-absent'
assert 'active' not in missing and 'changedUptimeMs' not in missing
assert activity_fixture([], raw='')['reason'] == 'property-absent'
for active in (False, True):
    value = activity_fixture([dict(QwzAWDLDataActive=active, QwzAWDLDataActiveChanged=0,
                                   IORegistryEntryName='AirportWCN7850', Unrelated='excluded')])
    assert value['available'] is True and value['active'] is active and value['changedUptimeMs'] == 0
    assert value['provider'] == dict(IORegistryEntryName='AirportWCN7850')
for entry in ({}, dict(QwzAWDLDataActive=True),
              dict(QwzAWDLDataActive=1, QwzAWDLDataActiveChanged=123),
              dict(QwzAWDLDataActive=True, QwzAWDLDataActiveChanged=True),
              dict(QwzAWDLDataActive=False, QwzAWDLDataActiveChanged=-1)):
    value = activity_fixture([entry])
    assert value['available'] is False and 'active' not in value
assert activity_fixture([{}, {}])['reason'] == 'multiple-providers'
assert activity_fixture({}, raw='invalid plist')['reason'] == 'parse-error'
assert activity_fixture({})['reason'] == 'parse-error'
assert activity_fixture([], status='timeout')['reason'] == 'command-failed'


with tempfile.TemporaryDirectory(prefix='qca-recorder-test-') as temporary:
    directory = Path(temporary)
    mask = os.umask(0o077)
    try:
        with patch.object(recorder.subprocess, 'run', readonly):
            recorder.sample(directory)
            sample = json.loads((directory/'samples.ndjson').read_text())
            assert sample['qca']['lines'] == ['"QcaSleepPatchMask" = 7']
            assert sample['loader']['objects'] == [dict(Stage=100, LastResult=0, PatchVersion=34151, LastAttempt='match')]
            assert sample['awdlActivity']['available'] is False and 'active' not in sample['awdlActivity']
            assert (directory/'samples.ndjson').stat().st_mode & 0o077 == 0
            recorder.snapshot(directory, 'test')
            with patch.object(recorder.subprocess, 'Popen', EndedStream), \
                    patch.object(recorder.time, 'sleep', lambda seconds: (directory/'stop.request').touch()):
                recorder.run(directory, 60, 5)
            events = [json.loads(line) for line in (directory/'events.ndjson').read_text().splitlines()]
            assert events[0]['event'] == 'recorder-start' and events[-1]['event'] == 'recorder-stop'
            assert not (directory/'running').exists()
            try:
                recorder.run(directory, 60, 5)
            except SystemExit:
                pass
            else:
                raise AssertionError('Stopped output directory must not restart silently')
            assert not (directory/'running').exists()
    finally:
        os.umask(mask)

print('PASS: read-only recorder, private bounded logs, clean stop and AWDL signal validation/absence handling')
