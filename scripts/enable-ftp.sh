#!/usr/bin/env bash
# Explicit opt-in; dedicated FTP-only password. No anonymous or Internet FTP.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
(( EUID == 0 )) || { echo "Run using sudo." >&2; exit 1; }
[[ -f /var/lib/amigabridge/setup.done ]] || { echo "Finish first-boot setup first." >&2; exit 1; }
grep -q "amigabridge-ftp.service" /usr/local/sbin/amigabridge || { echo "Install the latest application with scripts/enable-auto-update.sh first." >&2; exit 1; }
if systemctl is-active --quiet vsftpd.service || systemctl is-enabled --quiet vsftpd.service; then
    echo "An independent FTP service is running/enabled; refusing to replace it." >&2
    exit 1
fi
echo "WARNING: Legacy plain FTP sends your FTP password and files unencrypted."
echo "Use a unique FTP password on a trusted LAN only; never forward FTP ports on your router."
read -r -p "Finish SMB/FTP transfers, then type YES to enable legacy FTP: " answer
[[ "$answer" == YES ]] || exit 1
# Prevent the generic package's default server from listening during installation.
systemctl mask vsftpd.service
apt-get -o Acquire::Retries=3 update
apt-get -y --no-install-recommends install vsftpd nftables
if ! id amigaftp >/dev/null 2>&1; then
    useradd --no-create-home --home-dir /srv/amigabridge --shell /usr/sbin/nologin --groups amiga amigaftp
fi
if [[ "$(id -Gn amigaftp)" =~ (^|[[:space:]])sudo($|[[:space:]]) ]]; then
    echo "The existing amigaftp user is privileged; refusing to use it." >&2
    exit 1
fi
usermod -s /usr/sbin/nologin -d /srv/amigabridge -a -G amiga amigaftp
# Do not reuse the administrative (SSH/SMB) password.
passwd amigaftp
[[ -d /etc/amigabridge ]] || install -d -o root -g www-data -m 0750 /etc/amigabridge
printf 'amigaftp\n' >/etc/amigabridge/ftp-users
chmod 0600 /etc/amigabridge/ftp-users
# Dedicated PAM stack: no shell-login permission is granted by enabling FTP.
cat > /etc/pam.d/amigabridge-ftp <<'PAM'
@include common-auth
@include common-account
@include common-session
PAM
chown root:root /srv/amigabridge
chmod 0755 /srv/amigabridge
# Prevent publish and SMB/FTP writes while adjusting existing queue permissions.
exec 9>/run/lock/amigabridge.lock
flock -n 9 || { echo "A USB operation is running; retry later." >&2; exit 1; }
smb_was_active=false
if systemctl is-active --quiet smbd.service; then
    systemctl stop smbd.service
    smb_was_active=true
fi
restore_smb() {
    if "$smb_was_active"; then systemctl start smbd.service; fi
}
trap restore_smb EXIT
systemctl stop amigabridge-ftp.service 2>/dev/null || true
# Shared group and setgid directories let SMB and FTP see each other's queued files.
for share in /srv/amigabridge/incoming /srv/amigabridge/sent; do
    find "$share" -xdev -type d -exec chgrp amiga {} + -exec chmod g+rws {} +
    find "$share" -xdev -type f -exec chgrp amiga {} + -exec chmod g+rw {} +
done
install -m 0755 payload/amigabridge-ftpctl /usr/local/sbin/amigabridge-ftpctl
install -m 0644 payload/amigabridge-ftp.service /etc/systemd/system/
systemctl daemon-reload
restore_smb
smb_was_active=false
flock -u 9
systemctl enable --now amigabridge-ftp.service
echo "Connect using FTP on port 21, username amigaftp and the new FTP password."
echo "Upload to /incoming. Finish transfers and eject USB before publishing."
