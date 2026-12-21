#!/usr/bin/env bash
# Build the AmigaBridge boot image from a pinned, verified upstream image.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
ROOT="$PWD"
BASE_URL="https://downloads.raspberrypi.com/raspios_oldstable_lite_armhf/images/raspios_oldstable_lite_armhf-2026-12-18/2026-12-18-raspios-bookworm-armhf-lite.img.xz"
BASE_SHA="d871a558effbe213200fa4b65d393657768c30a77e363a83033391d76f31de96"
RAW_ONLY=false
case "${1:-}" in
  "") ;;
  --raw) RAW_ONLY=true ;;
  *) echo "Usage: $0 [--raw]" >&2; exit 2 ;;
esac
for cmd in curl xz python3 debugfs e2fsck mcopy sha256sum cmp; do
  command -v "$cmd" >/dev/null || { echo "Missing dependency: $cmd" >&2; exit 1; }
done
mkdir -p "$ROOT/dist"
work="$(mktemp -d "$ROOT/dist/.build.XXXXXX")"
trap 'rm -rf -- "$work"' EXIT
base="${BASE_IMAGE:-$work/upstream.img.xz}"
if [[ -z "${BASE_IMAGE:-}" ]]; then
  curl --fail --location --retry 3 "$BASE_URL" -o "$base"
fi
printf '%s  %s\n' "$BASE_SHA" "$base" | sha256sum -c -
raw="$work/AmigaBridge_v1.2.img"
xz -dc "$base" > "$raw"
read -r boot_offset root_offset root_bytes < <(python3 - "$raw" <<'PY'
import struct,sys
with open(sys.argv[1],"rb") as f: m=f.read(512)
assert m[510:]==b"\x55\xaa", "Invalid MBR"
boot_start,boot_count=struct.unpack_from("<II",m,446+8)
root_start,root_count=struct.unpack_from("<II",m,462+8)
assert m[450] in (0x0b,0x0c) and m[466]==0x83, "Unexpected partition layout"
assert boot_count and root_count and root_start>=boot_start+boot_count
print(boot_start*512,root_start*512,root_count*512)
PY
)
python3 - "$raw" "$work/root.ext4" "$root_offset" "$root_bytes" <<'PY'
import sys
src,dst,offset,length=sys.argv[1:]
with open(src,"rb") as a,open(dst,"wb") as b:
    a.seek(int(offset)); left=int(length)
    while left:
        data=a.read(min(left,1024*1024))
        if not data: raise RuntimeError("Unexpected end of image")
        b.write(data);left-=len(data)
