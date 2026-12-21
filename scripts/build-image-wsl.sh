#!/usr/bin/env bash
# Called by build-image-windows.ps1 inside WSL. Run from the repository root.
set -euo pipefail

repo="$(pwd -P)"
install_deps=false
raw_only=false
windows_base=""
while (($#)); do
    case "$1" in
        --install-dependencies) install_deps=true; shift ;;
        --raw) raw_only=true; shift ;;
        --base-image)
            if (($# < 2)) || [[ -z "$2" ]]; then
                echo "Missing path after --base-image" >&2; exit 2
            fi
            windows_base="$2"; shift 2 ;;
        *) echo "Unknown option: $1" >&2; exit 2 ;;
    esac
done

if [[ ! -f "$repo/scripts/build-image.sh" || ! -d "$repo/payload" ]]; then
    echo "Run the Windows wrapper from a complete AmigaBridge checkout." >&2
    exit 1
fi

if "$install_deps"; then
    command -v apt-get >/dev/null || {
        echo "Use a Debian or Ubuntu WSL distribution." >&2; exit 1;
    }
    echo "Installing required Linux build tools (sudo may request your WSL password)..."
    sudo apt-get update
    sudo apt-get install -y --no-install-recommends curl xz-utils e2fsprogs mtools python3
fi

for cmd in curl xz python3 debugfs e2fsck mcopy sha256sum cmp sed; do
    command -v "$cmd" >/dev/null || {
        echo "Missing '$cmd'. Run the PowerShell wrapper with -InstallDependencies." >&2; exit 1;
    }
done

# Stage on the WSL Linux filesystem. Avoid editing ext4 images on Windows
# DrvFS and normalize text in case the Windows checkout uses CRLF endings.
mkdir -p "$HOME/.cache/amigabridge-build"
stage="$(mktemp -d "$HOME/.cache/amigabridge-build/work.XXXXXX")"
out_tmp=""
cleanup() {
    rm -rf -- "$stage"
    if [[ -n "$out_tmp" ]]; then rm -rf -- "$out_tmp"; fi
}
trap cleanup EXIT
available="$(df -Pk "$stage" | awk 'NR==2 {print $4}')"
if [[ ! "$available" =~ ^[0-9]+$ ]] || (( available < 8 * 1024 * 1024 )); then
    echo "At least 8 GiB of free space is required in the WSL build filesystem." >&2
    exit 1
fi

mkdir -p "$stage/scripts" "$stage/payload"
# Copy only required source files, never a populated amigabridge.ini file.
files=(
    scripts/build-image.sh
    payload/amigabridge
    payload/amigabridge-setup
    payload/amigabridge-web
    payload/amigabridge-webctl
    payload/amigabridge-update
    payload/amigabridge-ftpctl
    payload/amigabridge-ftp.service
    payload/amigabridge-update.service
    payload/amigabridge-update.timer
    payload/amigabridge-setup.service
    payload/amigabridge-usb.service
    payload/amigabridge-web.service
    payload/amigabridge-web-lan.service
    payload/amigabridge.ini.example
    payload/README.txt
)
for file in "${files[@]}"; do
    sed 's/\r$//' "$repo/$file" > "$stage/$file"
done

args=()
if "$raw_only"; then
    args+=(--raw)
    artifact=AmigaBridge_v1.2.img
else
    artifact=AmigaBridge_v1.2.img.xz
fi

unset BASE_IMAGE
if [[ -n "$windows_base" ]]; then
    BASE_IMAGE="$(wslpath -a -u "$windows_base")"
    [[ -f "$BASE_IMAGE" ]] || { echo "Base image not reachable from WSL." >&2; exit 1; }
    export BASE_IMAGE
fi

# Use the same upstream SHA check, payload verification, ext4 check and
# compression verification as the existing Linux build script.
bash "$stage/scripts/build-image.sh" "${args[@]}"

# Copy to a temporary directory on the destination filesystem, verify both
# files there, and replace the finished artifacts only after verification.
mkdir -p "$repo/dist"
out_tmp="$(mktemp -d "$repo/dist/.windows-build.XXXXXX")"
cp -- "$stage/dist/$artifact" "$stage/dist/$artifact.sha256" "$out_tmp/"
(cd "$out_tmp" && sha256sum -c "$artifact.sha256")
mv -f -- "$out_tmp/$artifact" "$repo/dist/$artifact"
mv -f -- "$out_tmp/$artifact.sha256" "$repo/dist/$artifact.sha256"
echo "Build complete: dist/$artifact"
