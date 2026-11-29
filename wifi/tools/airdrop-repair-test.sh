#!/bin/bash
# w9 hardware test: does the AirDrop cell on the Wi-Fi channel keep hearing after a Wi-Fi scan, once it is repaired?
#
# Unattended part (about one to three minutes): for each repair strength 1, 2, 3, 4 in turn it starts a fresh cell on
# the Wi-Fi channel, counts the AirDrop sync frames heard in 10 seconds, makes macOS scan on purpose, lets the driver
# repair the cell, and counts again. It stops at the first strength that keeps the frames coming. If none does, it
# tries keeping scans away from the firmware instead. Then it asks for one transfer in each direction.
#
# `system_profiler SPAirPortDataType` makes macOS scan. It is used here only where a scan is wanted, never as a
# status poll. Control-C restores the original settings. Nothing set here survives a reboot.
#
# airdrop-repair-test.sh --dry   walk through without sudo, scans, waits or changes (a self-check)
set -uo pipefail
umask 077
DRY=0; [ "${1:-}" = "--dry" ] && DRY=1
DIR="$(cd "$(dirname "$0")" && pwd)/repair-test-$(date +%Y%m%dT%H%M%S)"
mkdir "$DIR"
LOG="$DIR/result.txt"
say() { printf '%s\n' "$*"; }
note() { printf '== %s %s\n' "$(date '+%H:%M:%S')" "$*" >> "$LOG"; }
stats() { ioreg -l -w0 -r -k QwzAWDLRadioStats 2>/dev/null | grep -m1 '"QwzAWDLRadioStats" = ' | sed -E 's/^.*"QwzAWDLRadioStats" = //'; }
stat() { local v; v=$(stats | sed -n -E "s/.*\"$1\"=([0-9]+).*/\1/p"); echo "${v:-0}"; }
get() { sysctl -n "debug.qwz.$1" 2>/dev/null || echo 0; }
root() {
    if [ "$DRY" = 1 ]; then note "dry run, not done: sudo $*"; return 0; fi
    sudo -n "$@" >> "$LOG" 2>&1
}
pause() { [ "$DRY" = 1 ] || sleep "$1"; }
snapshot() {
    {
        printf '\n== %s snapshot: %s\n' "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$1"
        sysctl debug.qwz.mon debug.qwz.moncoexmode debug.qwz.nativescanfix debug.qwz.nativescanhold debug.qwz.celldata debug.qwz.nativescanpromisc 2>&1
        [ "$DRY" = 1 ] || sudo -n /usr/sbin/sysctl -q debug.qwz.publish=1
        stats
        ioreg -l -w0 -r -k QwzMacLog 2>/dev/null
    } >> "$LOG" 2>&1
}
# The deliberate scan. Its output also says which channel and width Wi-Fi is on.
scan_link() {
    [ "$DRY" = 1 ] && { echo " Channel: ${HOME_CH:-44} (5GHz, 160MHz)"; return 0; }
    system_profiler SPAirPortDataType 2>/dev/null | sed -n '/Current Network Information/,/Other Local/p' |
        grep -E 'PHY Mode|Channel:|Transmit Rate|MCS Index' | sed 's/^ */ /'
}
channel_of() { printf '%s\n' "$1" | sed -n -E 's/.*Channel: ([0-9]+).*/\1/p' | head -1; }
width_of() { printf '%s\n' "$1" | sed -n -E 's/.*Channel: [0-9]+ \((.*)\).*/\1/p' | head -1; }
# A cell started anew on the Wi-Fi channel, as its own 20 MHz channel (the form that ran on 2026-11-29).
fresh_cell() {
    local try
    root sysctl debug.qwz.moncoexmode=1
    root sysctl debug.qwz.mon=0
    for try in 1 2 3 4; do
        root sysctl "debug.qwz.mon=$HOME_CH"
        { [ "$DRY" = 1 ] || [ "$(get mon)" = "$HOME_CH" ]; } && return 0
        pause 3
    done
    return 1
}
# AirDrop sync frames the peer manager accepted in $1 seconds (broadcast PSF/MIF; the count that froze when the cell was deaf).
heard() {
    local a b
    a=$(stat rxActionHanded); pause "$1"; b=$(stat rxActionHanded)
    echo $(( b - a ))
}

