# Apple Watch unlock and authentication diagnostics

These temporary tools investigate native Watch discovery, eligibility,
connection and authentication. They change no kext, pairing key, NVRAM
identity, power/wake setting or Wi-Fi configuration. A native result is never
invented or treated as permission to access another application.

Apple's unlock flow starts over BLE and uses peer-to-peer Wi-Fi for secure
distance measurement. Bluetooth discovery alone cannot establish that secure
unlock works. Both screen unlock and application approval must be tested.
See [Apple Platform Security](https://support.apple.com/guide/security/sec6ab47ebfc/web)
and [Auto Unlock setup](https://support.apple.com/102442).

## Native eligibility and approval probe

`tools/check-watch.m` uses public LocalAuthentication APIs. Its default mode
calls `canEvaluatePolicy` for companion-only authentication and reads the
Watch mechanism's presence/usability from `LAEnvironment`. It does not read
or print pairing hashes, device identities, passwords or keychain contents.
Output is timestamped JSON with native error domains/codes. Eligibility is
not a successful Bluetooth connection or authentication.

Build on the MacBook with the current Xcode SDK:

```bash
mkdir -p build/tools
xcrun clang -arch arm64 -arch x86_64 -mmacosx-version-min=15.0 \
  -fobjc-arc -fblocks -O2 -g0 -Wall -Wextra -Werror \
  -framework Foundation -framework LocalAuthentication \
  -framework SystemConfiguration tools/check-watch.m \
  -o build/tools/watch-preflight
strip -S build/tools/watch-preflight
codesign --force --sign - build/tools/watch-preflight
```

Run the default query on the test machine:

```bash
./watch-preflight
```

The explicit local-only mode requests a real native companion authentication:

```bash
./watch-preflight --authenticate
```

Run that command in a local Terminal at the Mac while wearing the unlocked
Watch. Double-click its side button only if the native prompt asks. The
helper refuses this mode in an SSH session or for a different console user.
It requests no password fallback, opens no protected resource and changes no
setting. It exits after the native result or cancels after 90 seconds. This
tests application authentication, not the lock screen. Preflight errors from
an SSH session must be compared with a local run before assigning a cause.

`LAError` -11 means the companion is unavailable to that native policy; it
does not by itself identify a firmware, radio, pairing or ranging failure.
An empty mechanism list is a native snapshot, not grounds to delete pairing
material. Missing attested-key log messages also require context; do not
reset keys based on a single diagnostic line.

On the audited test machine, the newer companion-inventory query reports
`companions not supported` while native Watch-policy authentication succeeds.
Its empty inventory must not override an actual native authentication result.

## Short control-log recording

Keep `record-watch.py` beside `record-continuity.py`. It adds Watch/Auto Unlock
and authentication-service control events to the read-only recorder. Keep
private captures outside Git. It enables no persistent logging configuration.

```bash
WATCHREC="$PWD/tools/record-watch.py"
WATCHCAP="$HOME/BT-watch-$(date +%Y%m%dT%H%M%S)"
umask 077
mkdir -p "$WATCHCAP"
nohup /usr/bin/python3 "$WATCHREC" run --output "$WATCHCAP" \
  --duration 1800 --interval 5 > "$WATCHCAP/launcher.log" 2>&1 < /dev/null &
```

Before the local authentication test, mark `approval01-before`; after the
native result, mark `approval01-after`. For screen unlock, first complete one
normal password login after boot and mark `unlock01-before`. Locally run
`pmset displaysleepnow`, wait about ten seconds, wake the display with one
mouse movement and leave the keyboard untouched for fifteen seconds. If
it fails, log in normally and mark `unlock01-after`. Keep actual attempt
times and whether the Watch prompt appeared. No system sleep is needed for
this comparison, and none is initiated remotely.

Check that the comparison actually reaches a screen lock. On the audited
boot, forced display sleep left `shieldWindowShowing:0` and started no Watch
session, despite an immediate screen-lock password setting. Display-power
notifications alone do not prove that the session locked. If needed, close
media playback, disconnect screen sharing and locally start the screensaver
with `open -a ScreenSaverEngine`. Wait 15 seconds, wake with the mouse and
leave the keyboard untouched for 20 seconds. Record the actual native lock
and authentication events; this still does not request system sleep.

Use Control–Command–Q only as a separately labeled manual-lock comparison.
On the audited boot it logs `lock mode doesn't allow enabling auto unlock`
and cancels the provider before Bluetooth connects. Fuller logs also show
the keyboard/Return handling path deactivating the provider. This does not
establish a transport failure or a universal restriction on manual locks;
do not override native policy or cancellation behavior.

```bash
/usr/bin/python3 "$WATCHREC" mark --output "$WATCHCAP" --label approval01-before
```

Run each marker at the corresponding event. After the attempts:

```bash
/usr/bin/python3 "$WATCHREC" snapshot --output "$WATCHCAP" --label attempts-after
/usr/bin/python3 "$WATCHREC" stop --output "$WATCHCAP"
```

Keep native logs private. Compare BLE discovery and connection/encryption
events with Auto Unlock/LocalAuthentication errors and Wi-Fi ranging
requests. Unsupported Wi-Fi ranging belongs in the handoff to Claude; no
successful distance result or authentication result should be synthesized.
Close screen-sharing sessions for a controlled unlock comparison, as Apple's
setup guidance requires. Do not change wake settings, system sleep or the
working Bluetooth configuration to make a diagnostic pass.
