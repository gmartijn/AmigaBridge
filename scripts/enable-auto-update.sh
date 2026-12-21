#!/usr/bin/env bash
# Bootstrap on an existing, configured AmigaBridge v1.2 Pi.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
if (( EUID != 0 )); then echo "Run using sudo." >&2; exit 1; fi
if [[ ! -f /var/lib/amigabridge/setup.done || ! -x /usr/local/sbin/amigabridge-webctl ]]; then
    echo "Complete AmigaBridge v1.2 setup first." >&2; exit 1
fi
if ! command -v git >/dev/null; then
    apt-get -o Acquire::Retries=3 update
    apt-get -y --no-install-recommends install git ca-certificates
fi
install -m 0755 payload/amigabridge-update /usr/local/sbin/amigabridge-update
install -m 0644 payload/amigabridge-update.service payload/amigabridge-update.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now amigabridge-update.timer
systemctl start amigabridge-update.service
echo "Auto-updates enabled. View status in the dashboard or with journalctl -u amigabridge-update."