ORIG_CELL=$(get mon); ORIG_MODE=$(get moncoexmode); ORIG_FIX=$(get nativescanfix); ORIG_HOLD=$(get nativescanhold)
CHANGED=0; KEEP=0; CHOSEN=""; SUMMARY=""; FINISHED=0; NOSCAN=0
restore() {
    local result=$? try
    [ "$FINISHED" = 1 ] && return
    FINISHED=1
    trap - EXIT INT TERM
    [ -n "${KEEPALIVE:-}" ] && kill "$KEEPALIVE" 2>/dev/null
    snapshot end
    if [ "$CHANGED" = 1 ] && [ "$KEEP" != 1 ]; then
        say ""; say "Putting the original settings back..."
        root sysctl "debug.qwz.nativescanfix=$ORIG_FIX"
        root sysctl "debug.qwz.nativescanhold=$ORIG_HOLD"
        root sysctl "debug.qwz.moncoexmode=$ORIG_MODE"
        root sysctl debug.qwz.mon=0
        if [ "$ORIG_CELL" != 0 ]; then
            for try in 1 2 3 4 5 6; do
                root sysctl "debug.qwz.mon=$ORIG_CELL"
                { [ "$DRY" = 1 ] || [ "$(get mon)" = "$ORIG_CELL" ]; } && break
                sleep 5
            done
            [ "$DRY" = 1 ] || [ "$(get mon)" = "$ORIG_CELL" ] || say "The AirDrop radio did not restart on channel $ORIG_CELL: sudo sysctl debug.qwz.mon=$ORIG_CELL (or reboot)."
        fi
    fi
    say ""; say "Results:"; printf '%b' "$SUMMARY"
    if [ "$KEEP" = 1 ]; then
        say ""
        say "Left on until the next reboot: AirDrop radio on channel $HOME_CH with $CHOSEN."
        say "To go back now: sudo sysctl debug.qwz.nativescanfix=$ORIG_FIX debug.qwz.nativescanhold=$ORIG_HOLD debug.qwz.moncoexmode=$ORIG_MODE debug.qwz.mon=$ORIG_CELL"
    fi
    say "Saved (private, do not publish): $DIR"
    exit "$result"
}
trap restore EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

BUILD="$(ioreg -l -w0 -r -k QwzAWDLRadioBuild 2>/dev/null | sed -n 's/.*"QwzAWDLRadioBuild" = "\([^"]*\)"/\1/p')"
note "repair test started, build '$BUILD', dry $DRY; original cell $ORIG_CELL form $ORIG_MODE scanfix $ORIG_FIX scanhold $ORIG_HOLD"
if [ "$DRY" != 1 ]; then
    case "$BUILD" in w9-*|w1[0-9]-*) ;; *) say "This Mac runs the Wi-Fi build '$BUILD'. Install w9 or later and reboot first."; exit 1;; esac
    [ "$(get celldata)" = 0 ] || { say "The data-path probe must be off: sudo sysctl debug.qwz.celldata=0"; exit 1; }
    case "$ORIG_CELL" in 44|149) ;; *) say "The AirDrop radio is not running yet (it starts a little after Wi-Fi joins). Try again in a minute."; exit 1;; esac
    say "This test moves the AirDrop radio onto the Wi-Fi channel and makes macOS scan a few times."
    say "Keep the iPhone unlocked next to the Mac. sudo asks for your password once."
    sudo -v || exit 1
    ( while kill -0 $$ 2>/dev/null; do sudo -n true 2>/dev/null; sleep 50; done ) &
    KEEPALIVE=$!
fi

