#!/bin/bash
# Bounded comparison of the existing management-path in-flight limit.
# This changes only debug.qwz.monqmax, then restores its exact original value.
# No channel, rate, Bluetooth, power, boot argument or persistent setting changes.
set -euo pipefail

WINDOW_DIR="$(cd "$(dirname "$0")" && pwd)"
WINDOW_LOG="$WINDOW_DIR/window-test-$(date +%Y%m%dT%H%M%S).txt"
WINDOW_ORIGINAL="$(sysctl -n debug.qwz.monqmax)"
case "$WINDOW_ORIGINAL" in
    ''|*[!0-9]*) echo "Cannot read the original transmit limit."; exit 1 ;;
esac
WINDOW_BUILD="$(ioreg -l -w0 -r -k QwzAWDLRadioBuild | sed -n 's/.*"QwzAWDLRadioBuild" = "\([^"]*\)"/\1/p')"
case "$WINDOW_BUILD" in
    w6-*|w7-*) ;;
    *) echo "This comparison is for w6/w7; found: $WINDOW_BUILD"; exit 1 ;;
esac
if [ "$(sysctl -n debug.qwz.celldata)" != 0 ]; then
    echo "The experimental data path is on. Leave its settings intact; this comparison needs it off."
    exit 1
fi

umask 077
WINDOW_CHANGED=0
window_snapshot() {
    {
        printf '\n== %s %s\n' "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$1"
        sysctl debug.qwz.monqmax debug.qwz.mon debug.qwz.celldata debug.qwz.he160
        ioreg -l -w0 -r -k QwzAWDLRadioStats | sed -n '/"QwzAWDLRadioStats" = /p'
        # The exact narrow publish command is permitted without a password on
        # the test machine. With a normal sudo timestamp it works elsewhere too.
        sudo -n /usr/sbin/sysctl -q debug.qwz.publish=1
        ioreg -l -w0 -r -k QwzMacLog |
            grep -E 'qwz: mon: (utx:|lat:|resend:)' | tail -3 || true
    } >> "$WINDOW_LOG" 2>&1
}
window_restore() {
    local result=$?
    trap - EXIT INT TERM
    if [ "$WINDOW_CHANGED" = 1 ]; then
        if sudo -n /usr/sbin/sysctl "debug.qwz.monqmax=$WINDOW_ORIGINAL" >> "$WINDOW_LOG" 2>&1; then
            WINDOW_CHANGED=0
            echo "Restored debug.qwz.monqmax=$WINDOW_ORIGINAL."
        else
            echo "Restoration needs your password. Run: sudo sysctl debug.qwz.monqmax=$WINDOW_ORIGINAL"
            result=1
        fi
    fi
    echo "Saved: $WINDOW_LOG"
    exit "$result"
}
trap window_restore EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "Use one Mac-to-iPhone AirDrop transfer only; leave other transfers idle."
echo "Choose a file large enough to keep sending for a minute."
echo "The comparison records 15 seconds at your current limit ($WINDOW_ORIGINAL),"
echo "30 seconds with at most four data frames in flight, then 15 seconds restored."
echo "Control-C restores the original limit. Nothing persists across a reboot."
read -r -p "Start the transfer, then press Enter here when its progress is moving: "
sudo -v
window_snapshot baseline-start
for WINDOW_STEP in 1 2 3; do sleep 5; window_snapshot baseline; done

echo "Testing a limit of four for 30 seconds. Watch the transferred byte count."
# Set this first so even interruption during the privileged write restores it.
WINDOW_CHANGED=1
sudo -n /usr/sbin/sysctl debug.qwz.monqmax=4 >> "$WINDOW_LOG" 2>&1
window_snapshot limit-four-start
for WINDOW_STEP in 1 2 3 4 5 6; do sleep 5; window_snapshot limit-four; done

sudo -n /usr/sbin/sysctl "debug.qwz.monqmax=$WINDOW_ORIGINAL" >> "$WINDOW_LOG" 2>&1
WINDOW_CHANGED=0
echo "Original limit restored; recording another 15 seconds."
window_snapshot restored-start
for WINDOW_STEP in 1 2 3; do sleep 5; window_snapshot restored; done
echo "Comparison finished. Report whether progress improved during the middle phase."
