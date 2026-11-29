#!/usr/bin/env python3
"""tools/airdrop-repair-test.sh against a simulated radio.

The script decides which repair strength works and what it leaves switched on, so its decisions are tested here with
stand-ins for sysctl, sudo, ioreg, system_profiler and sleep that model the behaviour seen on hardware: a cell
started anew hears, a real scan makes it deaf, and a repair of a given strength either brings it back or does not.
The real script runs unchanged under the system's bash.
"""
from pathlib import Path
import json
import os
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
script = root / 'tools' / 'airdrop-repair-test.sh'

FAKE = r'''#!/usr/bin/env python3
import json, os, sys, time
path = os.environ['FAKE_STATE']
name, args = sys.argv[1], sys.argv[2:]
def load():
    with open(path) as f: return json.load(f)
def save(s):
    with open(path, 'w') as f: json.dump(s, f)
s = load()
cfg = s['cfg']
def hearing(s):
    return s['mon'] == 44 and not s['deaf']
def setting(key, value):
    value = int(value)
    if key == 'mon':
        if value == cfg.get('refuse_start', -1): sys.exit(1)
        s['mon'] = value
        if value: s['deaf'] = False            # a cell started anew hears
    elif key in ('moncoexmode', 'nativescanfix', 'nativescanhold', 'celldata'):
        s[key] = value
    s['writes'].append('%s=%d' % (key, value))
if name == 'sudo':
    if args and args[0] == '-v': sys.exit(0)
    if args and args[0] == '-n': args = args[1:]
    if not args or args[0] == 'true': sys.exit(0)
    name, args = os.path.basename(args[0]), args[1:]
if name == 'sysctl':
    if args and args[0] == '-q': sys.exit(0)
    if args and args[0] == '-n':
        key = args[1].replace('debug.qwz.', '')
        print(s.get(key, 0)); sys.exit(0)
    for a in args:
        if '=' in a:
            k, v = a.split('='); setting(k.replace('debug.qwz.', ''), v)
        else:
            print('%s: %s' % (a, s.get(a.replace('debug.qwz.', ''), 0)))
    save(s); sys.exit(0)
if name == 'sleep':
    n = float(args[0])
    if n >= 50: time.sleep(0.2); sys.exit(0)   # the sudo keep-alive loop: do not spin
    if hearing(s): s['handed'] += int(25 * n)
    if s['transfer']: s['rxbytes'] += int(300000 * n); s['txbytes'] += int(200000 * n)
    save(s); sys.exit(0)
if name == 'system_profiler':
    # macOS scans (unless told not to). A real scan beside the cell makes it deaf; the driver's repair follows.
    s['scans'] += 1
    held = s['nativescanhold'] == 1 and cfg.get('hold_works', True)
    if not cfg.get('no_scan') and not held and s['mon'] == 44:
        s['deaf'] = True
        level = s['nativescanfix']
        if level >= 1:
            s['asked'] += 1
            if level in cfg.get('command_fails', []):
                s['escalated'] += 1; s['run'][4] += 1; s['deaf'] = 4 not in cfg['working']
            else:
                s['run'][level] += 1; s['deaf'] = level not in cfg['working']
    if cfg.get('link_changes_at') == s['scans']: s['width'] = '5GHz, 80MHz'
    save(s)
    print('      Current Network Information:\n        home:\n          PHY Mode: 802.11ax\n          Channel: 44 (%s)\n          Transmit Rate: 2161\n          MCS Index: 10\n      Other Local Wi-Fi Networks:' % s['width'])
    sys.exit(0)
if name == 'ioreg':
    key = args[args.index('-k') + 1]
    if key == 'QwzAWDLRadioBuild':
        print('    | "QwzAWDLRadioBuild" = "%s"' % cfg.get('build', 'w9-20261129'))
    elif key == 'QwzAWDLRadioStats':
        r = s['run']
        print('    | "QwzAWDLRadioStats" = {"cell"=%d,"rxActionHanded"=%d,"scanRepairsAsked"=%d,"scanRepairsRun1"=%d,"scanRepairsRun2"=%d,"scanRepairsRun3"=%d,"scanRepairsRun4"=%d,"scanRepairsEscalated"=%d,"scanRepairLastLevel"=0,"scanRepairLastError"=0,"rxDataBytes"=%d,"txDataAckedBytes"=%d}'
              % (s['mon'], s['handed'], s['asked'], r[1], r[2], r[3], r[4], s['escalated'], s['rxbytes'], s['txbytes']))
    sys.exit(0)
sys.exit(0)
'''