L0="$(scan_link)"; printf '%s\n' "$L0" >> "$LOG"
HOME_CH=$(channel_of "$L0"); WIDTH0=$(width_of "$L0")
[ "$DRY" = 1 ] && { HOME_CH=${HOME_CH:-44}; WIDTH0=${WIDTH0:-5GHz, 160MHz}; }
case "$HOME_CH" in 44|149) ;; *) say "Wi-Fi is on channel '$HOME_CH'; this test needs it on 44 or 149."; exit 1;; esac
[ -n "$WIDTH0" ] || { say "Could not read the Wi-Fi channel width."; exit 1; }
say "Wi-Fi is on channel $HOME_CH ($WIDTH0)."
snapshot before
CHANGED=1

# One attempt: $1 = label, $2 = scanfix level, $3 = scanhold. Sets WORKS.
attempt() {
    local label=$1 level=$2 hold=$3 before after asked0 asked1 link w run0 run1 esc0 esc1 try
    WORKS=0
    note "attempt '$label': scanfix $level scanhold $hold"
    root sysctl "debug.qwz.nativescanfix=$level"
    root sysctl "debug.qwz.nativescanhold=$hold"
    if ! fresh_cell; then
        note "attempt '$label': the cell did not start on channel $HOME_CH"
        SUMMARY="$SUMMARY   $label: the AirDrop radio did not start on channel $HOME_CH\n"
        return 0
    fi
    pause 4
    before=$(heard 10)
    if [ "$before" -lt 20 ] && [ "$DRY" != 1 ]; then
        say "   Only $before AirDrop frames heard in 10 seconds. Unlock the iPhone and open its AirDrop share sheet,"
        read -r -p "   then press Enter to count again: " _ || true
        before=$(heard 10)
    fi
    asked0=$(stat scanRepairsAsked); run0=$(stat "scanRepairsRun$level"); esc0=$(stat scanRepairsEscalated)
    snapshot "$label before the scan (heard $before in 10 s)"
    # The scan must really have run beside the cell: the driver counts each one that asks for a repair. Twice at most.
    for try in 1 2; do
        link="$(scan_link)"; printf '%s\n' "$link" >> "$LOG"
        w=$(width_of "$link")
        if [ "$(channel_of "$link")" != "$HOME_CH" ] || [ "$w" != "$WIDTH0" ]; then
            say "Wi-Fi changed (was channel $HOME_CH, $WIDTH0; now '$(channel_of "$link")', '$w'). Stopping."
            note "attempt '$label': the link changed: stopping"
            SUMMARY="$SUMMARY   $label: stopped, the Wi-Fi link changed during the test\n"
            exit 1
        fi
        pause 2
        asked1=$(stat scanRepairsAsked)
        { [ "$level" = 0 ] || [ "$DRY" = 1 ] || [ "$asked1" -gt "$asked0" ]; } && break
        note "attempt '$label': no scan reached the firmware (try $try)"
    done
    after=$(heard 10)
    asked1=$(stat scanRepairsAsked); run1=$(stat "scanRepairsRun$level"); esc1=$(stat scanRepairsEscalated)
    snapshot "$label after the scan (heard $after in 10 s)"
    note "attempt '$label': heard $before before, $after after; repairs asked $(( asked1 - asked0 )), run at this level $(( run1 - run0 )), handed up to the restart $(( esc1 - esc0 )), last level $(stat scanRepairLastLevel), last error $(stat scanRepairLastError)"
    if [ "$DRY" = 1 ]; then
        WORKS=1
    elif [ "$level" != 0 ] && [ "$asked1" -le "$asked0" ]; then
        SUMMARY="$SUMMARY   $label: no scan reached the firmware, so nothing was tested\n"
        say "   $label: macOS did not scan; not tested."
        NOSCAN=$(( NOSCAN + 1 ))
        return 0
    elif [ "$level" != 0 ] && { [ "$run1" -le "$run0" ] || [ "$esc1" -gt "$esc0" ]; }; then
        # The driver fell back to the full restart (or ran nothing at this strength): the count says nothing about this one.
        SUMMARY="$SUMMARY   $label: its command did not go through ($(( run1 - run0 )) run, $(( esc1 - esc0 )) handed up to the restart)\n"
        say "   $label: its command did not go through."
        return 0
    elif [ "$after" -ge 20 ] && [ $(( after * 10 )) -ge $(( before * 4 )) ]; then
        WORKS=1
    fi
    SUMMARY="$SUMMARY   $label: $before frames in 10 s before the scan, $after after -> $( [ "$WORKS" = 1 ] && echo 'keeps hearing' || echo 'goes deaf' )\n"
    say "   $label: $before frames before the scan, $after after."
}

