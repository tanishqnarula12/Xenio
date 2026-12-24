#!/bin/bash
# Run on the server by XENIO on your Mac (app/cloud/setup.py), as root. Safe to run again: it is also how the server is updated.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
here=$(cd "$(dirname "$0")/../../.." && pwd)  # /opt/xenio-cloud.new

for _ in $(seq 60); do fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1 || break; sleep 5; done  # a new server updates itself first
if ! python3 -c 'import cryptography, httpx, certifi' 2>/dev/null || ! command -v ufw curl >/dev/null; then
  apt-get update -q
  apt-get install -qy --no-install-recommends python3 python3-cryptography python3-httpx python3-certifi tzdata curl ca-certificates ufw
fi
if ! command -v tailscale >/dev/null; then
  . /etc/os-release
  curl -fsSL "https://pkgs.tailscale.com/stable/ubuntu/$VERSION_CODENAME.noarmor.gpg" -o /usr/share/keyrings/tailscale-archive-keyring.gpg
  curl -fsSL "https://pkgs.tailscale.com/stable/ubuntu/$VERSION_CODENAME.tailscale-keyring.list" -o /etc/apt/sources.list.d/tailscale.list
  apt-get update -q
  apt-get install -qy tailscale
fi
systemctl enable --now tailscaled

id xenio-cloud >/dev/null 2>&1 || useradd --system --home-dir /var/lib/xenio-cloud --shell /usr/sbin/nologin xenio-cloud
install -d -m 700 -o xenio-cloud -g xenio-cloud /var/lib/xenio-cloud
[ -f "$here/page/xenio.apk" ] || cp -p /opt/xenio-cloud/page/xenio.apk "$here/page/" 2>/dev/null || true  # not sent again when it is the same
chown -R root:root "$here"
chmod -R u=rwX,go=rX "$here"
(cd "$here" && python3 -c 'import app.cloud.service')  # a copy that cannot start never replaces one that runs
rm -rf /opt/xenio-cloud.old
[ -d /opt/xenio-cloud ] && mv /opt/xenio-cloud /opt/xenio-cloud.old
mv "$here" /opt/xenio-cloud

cat > /etc/systemd/system/xenio-cloud.service <<'UNIT'
[Unit]
Description=XENIO Cloud
After=network-online.target tailscaled.service
Wants=network-online.target

[Service]
User=xenio-cloud
WorkingDirectory=/opt/xenio-cloud
ExecStart=/usr/bin/python3 -m app.cloud.service /var/lib/xenio-cloud
Environment=PYTHONDONTWRITEBYTECODE=1
Restart=always
RestartSec=5
MemoryMax=400M
UMask=0077
StateDirectory=xenio-cloud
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
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
RestrictNamespaces=yes
LockPersonality=yes
SystemCallFilter=@system-service

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable xenio-cloud
systemctl restart xenio-cloud
for _ in $(seq 30); do
  if curl -fs http://127.0.0.1:8770/alive; then  # it runs. Its voice comes after it, and nothing waits for that
    systemd-run --quiet --collect --unit=xenio-voice-setup bash /opt/xenio-cloud/app/cloud/server/voice.sh || true
    exit 0
  fi
  sleep 1
done
journalctl -u xenio-cloud -n 20 --no-pager >&2
exit 1