def run(cfg, answers='y\ny\n'):
    with tempfile.TemporaryDirectory(prefix='qwz-repair-script-') as directory:
        d = Path(directory)
        (d / 'bin').mkdir()
        (d / 'fake.py').write_text(FAKE)
        for name in ('sysctl', 'sudo', 'ioreg', 'system_profiler', 'sleep'):
            f = d / 'bin' / name
            f.write_text('#!/bin/sh\nexec /usr/bin/env python3 "%s" %s "$@"\n' % (d / 'fake.py', name))
            f.chmod(0o755)
        (d / 'tool').mkdir()
        (d / 'tool' / 'airdrop-repair-test.sh').write_text(script.read_text())
        state = {'cfg': cfg, 'mon': 149, 'moncoexmode': 0, 'nativescanfix': 0, 'nativescanhold': 0, 'celldata': 0, 'deaf': False,
                 'handed': 1000, 'asked': 0, 'run': [0, 0, 0, 0, 0], 'escalated': 0, 'scans': 0, 'width': '5GHz, 160MHz',
                 'rxbytes': 0, 'txbytes': 0, 'transfer': cfg.get('transfer', True), 'writes': []}
        (d / 'state.json').write_text(json.dumps(state))
        env = dict(os.environ, PATH=str(d / 'bin') + ':/usr/bin:/bin', FAKE_STATE=str(d / 'state.json'))
        r = subprocess.run(['/bin/bash', str(d / 'tool' / 'airdrop-repair-test.sh')], input=answers, capture_output=True, text=True, env=env, timeout=300)
        return r, json.loads((d / 'state.json').read_text())


def final(s):
    return (s['mon'], s['moncoexmode'], s['nativescanfix'], s['nativescanhold'])


ORIGINAL = (149, 0, 0, 0)

# Only the full restart helps: strengths 1 to 3 are each tried on a fresh cell and found deaf, 4 is chosen and kept.
r, s = run({'working': [4]})
assert r.returncode == 0, r.stdout + r.stderr
assert r.stdout.count('goes deaf') == 3 and 'repair 4 (cell restarted): ' in r.stdout and 'keeps hearing' in r.stdout
assert 'Working setting: repair 4 (cell restarted), debug.qwz.nativescanfix=4.' in r.stdout
assert final(s) == (44, 1, 4, 0) and s['scans'] == 5                      # the link check, then one scan per strength
assert 'bash ~/boot-arg.sh add qwzawdlsamechan=1 && bash ~/boot-arg.sh add qwzawdlscanfix=4 && sudo reboot' in r.stdout
assert s['writes'].count('mon=0') == 4 and s['writes'].count('mon=44') == 4   # every strength starts from a cell started anew

# The lightest strength that works is the one chosen, and the stronger ones are not run.
r, s = run({'working': [2, 3, 4]})
assert r.returncode == 0 and 'Working setting: repair 2 (vdev down and up), debug.qwz.nativescanfix=2.' in r.stdout
assert final(s) == (44, 1, 2, 0) and s['run'] == [0, 1, 1, 0, 0] and 'repair 3' not in r.stdout
r, s = run({'working': [1, 2, 3, 4]})
assert final(s) == (44, 1, 1, 0) and s['scans'] == 2

# A strength whose command failed, so that the driver fell back to the restart, is not credited with the restart's success.
r, s = run({'working': [3, 4], 'command_fails': [1]})
assert r.returncode == 0 and 'repair 1 (vdev up again): its command did not go through' in r.stdout
assert 'Working setting: repair 3 (vdev restart), debug.qwz.nativescanfix=3.' in r.stdout and final(s) == (44, 1, 3, 0)

# No repair helps but keeping scans from the firmware does.
r, s = run({'working': []})
assert r.returncode == 0 and r.stdout.count('goes deaf') == 4 and 'Working setting: scans answered from the known-network list, debug.qwz.nativescanhold=1.' in r.stdout
assert final(s) == (44, 1, 0, 1) and 'bash ~/boot-arg.sh add qwzawdlscanhold=1' in r.stdout

# Nothing helps: no transfer is asked for and every setting goes back.
r, s = run({'working': [], 'hold_works': False})
assert r.returncode == 0 and 'None of the repairs kept the AirDrop radio hearing after a scan' in r.stdout
assert 'Send one' not in r.stdout and final(s) == ORIGINAL

# A repair works but a transfer fails: nothing is left switched on, and no boot argument is suggested.
r, s = run({'working': [1, 2, 3, 4]}, answers='y\nn\n')
assert r.returncode == 0 and 'Mac to iPhone: FAILED' in r.stdout and final(s) == ORIGINAL and 'boot-arg.sh' not in r.stdout
r, s = run({'working': [1, 2, 3, 4]}, answers='s\ns\n')
assert final(s) == ORIGINAL

# macOS did not scan when asked: nothing is claimed for any strength.
r, s = run({'working': [1, 2, 3, 4], 'no_scan': True})
assert r.stdout.count('macOS did not scan; not tested.') == 4 and 'Working setting: repair' not in r.stdout
assert 'did not scan when asked' in r.stdout and 'Send one' not in r.stdout and final(s) == ORIGINAL, r.stdout

# The Wi-Fi link changes after a scan (its width here): the test stops there and restores.
r, s = run({'working': [1, 2, 3, 4], 'link_changes_at': 2})
assert r.returncode == 1 and 'Wi-Fi changed' in r.stdout and 'Send one' not in r.stdout and final(s) == ORIGINAL

# Another build, or the probe left on: refused before anything is changed.
r, s = run({'working': [4], 'build': 'w7-20261129'})
assert r.returncode == 1 and 'Install w9 or later and reboot first' in r.stdout and s['writes'] == []
r, s = run({'working': [4], 'build': 'w10-20261129'})
assert r.returncode == 0 and final(s) == (44, 1, 4, 0)   # a later build is accepted
print('ok: the repair test script picks the lightest strength that really works, credits nothing it did not see, and restores what it changed')