say ""
say "Unattended part: one to three minutes. Nothing to do until it asks."
for LEVEL in 1 2 3 4; do
    case "$LEVEL" in 1) NAME="repair 1 (vdev up again)";; 2) NAME="repair 2 (vdev down and up)";; 3) NAME="repair 3 (vdev restart)";; *) NAME="repair 4 (cell restarted)";; esac
    attempt "$NAME" "$LEVEL" 0
    if [ "$WORKS" = 1 ]; then CHOSEN="$NAME, debug.qwz.nativescanfix=$LEVEL"; BOOT="qwzawdlscanfix=$LEVEL"; break; fi
    [ "$DRY" = 1 ] && break
done
if [ -z "$CHOSEN" ] && [ "$NOSCAN" -ge 4 ]; then
    say ""
    say "macOS did not scan when asked, four times over, so no repair could be tested. Nothing was left changed."
    exit 0
fi
if [ -z "$CHOSEN" ]; then
    attempt "scans kept from the firmware" 0 1
    if [ "$WORKS" = 1 ]; then CHOSEN="scans answered from the known-network list, debug.qwz.nativescanhold=1"; BOOT="qwzawdlscanhold=1"; fi
fi
if [ -z "$CHOSEN" ]; then
    say ""
    say "None of the repairs kept the AirDrop radio hearing after a scan. No transfers are asked for."
    exit 0
fi

say ""
say "Working setting: $CHOSEN."
say "Now two transfers. Use a photo or a file of a few MB."
OK=0
for DIRECTION in 'iPhone to Mac' 'Mac to iPhone'; do
    snapshot "transfer start $DIRECTION"
    B0=$(stat rxDataBytes); T0=$(stat txDataAckedBytes); S0=$(date +%s)
    if [ "$DRY" = 1 ]; then ANSWER=s
    else
        ANSWER=""
        while [ "$ANSWER" != y ] && [ "$ANSWER" != n ] && [ "$ANSWER" != s ]; do
            read -r -p "Send one $DIRECTION by AirDrop. When it has arrived or failed type y (arrived), n (failed) or s (skip), then Enter: " ANSWER || ANSWER=s
        done
    fi
    B1=$(stat rxDataBytes); T1=$(stat txDataAckedBytes); S1=$(date +%s)
    snapshot "transfer end $DIRECTION: $ANSWER"
    note "transfer $DIRECTION: $ANSWER, $(( S1 - S0 )) s, received $(( B1 - B0 )) bytes, sent and acknowledged $(( T1 - T0 )) bytes, repairs asked so far $(stat scanRepairsAsked)"
    SUMMARY="$SUMMARY   $DIRECTION: $( [ "$ANSWER" = y ] && echo arrived || { [ "$ANSWER" = n ] && echo FAILED || echo skipped; } ), $(( (B1 - B0) / 1024 )) kB in and $(( (T1 - T0) / 1024 )) kB out over the AirDrop radio in $(( S1 - S0 )) s\n"
    [ "$ANSWER" = y ] && OK=$(( OK + 1 ))
done
if [ "$OK" = 2 ]; then
    KEEP=1
    SUMMARY="$SUMMARY   To keep this across reboots: bash ~/boot-arg.sh add qwzawdlsamechan=1 && bash ~/boot-arg.sh add $BOOT && sudo reboot\n"
fi
exit 0
