#!/usr/bin/env bash
# Upgrade an already provisioned v1.2 appliance without altering USB or SMB.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
[[ $EUID -eq 0 ]] || { echo "Run using sudo." >&2; exit 1; }
conf=/etc/amigabridge
ctl=/usr/local/sbin/amigabridge-webctl
public=/boot/firmware/AmigaBridge-LAN-CA.crt
[[ -f /var/lib/amigabridge/setup.done && -x "$ctl" && -f "$conf/web.htpasswd" ]] || {
    echo "Complete v1.2 LAN management setup first (see scripts/enable-lan-web.sh for v1.1)." >&2; exit 1;
}
for file in web-ca.crt web-server.crt web-server.key; do
    [[ -f "$conf/$file" ]] || { echo "Existing TLS configuration is incomplete." >&2; exit 1; }
done
backup="$(mktemp -d)"
trap 'rm -rf -- "$backup"' EXIT
cp -a -- "$ctl" "$conf/web-ca.crt" "$conf/web-server.crt" "$conf/web-server.key" "$backup/"
if [[ -f "$public" ]]; then cp -- "$public" "$backup/public-ca.crt"; fi
# Stop the old listener before replacing the controller/certificate.
systemctl stop amigabridge-web-lan.service
if install -m 0755 payload/amigabridge-webctl "$ctl" &&
    systemctl start amigabridge-web-lan.service &&
    systemctl is-active --quiet amigabridge-web-lan.service; then
    echo "LAN IP access enabled. Review the current TLS CA fingerprint:"
    "$ctl" fingerprint
    "$ctl" urls
    echo "Verify and trust $public before browsing. Existing password unchanged."
else
    echo "Upgrade failed; restoring previous controller and certificates." >&2
    systemctl stop amigabridge-web-lan.service || true
    install -m 0755 "$backup/amigabridge-webctl" "$ctl"
    cp -a -- "$backup/web-ca.crt" "$backup/web-server.crt" "$backup/web-server.key" "$conf/"
    if [[ -f "$backup/public-ca.crt" ]]; then
        cp -- "$backup/public-ca.crt" "$public"
    else
        rm -f -- "$public"
    fi
    systemctl start amigabridge-web-lan.service || true
    exit 1
fi
