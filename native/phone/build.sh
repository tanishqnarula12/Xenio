#!/bin/bash
# Builds XENIO's Android app with Google's own small tools: no Gradle, no libraries.
#   native/phone/build.sh            -> <data dir>/android/XENIO.apk, made for your own server
# XENIO_ANDROID_TOOLS: a folder with jdk/, tools/android-16 (build-tools) and tools/android-36 (platform).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
tools="${XENIO_ANDROID_TOOLS:-$HOME/Library/Caches/xenio-android}"
data="${XENIO_DATA_DIR:-$HOME/.local/share/xenio}"
bt="$tools/tools/android-16"; jar="$tools/tools/android-36/android.jar"
export JAVA_HOME="$tools/jdk/Contents/Home"; export PATH="$JAVA_HOME/bin:$bt:$PATH"
[ -x "$bt/aapt2" ] && [ -f "$jar" ] || { echo "Google's Android tools are not in $tools"; exit 1; }
host="${XENIO_CLOUD_HOST:-$(/usr/bin/python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["host"])' "$data/cloud_link.json")}"
[[ "$host" =~ ^[a-z0-9.-]+$ ]] || { echo "That is not a server's name"; exit 1; }
out="$here/../build/phone"; mkdir -p "$out" "$data/android"; work="$(mktemp -d "$out/work.XXXXXX")"
mkdir -p "$work/host/values" "$work/gen" "$work/classes" "$work/dex"
printf '<resources><string name="cloud_host" translatable="false">%s</string></resources>\n' "$host" > "$work/host/values/host.xml"  # yours: never in the repository
code=$(( ($(date +%s) - 1766000000) / 60 ))
aapt2 compile --dir "$here/res" -o "$work/res.zip"; aapt2 compile --dir "$work/host" -o "$work/host.zip"
aapt2 link -o "$work/base.apk" -I "$jar" --manifest "$here/AndroidManifest.xml" --java "$work/gen" --min-sdk-version 28 --target-sdk-version 34 --version-code "$code" --version-name "1.0.$code" "$work/res.zip" "$work/host.zip"
find "$here/src" "$work/gen" -name '*.java' > "$work/files"
sed 's/.*/"&"/' "$work/files" > "$work/files.q"
javac -nowarn -Xlint:-options --release 11 -classpath "$jar" -d "$work/classes" "@$work/files.q"
(cd "$work/classes" && find . -name '*.class' > "$work/all.txt")
(cd "$work/classes" && jar cf "$work/classes.jar" .)
d8 --release --min-api 28 --lib "$jar" --output "$work/dex" "$work/classes.jar"
(cd "$work/dex" && zip -q "$work/base.apk" classes.dex)
zipalign -f -p 4 "$work/base.apk" "$work/aligned.apk"
key="$data/android/xenio.keystore"; pass="$data/android/keystore.pass"
if [ ! -f "$key" ]; then  # made once and kept: Android only takes an update that is signed with the same one
    (umask 077; openssl rand -hex 24 > "$pass")
    keytool -genkeypair -keystore "$key" -storetype PKCS12 -storepass:file "$pass" -alias xenio -keyalg RSA -keysize 3072 -validity 12000 -dname "CN=XENIO" >/dev/null 2>&1
    chmod 600 "$key"
fi
apksigner sign --ks "$key" --ks-pass "file:$pass" --ks-key-alias xenio --out "$data/android/XENIO.apk.new" "$work/aligned.apk"
apksigner verify "$data/android/XENIO.apk.new"
mv "$data/android/XENIO.apk.new" "$data/android/XENIO.apk"
printf '1.0.%s' "$code" > "$data/android/version"
find "$work" -depth -delete
echo "XENIO.apk 1.0.$code ($(( $(stat -f %z "$data/android/XENIO.apk") / 1024 )) KB)"
