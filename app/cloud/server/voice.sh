#!/bin/bash
# Run on the server after XENIO Cloud itself runs (install.sh), as root and in the background: gives it XENIO's own voice. Safe to run again.
# Without it everything works, and the phone reads with its own voice.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
home=/opt/xenio-voice; model=$home/kokoro-int8-multi-lang-v1_0; want=1.13.8
mkdir -p "$home"
[ "$(df --output=avail -m / | tail -1)" -gt 2500 ] || { echo "Not enough room for the voice"; exit 0; }

if [ "$(swapon --show --noheadings | wc -l)" = 0 ]; then  # a small server: the voice may never take memory that your mail needs
  [ -f /swapfile ] || { fallocate -l 1G /swapfile; chmod 600 /swapfile; mkswap /swapfile >/dev/null; }
  swapon /swapfile
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
if ! command -v opusenc bzip2 >/dev/null || ! python3 -c 'import ensurepip' 2>/dev/null; then
  for _ in $(seq 60); do fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1 || break; sleep 5; done
  apt-get update -q
  apt-get install -qy --no-install-recommends python3-venv opus-tools bzip2
fi
if [ "$("$home/venv/bin/python" -c 'import importlib.metadata as m; print(m.version("sherpa-onnx"))' 2>/dev/null)" != "$want" ]; then
  python3 -m venv --clear "$home/venv"
  "$home/venv/bin/pip" install -q --no-cache-dir --only-binary=:all: "sherpa-onnx==$want" "sherpa-onnx-core==$want" numpy
fi
sums="75635ea3b85a32d00094dcdd61a258aba87c160f7c264c304a7b3ae9d734195e  model.int8.onnx
1c5a5b983d3d50d8586d437a51f3faa2da7919ce76a013c081e65671a3447c29  voices.bin
6ebb6bb288f20f3ae8d004d3c2ca27697da27c037d75e81a60e2a6a663f95425  tokens.txt
7daaab53a181be9885b853a8582bf1838186317e5dadacbcef9c426d6fa0da14  lexicon-us-en.txt"
if ! (cd "$model" 2>/dev/null && echo "$sums" | sha256sum -c --quiet 2>/dev/null); then  # the very files that your Mac speaks with
  curl -fsSL --retry 5 --retry-all-errors -o "$home/model.tar.bz2" https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-int8-multi-lang-v1_0.tar.bz2
  tar xjf "$home/model.tar.bz2" -C "$home" --no-same-owner
  rm -f "$home/model.tar.bz2"
  (cd "$model" && echo "$sums" | sha256sum -c --quiet)
fi
chmod -R u=rwX,go=rX "$home"
id xenio-voice >/dev/null 2>&1 || useradd --system --home-dir /var/lib/xenio-voice --shell /usr/sbin/nologin xenio-voice

cat > /etc/systemd/system/xenio-voice.service <<UNIT
[Unit]
Description=XENIO's voice
After=network.target

[Service]
User=xenio-voice
WorkingDirectory=/opt/xenio-cloud
ExecStart=$home/venv/bin/python -m app.cloud.voice $model /var/lib/xenio-voice/speed
Environment=PYTHONDONTWRITEBYTECODE=1
Restart=always
RestartSec=2
MemoryMax=700M
OOMScoreAdjust=800
Nice=5
CPUWeight=40
UMask=0077
StateDirectory=xenio-voice
StateDirectoryMode=0700
NoNewPrivileges=yes
CapabilityBoundingSet=
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
IPAddressDeny=any
IPAddressAllow=localhost
RestrictAddressFamilies=AF_INET AF_UNIX
RestrictNamespaces=yes
LockPersonality=yes
SystemCallFilter=@system-service
InaccessiblePaths=-/var/lib/xenio-cloud

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable xenio-voice
systemctl restart xenio-voice
for _ in $(seq 30); do curl -fs http://127.0.0.1:8771/ >/dev/null && break; sleep 1; done
# said once: how fast this server is
curl -fs -m 120 -o /dev/null -H 'Content-Type: application/json' -d '{"text":"Good morning. This is XENIO, and from now on I speak to you on your phone with my own voice."}' http://127.0.0.1:8771/
curl -fs http://127.0.0.1:8771/
