#!/bin/bash
# XENIO's own signing identity on this Mac, made once: "XENIO Local Signing" in your login keychain.
#
# Why: signed "ad hoc" (no certificate), every build of XENIO's apps looks like a new app to macOS, which then forgets
# what you allowed (Accessibility, Screen & System Audio Recording, your Desktop folder) and asks again. Signed with one
# certificate that stays the same, macOS knows it is the same app after every build, and asks once.
#
# It is a self-signed certificate that only signs XENIO's apps on this Mac: it is not trusted for anything else, and
# nothing leaves the Mac. Undo: Keychain Access > login > My Certificates > delete "XENIO Local Signing".
#
# Prints the identity's name when it exists (or was just made); prints nothing when it cannot be made (then the build
# falls back to ad hoc signing, as before).
set -u
NAME="XENIO Local Signing"
KEYCHAIN="$HOME/Library/Keychains/login.keychain-db"

if security find-certificate -c "$NAME" "$KEYCHAIN" >/dev/null 2>&1; then
  echo "$NAME"
  exit 0
fi
[ "${XENIO_NO_SIGNING_SETUP:-}" = "1" ] && exit 0

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cat > "$work/cert.conf" <<EOF
[req]
distinguished_name = dn
x509_extensions = ext
prompt = no
[dn]
CN = $NAME
[ext]
basicConstraints = critical,CA:false
keyUsage = critical,digitalSignature
extendedKeyUsage = critical,codeSigning
EOF
pass="$(LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 24)"
# the Mac's own openssl: its certificate bundles are the kind the keychain imports (newer ones are often refused)
openssl() { if [ -x /usr/bin/openssl ]; then /usr/bin/openssl "$@"; else command openssl "$@"; fi; }
openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -keyout "$work/key.pem" -out "$work/cert.pem" -config "$work/cert.conf" >/dev/null 2>&1 || exit 0
openssl pkcs12 -export -inkey "$work/key.pem" -in "$work/cert.pem" -name "$NAME" -out "$work/id.p12" -passout "pass:$pass" >/dev/null 2>&1 \
  || openssl pkcs12 -legacy -export -inkey "$work/key.pem" -in "$work/cert.pem" -name "$NAME" -out "$work/id.p12" -passout "pass:$pass" >/dev/null 2>&1 \
  || exit 0
# -T: codesign may use the key without asking each build
security import "$work/id.p12" -k "$KEYCHAIN" -P "$pass" -T /usr/bin/codesign >/dev/null 2>&1 || exit 0
security find-certificate -c "$NAME" "$KEYCHAIN" >/dev/null 2>&1 && echo "$NAME"
