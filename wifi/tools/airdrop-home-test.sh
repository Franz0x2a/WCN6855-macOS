#!/bin/bash
# Focused w8 test: home-channel passive listens survive a real Wi-Fi scan.
# The original listener and every modified switch are restored on exit.
set -euo pipefail
umask 077
SCAN_DIR="$(cd "$(dirname "$0")" && pwd)/home-test-$(date +%Y%m%dT%H%M%S)"
mkdir "$SCAN_DIR"
SCAN_LOG="$SCAN_DIR/result.txt"
SCAN_BUILD="$(ioreg -l -w0 -r -k QwzAWDLRadioBuild | sed -n 's/.*"QwzAWDLRadioBuild" = "\([^"]*\)"/\1/p')"
[ "$SCAN_BUILD" = w8-20261129 ] || { echo "Install w8 and reboot before this test."; exit 1; }
[ "$(sysctl -n debug.qwz.celldata)" = 0 ] || { echo "The data-path probe must be off for this comparison."; exit 1; }
[ "$(sysctl -n debug.qwz.nativescanpromisc)" = 1 ] || { echo "The w7 scan receive change is disabled."; exit 1; }
SCAN_KNOBS=(moncoexdwell moncoexrest moncoexdwellflags nativehomelisten)
SCAN_VALUES=()
for SCAN_KNOB in "${SCAN_KNOBS[@]}"; do
    SCAN_VALUE="$(sysctl -n "debug.qwz.$SCAN_KNOB")"
    case "$SCAN_VALUE" in ''|*[!0-9]*) echo "Cannot save $SCAN_KNOB."; exit 1;; esac
    SCAN_VALUES+=("$SCAN_VALUE")
done
SCAN_ORIGINAL="$(sysctl -n debug.qwz.mon)"
SCAN_MODE="$(sysctl -n debug.qwz.moncoexmode)"
case "$SCAN_ORIGINAL" in 44|149) ;; *) echo "The native cell must already be running on 44 or 149."; exit 1;; esac
case "$SCAN_MODE" in 0|1) ;; *) echo "Unexpected original cell form."; exit 1;; esac
SCAN_CHANGED=0
scan_link() {
    # This command deliberately causes real scans. Use only at the two
    # marked points, never as an incidental status poll during this test.
    system_profiler SPAirPortDataType 2>/dev/null |
        sed -n '/Current Network Information/,/Other Local/p' |
        grep -E 'PHY Mode|Channel:|Transmit Rate|MCS Index' | sed 's/^ */ /'
}
scan_snapshot() {
    {
        printf '\n== %s %s\n' "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$1"
        sysctl debug.qwz.mon debug.qwz.moncoexmode debug.qwz.nativescanpromisc debug.qwz.nativehomelisten debug.qwz.moncoexdwell debug.qwz.moncoexrest debug.qwz.moncoexdwellflags debug.qwz.celldata debug.qwz.he160
        sudo -n /usr/sbin/sysctl -q debug.qwz.publish=1
        ioreg -l -w0 -r -k QwzAWDLRadioStats
        ioreg -l -w0 -r -k QwzMacLog
    } >> "$SCAN_LOG" 2>&1
}
scan_restore() {
    local result=$? ok=1
    trap - EXIT INT TERM
    if [ "$SCAN_CHANGED" = 1 ]; then
        sudo -n sysctl debug.qwz.nativehomelisten=0 >> "$SCAN_LOG" 2>&1 || ok=0
        # Stop submitting home listens and let the last 100 ms operation end
        # before recreating the original cell. Real scan events keep ownership.
        sleep 2
        sudo -n sysctl "debug.qwz.moncoexmode=$SCAN_MODE" >> "$SCAN_LOG" 2>&1 || ok=0
        # Recreate even when the original channel equals the test channel:
        # writing the same channel alone does not apply a changed cell form.
        sudo -n sysctl debug.qwz.mon=0 >> "$SCAN_LOG" 2>&1 || ok=0
        for attempt in 1 2 3 4 5 6; do
            if sudo -n sysctl "debug.qwz.mon=$SCAN_ORIGINAL" >> "$SCAN_LOG" 2>&1 &&
                [ "$(sysctl -n debug.qwz.mon)" = "$SCAN_ORIGINAL" ]; then
                break
            fi
            sleep 5
        done
        [ "$(sysctl -n debug.qwz.mon)" = "$SCAN_ORIGINAL" ] || ok=0
        for SCAN_INDEX in "${!SCAN_KNOBS[@]}"; do
            sudo -n sysctl "debug.qwz.${SCAN_KNOBS[$SCAN_INDEX]}=${SCAN_VALUES[$SCAN_INDEX]}" >> "$SCAN_LOG" 2>&1 || ok=0
        done
        if [ "$ok" = 1 ]; then
            echo "Restored the original AirDrop channel, cell form and listen settings."
        else
            echo "Restoration needs attention: sudo sysctl debug.qwz.moncoexmode=$SCAN_MODE debug.qwz.mon=$SCAN_ORIGINAL"
            for SCAN_INDEX in "${!SCAN_KNOBS[@]}"; do
                echo "sudo sysctl debug.qwz.${SCAN_KNOBS[$SCAN_INDEX]}=${SCAN_VALUES[$SCAN_INDEX]}"
            done
            result=1
        fi
    fi
    echo "Saved private diagnostics: $SCAN_DIR"
    exit "$result"
}
trap scan_restore EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
echo "Keep the iPhone unlocked nearby and other AirDrop transfers idle."
echo "This enables passive listens on the Wi-Fi channel (100 ms, with 20 ms rest), runs a real scan,"
echo "then asks for one transfer in each direction. Control-C restores the original settings."
sudo -v
SCAN_LINK_BEFORE="$(scan_link)"
printf '%s\n' "$SCAN_LINK_BEFORE" >> "$SCAN_LOG"
SCAN_HOME="$(printf '%s\n' "$SCAN_LINK_BEFORE" | sed -nE 's/.*Channel: ([0-9]+).*/\1/p')"
SCAN_WIDTH="$(printf '%s\n' "$SCAN_LINK_BEFORE" | sed -nE 's/.*Channel: [0-9]+ \((.*)\).*/\1/p')"
case "$SCAN_HOME" in 44|149) ;; *) echo "This comparison needs the Wi-Fi link on 44 or 149."; exit 1;; esac
[ -n "$SCAN_WIDTH" ] || { echo "Cannot verify the current channel width."; exit 1; }
scan_snapshot before-move
SCAN_CHANGED=1
sudo -n sysctl debug.qwz.nativehomelisten=0 >> "$SCAN_LOG" 2>&1
sudo -n sysctl debug.qwz.moncoexmode=1 >> "$SCAN_LOG" 2>&1
# A full stop makes the temporary form explicit even if already on the home channel.
sudo -n sysctl debug.qwz.mon=0 >> "$SCAN_LOG" 2>&1
sudo -n sysctl "debug.qwz.mon=$SCAN_HOME" >> "$SCAN_LOG" 2>&1
sudo -n sysctl debug.qwz.moncoexdwell=100 debug.qwz.moncoexrest=20 "debug.qwz.moncoexdwellflags=$((SCAN_VALUES[2] | 1))" debug.qwz.nativehomelisten=1 >> "$SCAN_LOG" 2>&1
sysctl -b debug.qwz.moncap > "$SCAN_DIR/before-listen.bin"
scan_snapshot home-listen-start
sleep 15
scan_snapshot before-deliberate-scan
sysctl -b debug.qwz.moncap > "$SCAN_DIR/before-scan.bin"
echo "Running the deliberate Wi-Fi scan and checking that the link width stays $SCAN_WIDTH."
SCAN_LINK_AFTER="$(scan_link)"
printf '%s\n' "$SCAN_LINK_AFTER" >> "$SCAN_LOG"
SCAN_CHANNEL_AFTER="$(printf '%s\n' "$SCAN_LINK_AFTER" | sed -nE 's/.*Channel: ([0-9]+).*/\1/p')"
SCAN_WIDTH_AFTER="$(printf '%s\n' "$SCAN_LINK_AFTER" | sed -nE 's/.*Channel: [0-9]+ \((.*)\).*/\1/p')"
if [ "$SCAN_CHANNEL_AFTER" != "$SCAN_HOME" ] || [ "$SCAN_WIDTH_AFTER" != "$SCAN_WIDTH" ]; then
    echo "The link channel/width changed. Stopping and restoring the original listener."
    exit 1
fi
scan_snapshot after-deliberate-scan
for SCAN_STEP in 1 2 3; do sleep 5; scan_snapshot after-scan-listen; done
sysctl -b debug.qwz.moncap > "$SCAN_DIR/after-scan.bin"
for SCAN_DIRECTION in 'iPhone to Mac' 'Mac to iPhone'; do
    scan_snapshot "transfer-start $SCAN_DIRECTION"
    SCAN_RESULT=""
    while [ -z "$SCAN_RESULT" ]; do
        read -r -p "Send one small file $SCAN_DIRECTION. Type arrived, failed or skipped, then Enter: " SCAN_RESULT
    done
    printf '%s %s: %s\n' "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$SCAN_DIRECTION" "$SCAN_RESULT" >> "$SCAN_LOG"
    scan_snapshot "transfer-end $SCAN_DIRECTION"
done
echo "Test finished. The original settings will now be restored."
