#!/usr/bin/env bash
# Upgrade an already provisioned dedicated AmigaBridge v1.1 appliance.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
[[ $EUID -eq 0 ]] || { echo "Run using sudo." >&2; exit 1; }
[[ -f /var/lib/amigabridge/setup.done && -x /usr/local/sbin/amigabridge-web ]] || { echo "Complete AmigaBridge setup first." >&2; exit 1; }
if systemctl is-active --quiet nginx.service || systemctl is-enabled --quiet nginx.service; then
  echo "An independent nginx service is configured. Stop/disable it manually if this is a dedicated appliance." >&2
  exit 1
fi
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get -y --no-install-recommends install nginx-light openssl
systemctl disable --now nginx.service
install -m 0755 payload/amigabridge-webctl /usr/local/sbin/amigabridge-webctl
install -m 0644 payload/amigabridge-web-lan.service /etc/systemd/system/amigabridge-web-lan.service
/usr/local/sbin/amigabridge-webctl configure
systemctl daemon-reload
systemctl enable --now amigabridge-web.service
systemctl enable amigabridge-web-lan.service
systemctl restart amigabridge-web-lan.service
echo "Open https://amigabridge.local:8443/ or one of these IP URLs after trusting the device CA:"
/usr/local/sbin/amigabridge-webctl urls
echo "Username: amiga. CA certificate: /boot/firmware/AmigaBridge-LAN-CA.crt"
