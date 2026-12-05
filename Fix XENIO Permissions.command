#!/bin/bash
# Double-click this once. It ends macOS forgetting XENIO's permissions (Accessibility, the summon shortcut, Screen &
# System Audio Recording, your Desktop folder) every time XENIO's app is rebuilt.
#
#   1. makes XENIO's own signing identity on this Mac ("XENIO Local Signing", in your login keychain: native/signing.sh)
#   2. rebuilds XENIO Orb and XENIO's helper signed with it, so macOS knows them as the same apps from now on
#   3. clears the permissions macOS keeps for the old builds, so it asks you fresh, once
#   4. opens Privacy & Security
#
# Nothing leaves the Mac. Undo: Keychain Access > login > My Certificates > delete "XENIO Local Signing".
set -u
cd "$(dirname "$0")" || exit 1
echo "XENIO: fixing permissions for good"
echo
identity="$(bash native/signing.sh)"
if [ -z "$identity" ]; then
  echo "The signing identity could not be made. If macOS asked for your keychain password and it was not given, run this again."
  read -r -p "Press Return to close." _
  exit 1
fi
echo "Signing identity: $identity"
bash native/orb/build.sh >/dev/null && echo "XENIO Orb rebuilt and signed"
[ -f native/hands/build.sh ] && bash native/hands/build.sh >/dev/null 2>&1 && echo "XENIO's helper rebuilt and signed"
codesign -dv "native/build/XENIO Orb.app" 2>&1 | grep -q "Authority=$identity" && echo "Checked: XENIO Orb is signed with it" || echo "Warning: XENIO Orb is not signed with it"
tccutil reset All local.xenio.orb >/dev/null 2>&1 && echo "Old permissions cleared: macOS asks once more, and then remembers"
echo
echo "Now: open XENIO, and allow what macOS asks (Accessibility, Screen & System Audio Recording, Desktop folder)."
echo "This is the last time: rebuilds and restarts keep them."
open "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility" 2>/dev/null
read -r -p "Press Return to close." _