PY
cat > "$work/debugfs.commands" <<'CMDS'
write payload/amigabridge /usr/local/sbin/amigabridge
set_inode_field /usr/local/sbin/amigabridge mode 0100755
write payload/amigabridge-setup /usr/local/sbin/amigabridge-setup
set_inode_field /usr/local/sbin/amigabridge-setup mode 0100755
write payload/amigabridge-web /usr/local/sbin/amigabridge-web
set_inode_field /usr/local/sbin/amigabridge-web mode 0100755
write payload/amigabridge-ftpctl /usr/local/sbin/amigabridge-ftpctl
set_inode_field /usr/local/sbin/amigabridge-ftpctl mode 0100755
write payload/amigabridge-ftp.service /etc/systemd/system/amigabridge-ftp.service
set_inode_field /etc/systemd/system/amigabridge-ftp.service mode 0100644
write payload/amigabridge-update /usr/local/sbin/amigabridge-update
set_inode_field /usr/local/sbin/amigabridge-update mode 0100755
write payload/amigabridge-update.service /etc/systemd/system/amigabridge-update.service
set_inode_field /etc/systemd/system/amigabridge-update.service mode 0100644
write payload/amigabridge-update.timer /etc/systemd/system/amigabridge-update.timer
set_inode_field /etc/systemd/system/amigabridge-update.timer mode 0100644
write payload/amigabridge-webctl /usr/local/sbin/amigabridge-webctl
set_inode_field /usr/local/sbin/amigabridge-webctl mode 0100755
write payload/amigabridge-web-lan.service /etc/systemd/system/amigabridge-web-lan.service
set_inode_field /etc/systemd/system/amigabridge-web-lan.service mode 0100644
write payload/amigabridge-setup.service /etc/systemd/system/amigabridge-setup.service
set_inode_field /etc/systemd/system/amigabridge-setup.service mode 0100644
write payload/amigabridge-usb.service /etc/systemd/system/amigabridge-usb.service
set_inode_field /etc/systemd/system/amigabridge-usb.service mode 0100644
write payload/amigabridge-web.service /etc/systemd/system/amigabridge-web.service
set_inode_field /etc/systemd/system/amigabridge-web.service mode 0100644
rm /etc/systemd/system/multi-user.target.wants/userconfig.service
symlink /etc/systemd/system/userconfig.service /dev/null
symlink /etc/systemd/system/multi-user.target.wants/amigabridge-setup.service /etc/systemd/system/amigabridge-setup.service
CMDS
# debugfs batch mode does not necessarily return a nonzero code for a failed
# individual command. Verify the inserted files byte-for-byte before writing.
debugfs -w -f "$work/debugfs.commands" "$work/root.ext4"
for name in amigabridge amigabridge-setup amigabridge-web amigabridge-webctl amigabridge-update amigabridge-ftpctl; do
  debugfs -R "dump /usr/local/sbin/$name \"$work/verify-$name\"" "$work/root.ext4"
  cmp "payload/$name" "$work/verify-$name"
  debugfs -R "stat /usr/local/sbin/$name" "$work/root.ext4" | grep -q 'Mode:  0755'
done
for name in amigabridge-setup amigabridge-usb amigabridge-web amigabridge-web-lan amigabridge-update amigabridge-ftp; do
  debugfs -R "dump /etc/systemd/system/$name.service \"$work/verify-$name.service\"" "$work/root.ext4"
  cmp "payload/$name.service" "$work/verify-$name.service"
done
debugfs -R "dump /etc/systemd/system/amigabridge-update.timer \"$work/verify-update.timer\"" "$work/root.ext4"
cmp payload/amigabridge-update.timer "$work/verify-update.timer"
debugfs -R "stat /etc/systemd/system/multi-user.target.wants/amigabridge-setup.service" "$work/root.ext4" | grep -q 'Fast link dest: "/etc/systemd/system/amigabridge-setup.service"'
e2fsck -fn "$work/root.ext4"
python3 - "$raw" "$work/root.ext4" "$root_offset" "$root_bytes" <<'PY'
import shutil,sys,os
dst,src,offset,length=sys.argv[1:]
assert os.stat(src).st_size==int(length)
with open(dst,"r+b") as a,open(src,"rb") as b:
    a.seek(int(offset));shutil.copyfileobj(b,a,1024*1024)
PY
mcopy -i "$raw@@$boot_offset" ::config.txt "$work/config.txt"
printf '\n# AmigaBridge USB peripheral mode\ndtoverlay=dwc2,dr_mode=peripheral\n' >> "$work/config.txt"
mcopy -o -i "$raw@@$boot_offset" "$work/config.txt" ::config.txt
mcopy -o -i "$raw@@$boot_offset" payload/amigabridge.ini.example ::amigabridge.ini
mcopy -o -i "$raw@@$boot_offset" payload/README.txt ::AMIGABRIDGE-README.txt
mcopy -i "$raw@@$boot_offset" ::amigabridge.ini "$work/verify-config"
cmp payload/amigabridge.ini.example "$work/verify-config"
if "$RAW_ONLY"; then
  mv "$raw" "$ROOT/dist/AmigaBridge_v1.2.img"
  artifact="AmigaBridge_v1.2.img"
else
  xz -T0 -6 "$raw"
  xz -t "$raw.xz"
  mv "$raw.xz" "$ROOT/dist/AmigaBridge_v1.2.img.xz"
  artifact="AmigaBridge_v1.2.img.xz"
fi
(cd "$ROOT/dist"; sha256sum "$artifact" > "$artifact.sha256")
echo "Built and verified: dist/$artifact"
