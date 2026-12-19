# AmigaBridge v1.1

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
- Manual sync is available via SSH or the local web dashboard after safely ejecting the virtual drive in THEA1200.

## Getting started

See the [bill of materials](BOM.md) and [headless quick-start guide](payload/README.txt). Flash the corresponding image using Raspberry Pi Imager, skip its customisation prompts, then edit `amigabridge.ini` on the visible FAT boot partition. The first boot requires internet access to install Samba.

| Setting | Default |
| --- | --- |
| Hostname | `amigabridge.local` |
| SMB username | `amiga` |
| Transfer share | `\\\\amigabridge\\incoming` |
| Archive share | `\\\\amigabridge\\sent` |
| SD card | 64 GB recommended |
| Virtual FAT32 storage | 24 GiB |
| Management | SSH and loopback web dashboard (SSH tunnel) |

Do not put real passwords in the repository. The tracked configuration is an [example only](payload/amigabridge.ini.example).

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
bash -n scripts/build-image.sh
```

The tests cover file transfer, collision preservation, identical-file handling and retry behavior using temporary directories. The project is experimental: boot, USB enumeration, write compatibility and host-port power are still unverified on physical THEA1200 / Pi hardware.

**Always safely eject and shut down before removing power.** The writable image contains Amiga-side changes and must be backed up before filesystem repair or reflashing. If FAT32 verification fails, the drive is kept disconnected rather than automatically reformatted.

This project is independent of Retro Games Ltd and Raspberry Pi Ltd.
