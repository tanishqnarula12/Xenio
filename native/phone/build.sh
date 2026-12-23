#!/bin/bash
# Builds XENIO's Android app with Google's own small tools: no Gradle. One library: sherpa-onnx, which knows the name "Hey XENIO" (Apache License 2.0).
#   native/phone/build.sh            -> <data dir>/android/XENIO.apk, made for your own server
# XENIO_ANDROID_TOOLS: a folder with jdk/, tools/android-16 (build-tools) and tools/android-36 (platform).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
tools="${XENIO_ANDROID_TOOLS:-$HOME/Library/Caches/xenio-android}"
data="${XENIO_DATA_DIR:-$HOME/.local/share/xenio}"
bt="$tools/tools/android-16"; jar="$tools/tools/android-36/android.jar"
export JAVA_HOME="$tools/jdk/Contents/Home"; export PATH="$JAVA_HOME/bin:$bt:$PATH"
[ -x "$bt/aapt2" ] && [ -f "$jar" ] || { echo "Google's Android tools are not in $tools"; exit 1; }
# ---- what hears the name: fetched once, checked, never in the repository ----
ears="$tools/ears"; mkdir -p "$ears"; from="https://github.com/k2-fsa/sherpa-onnx/releases/download"; model="sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01"
right() { [ -f "$2" ] && [ "$(shasum -a 256 "$2" | cut -d' ' -f1)" = "$1" ]; }
get() { right "$1" "$ears/$2" || { curl -fsSL --retry 3 -o "$ears/$2.part" "$from/$3" && right "$1" "$ears/$2.part" && mv "$ears/$2.part" "$ears/$2"; } || { echo "$2 could not be fetched, or it is not the right one"; exit 1; }; }
get 77b7b047fade4eadada96b568eb92615049aaf1dc317c7244e46c1ea38b9a63b engine.jar v1.13.8/sherpa-onnx-jvm-1.13.8.jar
get b22c3fc1b6a45666d28892bb2f7694beeb77a8362d7ebd77c1a5431ec9435471 engine.aar v1.13.8/sherpa-onnx-static-link-onnxruntime-1.13.8.aar
own="$HOME/.local/share/xenio/models/$model"  # your Mac listens with the same one
[ -d "$own" ] || { own="$ears/$model"; [ -d "$own" ] || { curl -fsSL --retry 3 "$from/kws-models/$model.tar.bz2" | tar xj -C "$ears"; }; }
host="${XENIO_CLOUD_HOST:-$(/usr/bin/python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["host"])' "$data/cloud_link.json")}"
[[ "$host" =~ ^[a-z0-9.-]+$ ]] || { echo "That is not a server's name"; exit 1; }
out="$here/../build/phone"; mkdir -p "$out" "$data/android"; work="$(mktemp -d "$out/work.XXXXXX")"
mkdir -p "$work/host/values" "$work/gen" "$work/classes" "$work/dex" "$work/more/assets/names" "$work/more/lib/arm64-v8a"
part() { right "$1" "$own/$2" || { echo "$2 is not the right one"; exit 1; }; cp "$own/$2" "$work/more/assets/names/$3"; }
part fd2ded4050a55d2b1578870ba8697d02371980217806b7558bd0a5cc60f3ba53 tokens.txt tokens.txt
part 1e721676515bcd42a186979733981213c66c80db680e1cc582dfedf3be76e678 encoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx encoder.onnx
part e40ff43297abe815e8898494c17e71bba2152d9d40fa3eb803f75d0f7533329a decoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx decoder.onnx
part eae9da0c7e1e6c6a3f4cc42d167899c388f6c6701b94cb96320e4f55df79624c joiner-epoch-12-avg-2-chunk-16-left-64.int8.onnx joiner.onnx
cp "$here/names.txt" "$here/SHERPA-ONNX.txt" "$work/more/assets/names/"
unzip -qoj "$ears/engine.aar" jni/arm64-v8a/libsherpa-onnx-jni.so -d "$work/more/lib/arm64-v8a"
printf '<resources><string name="cloud_host" translatable="false">%s</string></resources>\n' "$host" > "$work/host/values/host.xml"  # yours: never in the repository
code=$(( ($(date +%s) - 1766000000) / 60 ))
aapt2 compile --dir "$here/res" -o "$work/res.zip"; aapt2 compile --dir "$work/host" -o "$work/host.zip"
aapt2 link -o "$work/base.apk" -I "$jar" --manifest "$here/AndroidManifest.xml" --java "$work/gen" --min-sdk-version 28 --target-sdk-version 34 --version-code "$code" --version-name "1.0.$code" "$work/res.zip" "$work/host.zip"
find "$here/src" "$work/gen" -name '*.java' > "$work/files"
sed 's/.*/"&"/' "$work/files" > "$work/files.q"
javac -nowarn -Xlint:-options --release 11 -classpath "$jar:$ears/engine.jar" -d "$work/classes" "@$work/files.q"
(cd "$work/classes" && find . -name '*.class' > "$work/all.txt")
(cd "$work/classes" && jar cf "$work/classes.jar" .)
d8 --release --min-api 28 --lib "$jar" --output "$work/dex" "$work/classes.jar" "$ears/engine.jar"
(cd "$work/dex" && zip -q "$work/base.apk" classes.dex)
(cd "$work/more" && zip -q9 -r "$work/base.apk" assets lib)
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
