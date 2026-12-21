# AmigaBridge v1.2

Headless wireless USB storage for Retro Games THEA1200, powered by a Raspberry Pi Zero W or Zero 2 W.

The Pi presents a **writable FAT32 USB mass-storage device** while exposing a separate authenticated SMB file-transfer queue over 2.4 GHz Wi-Fi. No HDMI display or keyboard is required.

## Architecture

```text
PC -- Wi-Fi/SMB --> incoming --> boot-time sync --> writable FAT32 image
                       |                              ↕ USB mass storage
                       +--> sent archive              THEA1200
```

- Incoming files are copied to the USB image before it is attached at each boot.
- Existing Amiga files/saves are not overwritten or deleted. Conflicts receive a `.pc-HASH` filename; identical files are skipped.
- Successfully transferred files move to the `sent` share.
- There is no live or reverse sync of Amiga saves. Never mount the virtual disk directly while it is exposed over USB.
- Manual sync is available via SSH or the authenticated LAN web dashboard after safely ejecting the virtual drive in THEA1200.

## Getting started

See the [bill of materials](BOM.md) and [headless quick-start guide](payload/README.txt). Download the corresponding image and checksum from [GitHub Releases](https://github.com/gmartijn/AmigaBridge/releases). Verify the checksum, then flash using Raspberry Pi Imager, skip its customisation prompts, then edit `amigabridge.ini` on the visible FAT boot partition. The first boot requires internet access to install Samba and the HTTPS gateway.

| Setting | Default |
| --- | --- |
| Hostname | `amigabridge.local` |
| SMB username | `amiga` |
| Transfer share | `\\\\amigabridge\\incoming` |
| Archive share | `\\\\amigabridge\\sent` |
| SD card | 64 GB recommended |
| Virtual FAT32 storage | 24 GiB |
| Management | HTTPS on port 8443 (local Wi-Fi subnet); SSH recovery |

Do not put real passwords in the repository. The tracked configuration is an [example only](payload/amigabridge.ini.example).

## Direct LAN management

Open **https://amigabridge.local:8443/** from a device on your home Wi-Fi subnet. No SSH tunnel is necessary.

- Username: `amiga`. Use `web_password` from the configuration (or `admin_password` if left blank).
- On the first boot the Pi creates a unique TLS certificate and private key. The public device CA is saved to `/boot/firmware/AmigaBridge-LAN-CA.crt`. Obtain it from the SD card after a safe shutdown, or use SSH/SCP after verifying the SSH server identity. Verify its SHA-256 fingerprint with `sudo amigabridge-webctl fingerprint` over trusted SSH, then import that CA into your computer/browser's trusted certificate store. Do not ignore certificate warnings. The CA's signing private key is destroyed after generation; the web server key stays on the Pi.
- Use the hostname, not the numerical IP; the certificate covers `amigabridge.local` and `amigabridge`. If mDNS does not work, configure local DNS or a hosts entry to map the hostname to the Pi's address.
- Nginx enforces TLS, authentication and an IPv4 source restriction to the private Wi-Fi subnet. The original controller remains bound to loopback, and the dashboard is not available over plain HTTP. Never forward port 8443 (or SSH/SMB) on your router. Use only a trusted LAN.
- If the Pi changes networks, restart `amigabridge-web-lan.service` or reboot to recalculate the allowed subnet. The gateway fails closed if no RFC1918 IPv4 Wi-Fi subnet is present.
- Reset the dashboard password using `sudo amigabridge-webctl configure`. For troubleshooting, use `sudo journalctl -u amigabridge-web-lan -b` and the original SSH tunnel: `ssh -L 8080:127.0.0.1:8080 amiga@amigabridge.local`.

### Upgrade an existing v1.1 SD card without reflashing

Get the v1.2 source onto the Pi (for a private repository, download its source ZIP on your PC, copy it over SCP, and extract it on the Pi). From the extracted project directory, run:

```sh
sudo bash scripts/enable-lan-web.sh
```

Choose the dashboard password when prompted. This installs the gateway and creates the device certificate; it does not reformat or modify the USB image or transfer queue. Back up important saves before any system upgrade. The script assumes a dedicated AmigaBridge appliance and refuses to replace an independently enabled Nginx service.

## Build an SD card image

On a Linux host with at least 8 GB of free storage, install the standard build dependencies (Debian/Ubuntu):

```sh
sudo apt install curl xz-utils e2fsprogs mtools python3
./scripts/build-image.sh
```

This downloads the pinned official Raspberry Pi OS Bookworm Lite ARMHF image, verifies its SHA-256, adds the project payload and boot configuration, checks the ext4 filesystem and produces a compressed SD image in `dist/`. No root access is needed for the build itself.

A previously downloaded official image may be supplied using `BASE_IMAGE=/path/to/official.img.xz`. Use `--raw` to skip compression. Fresh builds are functionally equivalent, not guaranteed byte-identical to the original v1.1 artifact, because file timestamps and compression may differ. The [checksum](AmigaBridge_v1.1.img.xz.sha256) refers to the original delivered v1.1 image, not a reconstruction. The binary image is intentionally excluded from Git history.

## Development and validation

```sh
python3 -m unittest discover -s tests -v
bash -n scripts/build-image.sh scripts/enable-lan-web.sh
```

The tests cover file transfer, collision preservation, identical-file handling and retry behavior using temporary directories, plus TLS certificate and LAN gateway configuration tests. The project is experimental: boot, USB enumeration, write compatibility and host-port power are still unverified on physical THEA1200 / Pi hardware.

**Always safely eject and shut down before removing power.** The writable image contains Amiga-side changes and must be backed up before filesystem repair or reflashing. If FAT32 verification fails, the drive is kept disconnected rather than automatically reformatted.

This project is independent of Retro Games Ltd and Raspberry Pi Ltd.
