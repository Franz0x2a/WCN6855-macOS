#!/usr/bin/env python3
"""Record Bluetooth, power and sharing diagnostics without changing power or radio settings."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import plistlib
import re
import signal
import subprocess
import threading
import time

BLUETOOTH_MESSAGES = ('sleep', 'wake', 'ScanParams: numScanAgents', 'Returning scan parameters:',
                      'Starting Connectable', 'Starting Non Connectable',
                      'Advertising state change:', 'Started advertising successfully',
                      'Stopped advertising', 'Failed to', 'HID activity',
                      'LEConnectionManager.DisconnectionTimer', 'Connection Complete',
                      'Connection Update Complete', 'Encryption Change',
                      'connection state change', 'disconnection', 'power assertion',
                      'BTStack', 'MFGR packet',
                      'Bluetooth state changed', 'PoweredOff', 'PoweredOn',
                      'transport', 'firmware', 'coexistence', 'coex config')


def predicate():
    def contains(messages):
        return ' OR '.join('eventMessage CONTAINS[c] "'+message+'"' for message in messages)
    return ('(process == "bluetoothd" AND ('+contains(BLUETOOTH_MESSAGES)+')) OR '
            '(process == "sharingd" AND subsystem == "com.apple.sharing" AND '
            '(category CONTAINS[c] "AirDrop" OR category CONTAINS[c] "Handoff" OR '
            'category CONTAINS[c] "AWDL" OR category == "SFBLEScanner")) OR '
            '(process == "bluetoothd" AND category == "CBStackBLEScanner" AND '
            '(eventMessage CONTAINS "DsTy <AirDrop>" OR eventMessage CONTAINS "NeedsCLink")) OR '
            'process == "BlueTool" OR process == "powerd" OR '
            '(process == "kernel" AND (eventMessage CONTAINS[c] "wake" OR '
            'eventMessage CONTAINS[c] "sleep" OR eventMessage CONTAINS[c] "Bluetooth" OR '
            'eventMessage CONTAINS[c] "XH00" OR eventMessage CONTAINS[c] "PME"))')


def walltime():
    return datetime.now().astimezone().isoformat(timespec='milliseconds')


def keep_control_event(event):
    """Filter locally too: log stream can include related, nonmatching activity."""
    process = Path(event.get('processImagePath', '')).name
    category = event.get('category', '')
    message = event.get('eventMessage', '')
    lower = message.lower()
    if process == 'bluetoothd':
        return (any(part.lower() in lower for part in BLUETOOTH_MESSAGES) or
                (category == 'CBStackBLEScanner' and
                 ('DsTy <AirDrop>' in message or 'NeedsCLink' in message)))
    if process == 'sharingd':
        return (event.get('subsystem') == 'com.apple.sharing' and
                (any(part.lower() in category.lower() for part in ('AirDrop', 'Handoff', 'AWDL')) or
                 category == 'SFBLEScanner'))
    if process == 'powerd':
        return (any(part in lower for part in ('sleep', 'wake', 'hibernate')) or
                (category == 'assertions' and 'evaluateclamshell' not in lower))
    if process == 'kernel':
        return any(part in lower for part in ('wake', 'sleep', 'bluetooth', 'xh00', 'pme'))
    return process == 'BlueTool'


def collect_control_events(source, destination, limit_reached, limit=512 * 1024 * 1024, stats=None):
    written = 0
    progress = {}
    if stats is None:
        stats = {}
    stats['coalescedProgressEvents'] = 0
    for line in source:
        try:
            event = json.loads(line)
        except (ValueError, UnicodeDecodeError):
            continue
        if not isinstance(event, dict) or not keep_control_event(event):
            continue
        if (Path(event.get('processImagePath', '')).name == 'sharingd' and
                'airdrop' in event.get('category', '').lower() and
                event.get('eventMessage', '').startswith(('Wrote ', 'Streamed '))):
            key = (event.get('category'), event['eventMessage'])
            now = time.monotonic()
            if key in progress and now - progress[key] < 5:
                stats['coalescedProgressEvents'] += 1
                continue
            if len(progress) >= 4096:
                progress.clear()
            progress[key] = now
        if written + len(line) > limit:
            limit_reached.set()
            continue
        destination.write(line)
        written += len(line)


def append(directory, name, value):
    with (directory/name).open('a') as destination:
        destination.write(json.dumps(value, sort_keys=True)+'\n')


def command(arguments, timeout=15):
    started = walltime()
    try:
        result = subprocess.run(arguments, capture_output=True, timeout=timeout, check=False)
        return dict(start=started, end=walltime(), status=result.returncode,
                    stdout=result.stdout.decode(errors='replace'), stderr=result.stderr.decode(errors='replace'))
    except subprocess.TimeoutExpired:
        return dict(start=started, end=walltime(), status='timeout', stdout='', stderr='')


def awdl_activity():
    """Observe the Wi-Fi activity signal; missing telemetry is never idle."""
    observed = command(['/usr/sbin/ioreg', '-a', '-l', '-r', '-k', 'QwzAWDLDataActive', '-d', '1'])
    result = {key: observed[key] for key in ('start', 'end', 'status')}
    result['available'] = False
    if observed['status'] != 0:
        result['reason'] = 'command-failed'
        return result
    if not observed['stdout'].strip():
        result['reason'] = 'property-absent'
        return result
    try:
        entries = plistlib.loads(observed['stdout'].encode())
        if not isinstance(entries, list) or any(not isinstance(entry, dict) for entry in entries):
            raise ValueError('Unexpected registry structure')
    except (ValueError, plistlib.InvalidFileException):
        result['reason'] = 'parse-error'
        return result
    if not entries:
        result['reason'] = 'property-absent'
        return result
    if len(entries) != 1:
        result['reason'] = 'multiple-providers'
        return result
    entry = entries[0]
    active = entry.get('QwzAWDLDataActive')
    changed = entry.get('QwzAWDLDataActiveChanged')
    if type(active) is not bool or type(changed) is not int or changed < 0:
        result['reason'] = 'invalid-or-incomplete-properties'
        return result
    result.update(available=True, active=active, changedUptimeMs=changed)
    result['provider'] = {key: entry[key] for key in
                          ('IORegistryEntryID', 'IORegistryEntryName', 'QwzAWDLRadioBuild')
                          if key in entry}
    return result


def sample(directory):
    result = dict(time=walltime())
    result['assertions'] = command(['/usr/bin/pmset', '-g', 'assertions'])
    root = command(['/usr/sbin/ioreg', '-l', '-w0', '-d', '1'])
    result['qca'] = dict(start=root['start'], end=root['end'], status=root['status'],
                         lines=[line.strip() for line in root['stdout'].splitlines()
                                if re.match(r'\s*"Qca(?:Sleep|Continuity)', line)])
    loader = command(['/usr/sbin/ioreg', '-a', '-l', '-r', '-c', 'BluetoothWCN7850'])
    try:
        objects = plistlib.loads(loader['stdout'].encode()) if loader['status'] == 0 else []
        keep = ('IORegistryEntryID', 'IORegistryEntryName', 'VersionInfo', 'LastAttempt',
                'LastResult', 'Stage', 'PatchVersion', 'Status', 'IOPowerManagement', 'Log')
        result['loader'] = dict(start=loader['start'], end=loader['end'], status=loader['status'],
                                objects=[{key: entry[key] for key in keep if key in entry} for entry in objects])
    except (ValueError, plistlib.InvalidFileException):
        result['loader'] = dict(status='parse-error', time=walltime())
    result['bluetoothd'] = command(['/usr/bin/pgrep', '-x', 'bluetoothd'])
    result['awdlActivity'] = awdl_activity()
    append(directory, 'samples.ndjson', result)


def snapshot(directory, label):
    stamp = datetime.now().astimezone().strftime('%Y%m%dT%H%M%S%z')
    commands = {
        'power-settings': ['/usr/bin/pmset', '-g'],
        'power-history': ['/usr/bin/pmset', '-g', 'log'],
        'usb-tree': ['/usr/sbin/ioreg', '-p', 'IOUSB', '-l', '-w0'],
        'bluetooth-registry': ['/usr/sbin/ioreg', '-r', '-c', 'BluetoothWCN7850', '-l', '-w0'],
        'boot-args': ['/usr/sbin/sysctl', '-n', 'kern.bootargs'],
        'boot-session': ['/usr/sbin/sysctl', 'kern.boottime', 'kern.bootsessionuuid'],
    }
    for name, arguments in commands.items():
        append(directory, label+'-'+stamp+'.ndjson', dict(kind=name, **command(arguments, timeout=30)))


def run(directory, duration, interval):
    if (directory/'running').exists():
        raise SystemExit('Recorder output already has a running marker; use a fresh directory')
    stop = directory/'stop.request'
    if stop.exists():
        raise SystemExit('Recorder directory contains a stop request; use a fresh directory')
    (directory/'running').write_text(str(os.getpid())+'\n')
    halted = False

    def stopping(signum, frame):
        nonlocal halted
        halted = True

    signal.signal(signal.SIGTERM, stopping)
    signal.signal(signal.SIGINT, stopping)
    began = time.time()
    append(directory, 'events.ndjson', dict(time=walltime(), event='recorder-start',
                                          duration=duration, interval=interval, pid=os.getpid()))
    stream_file = (directory/'control-events.ndjson').open('ab', buffering=0)
    stream_errors = (directory/'log-stream-errors.txt').open('ab', buffering=0)
    stream = subprocess.Popen(['/usr/bin/log', 'stream', '--style', 'ndjson', '--level', 'debug',
                               '--predicate', predicate()], stdout=subprocess.PIPE, stderr=stream_errors)
    limit_reached = threading.Event()
    stream_stats = {}
    reader = threading.Thread(target=collect_control_events,
                              args=(stream.stdout, stream_file, limit_reached),
                              kwargs=dict(stats=stream_stats), daemon=True)
    reader.start()
    try:
        snapshot(directory, 'baseline')
        previous = time.time()
        while not halted and not stop.exists() and time.time() - began < duration:
            current = time.time()
            if current - previous > max(20, interval * 3):
                append(directory, 'events.ndjson', dict(time=walltime(), event='sampling-gap',
                                                       seconds=current-previous))
                snapshot(directory, 'after-gap')
            previous = current
            sample(directory)
            if stream is not None and stream.poll() is not None:
                append(directory, 'events.ndjson', dict(time=walltime(), event='log-stream-ended',
                                                       status=stream.returncode))
                stream = None
            if stream is not None and limit_reached.is_set():
                stream.terminate()
                stream.wait(timeout=10)
                stream = None
                append(directory, 'events.ndjson', dict(time=walltime(), event='log-limit-reached'))
            time.sleep(interval)
    finally:
        if stream is not None and stream.poll() is None:
            stream.terminate()
            try:
                stream.wait(timeout=10)
            except subprocess.TimeoutExpired:
                stream.kill()
                stream.wait()
        reader.join(timeout=10)
        stream_file.close()
        stream_errors.close()
        append(directory, 'events.ndjson', dict(time=walltime(), event='recorder-stop', **stream_stats))
        (directory/'running').unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('run', 'mark', 'snapshot', 'stop'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--duration', type=float, default=43200)
    parser.add_argument('--interval', type=float, default=5)
    parser.add_argument('--label', default='manual')
    args = parser.parse_args()
    directory = args.output.expanduser().resolve()
    if any((parent/'.git').exists() for parent in (directory, *directory.parents)):
        raise SystemExit('Private recordings must be outside a Git working tree')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', args.label):
        raise SystemExit('Use a short label without device names or identifiers')
    if args.interval < 2 or args.duration <= 0 or args.duration > 86400:
        raise SystemExit('Interval must be at least two seconds; duration must be within one day')
    os.umask(0o077)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    if args.action == 'run':
        run(directory, args.duration, args.interval)
    elif args.action == 'mark':
        append(directory, 'events.ndjson', dict(time=walltime(), event='user-marker', label=args.label))
    elif args.action == 'snapshot':
        snapshot(directory, args.label)
    else:
        (directory/'stop.request').touch()
    print(args.action+' recorded at '+walltime())


if __name__ == '__main__':
    main()
