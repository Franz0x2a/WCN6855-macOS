#!/usr/bin/env python3
"""Add Watch/Auto Unlock control logs to the read-only continuity recorder."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location('continuity_recorder', Path(__file__).with_name('record-continuity.py'))
recorder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recorder)
base_predicate = recorder.predicate
base_keep = recorder.keep_control_event

WATCH_MESSAGES = ('AutoUnlock', 'Auto Unlock', 'Apple Watch', 'companion', 'ranging')
WATCH_PROCESSES = ('sharingd', 'bluetoothd', 'rapportd', 'coreauthd', 'authd', 'SecurityAgent', 'loginwindow')
AUTH_PROCESSES = ('coreauthd', 'authd', 'SecurityAgent')


def watch_event(event):
    process = Path(event.get('processImagePath', '')).name
    if process not in WATCH_PROCESSES:
        return False
    if process in AUTH_PROCESSES:
        return True
    message = event.get('eventMessage', '')
    category = event.get('category', '')
    if 'autounlock' in category.lower() or 'sfapprove' in category.lower():
        return True
    if any(part.lower() in message.lower() for part in WATCH_MESSAGES):
        return True
    return process == 'bluetoothd' and category == 'CBStackBLEScanner' and ' AUE ' in message


def predicate():
    processes = ', '.join('"'+process+'"' for process in WATCH_PROCESSES)
    auth = ', '.join('"'+process+'"' for process in AUTH_PROCESSES)
    messages = ' OR '.join('eventMessage CONTAINS[c] "'+message+'"' for message in WATCH_MESSAGES)
    return ('('+base_predicate()+') OR process IN {'+auth+'} OR '
            '(process IN {'+processes+'} AND ('+messages+' OR '
            'category CONTAINS[c] "AutoUnlock" OR category CONTAINS[c] "SFApprove")) OR '
            '(process == "bluetoothd" AND category == "CBStackBLEScanner" AND eventMessage CONTAINS " AUE ")')


def main():
    recorder.predicate = predicate
    recorder.keep_control_event = lambda event: watch_event(event) or base_keep(event)
    recorder.main()


if __name__ == '__main__':
    main()
