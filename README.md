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

Open **https://amigabridge.local:8443/** or **https://<PI-LAN-IP>:8443/** from a device on the same home Wi-Fi subnet. For example, if the Pi has address `192.168.1.123`, open `https://192.168.1.123:8443/`. No SSH tunnel is necessary. To discover the current IP URL(s) on the Pi, run `sudo amigabridge-webctl urls`.

- Username: `amiga`. Use `web_password` from the configuration (or `admin_password` if left blank).
- On the first boot the Pi creates a unique TLS certificate and private key. The public device CA is saved to `/boot/firmware/AmigaBridge-LAN-CA.crt`. Obtain it from the SD card after a safe shutdown, or use SSH/SCP after verifying the SSH server identity. Verify its SHA-256 fingerprint with `sudo amigabridge-webctl fingerprint` over trusted SSH, then import that CA into your computer/browser's trusted certificate store. Do not ignore certificate warnings. The CA's signing private key is destroyed after generation; the web server key stays on the Pi. If the assigned private IPv4 address changes or the certificate expires, the gateway creates a new device CA and certificate at its next restart/reload. Remove the old CA from your client trust store, then verify the new fingerprint and trust the updated CA. A DHCP reservation for the Pi is recommended to keep its IP and CA stable.
- The certificate covers `amigabridge.local`, `amigabridge` and the Pi's assigned RFC1918 IPv4 Wi-Fi address(es). Arbitrary Host headers are rejected with HTTP 421; use an advertised URL. The HTTPS listener binds only to the assigned private Wi-Fi address(es).
- Nginx enforces TLS, authentication and an IPv4 source restriction to the private Wi-Fi subnet. The original controller remains bound to loopback, and the dashboard is not available over plain HTTP. Never forward port 8443 (or SSH/SMB) on your router. Use only a trusted LAN.
- If the Pi changes address or networks, run `sudo systemctl restart amigabridge-web-lan.service` or reboot to recalculate the listener, allowed subnet and IP certificate SANs. The gateway fails closed if no RFC1918 IPv4 Wi-Fi subnet is present.
- Reset the dashboard password using `sudo amigabridge-webctl configure`. For troubleshooting, use `sudo journalctl -u amigabridge-web-lan -b` and the original SSH tunnel: `ssh -L 8080:127.0.0.1:8080 amiga@amigabridge.local`.

### Enable IP access on an existing v1.2 installation

A v1.2 image built before this update only supports the hostname and may return **421 Misdirected Request** when accessed via its numeric IP. Get the latest source onto the Pi, then from the repository root run:

```sh
sudo bash scripts/enable-lan-ip.sh
```

This updates only the LAN management controller and restarts the HTTPS gateway; existing dashboard credentials, USB disk and SMB shares are preserved. The old device CA cannot sign a replacement certificate because its private signing key was intentionally discarded. The script therefore generates a new device CA with the assigned private IP in the server certificate. Verify the new SHA-256 fingerprint and import the new public CA, removing the previous one from your client trust store. The script prints the direct HTTPS URL(s). A failed gateway restart attempts to restore the prior controller and certificates.

### Upgrade an existing v1.1 SD card without reflashing

Get the v1.2 source onto the Pi (for a private repository, download its source ZIP on your PC, copy it over SCP, and extract it on the Pi). From the extracted project directory, run:

```sh
sudo bash scripts/enable-lan-web.sh
```

Choose the dashboard password when prompted. This installs the gateway and creates the device certificate; it does not reformat or modify the USB image or transfer queue. Back up important saves before any system upgrade. The script assumes a dedicated AmigaBridge appliance and refuses to replace an independently enabled Nginx service.

### Workbench-inspired management interface

The management desktop uses original drawer-style shortcuts, beveled utility
windows, and a responsive layout inspired by classic Amiga desktops. Select
**System**, **Transfers**, **USB control**, **Updates**, or **Activity** to jump
to the corresponding window. The top bar displays the current private Wi-Fi
IPv4 address(es) assigned to `wlan0`, not the address used to open the
browser. The IP, USB and FTP status refresh alongside transfer activity every
five seconds. No external fonts, scripts, artwork or new services are needed.
The optional dashboard browser-test workflow produces desktop and mobile PNG
previews using synthetic transfer data (no real files or device access).

### Drag-and-drop browser uploads

Open **Transfers** and drop one or more files into **Drop files here to add to
USB**, or click **Choose files…** (also works on phones). The browser displays
per-file upload progress and whether each file was successfully queued.
Click **Cancel upload** during an HTTP upload to stop the active request and
skip the remaining files in that browser batch. Successfully queued files
stay queued. An interrupted, incomplete file is discarded; if cancellation
happened just as the completed file was being committed, check the incoming
queue before retrying. The button does not cancel FTP/SMB transfers or USB
synchronization.
Uploads use the existing authenticated HTTPS dashboard, with no FTP/SMB client
or additional port needed. Up to 100 files per batch, each at most 4 GiB minus
one byte (the FAT32 limit); select files rather than entire folders.

1. Drop the files and wait for the **Queued** results.
2. Finish all activity on THEA1200 and safely eject its USB drive.
3. In **USB management**, tick the safe-eject confirmation and click
   **Sync queue & reconnect**. If in Direct FTP mode, end Direct FTP first.
4. Open USB on THEA1200 again. Alternatively, queued files publish at the next boot.

Browser uploads always go to the separate incoming queue, even in Direct FTP
mode; they never mount or modify the USB image or automatically eject it.
An incomplete upload is kept outside the queue and discarded, and the next
upload cleans up abandoned private partials after a crash. A same-name
(case-insensitive) queued file is rejected rather than overwritten; existing
Amiga files remain protected by the normal publishing conflict rules. A
storage operation or update in progress may temporarily reject an upload.
If the connection drops, verify the queue before retrying. A browser's 100%
sent does not mean the file was queued: wait for the server confirmation.
Files are streamed in small chunks rather than held entirely in Pi memory.
The HTTPS gateway retains its authentication and private-subnet restrictions.

### DANGER: one-click force sync

The red **DANGER: Force sync & reconnect** button in **USB management**
disconnects USB, publishes the incoming queue and reconnects USB in a single
action, without requiring the safe-eject confirmation checkbox or a second
prompt. Use only after uploads and Amiga-side writes are finished; you are
responsible for ensuring the host has stopped accessing the drive. Abrupt
disconnection may lose cached writes or corrupt files/saves.

This shortcut uses the same normal publishing command, so controller locks,
FAT32 integrity checks and non-overwriting file copies remain enforced. If
verification fails, the drive stays disconnected. It is not available during
Direct FTP or recovery mode, or while another storage operation is running.
The normal **Sync queue & reconnect** button continues to require the
confirmation checkbox and is the recommended option.

### Live transfer status

The dashboard's **Transfers** section refreshes every five seconds without
reloading the page or clearing your confirmation checkbox. It shows incoming
files, current sizes, observed FTP/SMB writable handles and the most recent
files (up to 50 displayed from a bounded scan). During USB publishing it shows
the current file, processed bytes and file count, copy/verification/archive
phases, already-present files, and success or failure. A partially received file
is not necessarily safe to publish just because no writable handle is currently
observed. FTP/SMB do not reliably expose the sender's total upload size, so the
dashboard does not invent an upload percentage. The progress bar is for
synchronizing the completed queue onto USB.

Progress is stored in RAM, not repeatedly written to the SD card, and resets
at reboot. The page uses the existing authenticated HTTPS endpoint and a
read-only status request; no additional network listener is opened.

## Automatic application updates

New source builds enable the updater by default (`auto_update = true` in
`amigabridge.ini`); existing v1.2 cards require a one-time bootstrap. No HDMI,
reflash, or reboot is needed. From an SSH session on the configured Pi:

```sh
sudo apt-get update
sudo apt-get install -y --no-install-recommends git
git clone https://github.com/gmartijn/AmigaBridge.git
cd AmigaBridge
sudo bash scripts/enable-auto-update.sh
```

If you already cloned the project, use `git pull --ff-only` instead of cloning.
The dashboard includes the A1200-inspired wordmark, installed commit, last
check, **Check & install now**, and an automatic-updates toggle. The timer
checks at boot (about five minutes) and every six hours thereafter. It fetches
the fixed GitHub `main` branch over HTTPS, rejects non-fast-forward changes,
validates the allowlisted Python and systemd payloads, and rolls back application
files if installation fails. It never reformats or mounts the USB image, changes
the transfer queue, or restarts USB or Samba. An update is deferred if a USB
operation is running. The dashboard may briefly restart. The **Software updates** window independently
refreshes every two seconds and submits checks and timer changes without
reloading the desktop. It displays the current phase (checking, validating,
installing, restarting and the final outcome), installed/available commit,
and timer state. During a restart it retains the last status and retries the
read-only endpoint automatically; once the service returns, it renews the form
security token without clearing other controls. The normal five-second
transfer/status refresh is unchanged. No invented percentage is shown for
Git fetching or installation.

```sh
sudo systemctl start amigabridge-update.service
sudo journalctl -u amigabridge-update.service -n 50
sudo systemctl disable --now amigabridge-update.timer
```

**Trust model:** updates execute the repository's application code as root.
Only enable this if you trust the repository maintainers and protect the main
branch/account. HTTPS and Git object integrity are checked; commits are not
signature-verified. OS package upgrades and new dependencies still need manual
installation. If an update is interrupted, the next run attempts to restore the
previous application files before proceeding. A backup of your SD card remains
recommended.

To use your own authorized A1200 PNG (up to 256 KiB) instead of the default
unofficial wordmark, copy it to `/etc/amigabridge/a1200-logo.png` on the Pi.
No official third-party artwork is included.

## Optional legacy FTP

FTP is **disabled by default** because it sends passwords and data without
encryption. Enable it only on a trusted local Wi-Fi network; for safe file
transfer on other networks, use the existing SFTP (SSH) or SMB service.
After updating the application, finish all transfers and run from the latest
repository checkout:

```sh
sudo bash scripts/enable-ftp.sh
```

Choose a separate FTP password when prompted. The script installs vsftpd and
nftables, creates the non-shell user `amigaftp`, and starts a dedicated server
restricted to the private IPv4 Wi-Fi subnet. It does not expose the live USB
image or the Pi's root filesystem.

| FTP setting | Value |
| --- | --- |
| Host | Pi's local IPv4 address (or `amigabridge.local` if supported) |
| Protocol | FTP, plain (not SFTP or FTPS) |
| Port | 21 |
| Username | `amigaftp` |
| Password | The unique FTP password you selected |
| Upload directory | `/incoming` |
| Archive directory | `/sent` |
| Passive data ports | 50000–50009 |

Use a client such as FileZilla or a legacy FTP client. Upload to `/incoming`,
finish all transfers and safely eject THEA1200's USB drive, then select **Sync
queue & reconnect** in the dashboard. Both SMB and FTP writers are stopped
during publishing and restarted afterwards. A partial upload can be incomplete:
always wait for transfer success before syncing. FTP users can modify the transfer
shares; this is not a read-only account. Do not reuse your SSH/admin password or
forward any FTP ports on the router.

If you receive **421 Too many connections from your internet address**, close
other FTP sessions and limit the client's simultaneous transfers to two (for
example, in FileZilla's transfer settings). Earlier builds allowed only two
connections per IP, including directory browsing. Updated builds allow six per
IP and eight in total. Apply the application update, finish any active transfers,
then run `sudo systemctl restart amigabridge-ftp.service` to load the new settings.
The restart only affects FTP, not USB storage or Samba.

If Wi-Fi IP changes, restart the service to recalculate its local listener and
firewall scope. The service fails closed when there is no private Wi-Fi IPv4
subnet or its firewall rule cannot be installed.

```sh
sudo systemctl restart amigabridge-ftp.service
sudo journalctl -u amigabridge-ftp.service -n 50
sudo systemctl disable --now amigabridge-ftp.service
sudo passwd -l amigaftp
```

The last two commands disable FTP and lock its account. The dedicated nftables
table can also be removed with `sudo nft delete table inet amigabridge_ftp` after
stopping FTP; never flush the entire firewall.

## Browse files and mount the USB drive over SMB

- Open the dashboard's **Files** window to navigate folders on **Incoming SMB**.
  The incoming share is always the separate staging area: mount
  `\\amigabridge\incoming` in Windows Explorer, or
  `smb://amigabridge.local/incoming` on macOS/Linux. Use the existing
  Samba user `amiga` and your configured password. Substitute the current
  Wi-Fi IP shown in the dashboard if hostname resolution fails.
- To browse the actual FAT32 drive, finish all transfers and safely eject
  USB from THEA1200 first. Tick the confirmation in USB management and select
  **Mount USB for web & SMB (manual)**. Wait until Direct USB is active.
  Select **Direct USB** in Files, or mount `\\amigabridge\usb`
  (macOS/Linux: `smb://amigabridge.local/usb`). The direct SMB share is
  created on first use and accepts connections only during this manual mode.
- The web file browser lists folders and file sizes; use your SMB file manager
  to copy, rename or delete files. Direct USB changes the actual USB image
  without a queue copy. FTP continues to use the incoming queue.
- Finish all writes and close/unmount the direct SMB share from every client,
  then select **End direct access & reconnect USB** in the dashboard. Samba
  connections may briefly drop as services restart. There is deliberately no
  idle auto-return in this mode: THEA1200 and Linux must never own the same
  writable FAT32 image at the same time. A failed filesystem check leaves USB
  disconnected for recovery.
- Manual Direct FTP also permits web browsing of the mounted USB image; the
  direct SMB share is not enabled in FTP mode, and web browsing is disabled
  in automatic-return FTP mode.

## Direct FTP mode (exclusive access, no queue copy)

Normal FTP uploads to `/incoming` and later publishes the queue to USB with
conflict protection. **Direct FTP** is an optional faster alternative: files
uploaded to `/usb` are written directly to the existing FAT32 image, bypassing
the incoming/sent queue. Do not copy to the incoming folder if you want to
bypass synchronization.

A writable USB FAT32 filesystem must never be mounted by Linux and used by
THEA1200 at the same time. Therefore Direct FTP *logically disconnects* USB
while the Pi owns the image. No cable needs to be unplugged.

1. Enable the optional FTP service if not already configured.
2. Finish all network transfers, safely eject USB in THEA1200, and tick the
   confirmation checkbox on the dashboard.
3. Select **Direct FTP (auto return)** or **Direct FTP (manual return)**. Wait until the dashboard reports Direct
   FTP active; the Pi detaches USB, checks the FAT32 filesystem and mounts it
   under an isolated, root-owned FTP jail.
4. Reconnect your FTP client with the same host, port 21, user and password.
   Open **`/usb`** and upload files directly. The dashboard shows observed
   open FTP files and their current sizes.
5. Finish all transfers and close the FTP client. In auto-return mode, wait
   for the dashboard countdown; in manual mode, tick the confirmation box
   and select **End direct access & reconnect USB**. The Pi stops FTP, flushes
   and unmounts the image, checks it, reconnects USB and restores the normal
   incoming/sent FTP share. Reconnect your FTP client if needed.

### Automatic USB return

The auto-return option watches the dedicated FTP firewall traffic counter,
FTP control/data sockets, service worker processes and open files on the
direct mount. After **60 seconds with no incoming FTP traffic**, and only
when no active FTP client or transfer remains, it blocks new connections
briefly, checks for a racing client again, then safely flushes, unmounts and
checks the FAT32 image before reconnecting the USB drive. A new transfer
or network packet resets the timer. The GUI displays the countdown and
whether a transfer or connected client is keeping the disk in Direct FTP mode.

There is a two-minute initial grace period to open the first FTP connection.
An idle FTP control connection can delay return: close your FTP client when
finished (its keep-alive commands count as traffic). Idle control sessions in
auto-return mode time out after 60 seconds; slow or stalled data transfers
are not interrupted by the watcher. If the watcher cannot verify traffic,
clients, or filesystem safety, it leaves USB disconnected and reports the
problem. Automatic return can be bypassed by choosing manual-return mode
or by explicitly ending Direct FTP once all transfers finish.

**Direct FTP can overwrite and delete existing Amiga files and saves.**
Unlike queued publishing, it does not rename conflicting files or archive
uploads to `/sent`. Keep backups. SMB continues to use the staging queue.
Only one side can access the writable FAT32 image at a time; the controller
blocks publish/connect while the direct-mode ownership marker or mount exists.
If Direct FTP is active, finish transfers and end it before removing power.

Advanced/manual equivalent (run only after safely ejecting the USB drive and
finishing transfers):

```sh
sudo amigabridge direct-start          # automatic return
# Or: sudo amigabridge direct-start-manual
sudo amigabridge status
# Reconnect your FTP client and upload directly to /usb.
# Finish all transfers and disconnect the FTP client.
sudo amigabridge direct-end
```

On a normal shutdown the direct filesystem is unmounted and checked. If power
was interrupted while Direct FTP was active, the persistent ownership marker
prevents an unsafe attachment. At boot AmigaBridge checks the unmounted
filesystem before returning to ordinary USB mode. If the check or unmount fails,
USB stays disconnected; the dashboard reports recovery required. Do not remove
the marker, forcibly mount the disk, or format the image. Back up the image
before investigating any FAT32 errors. Existing installations can obtain both
features through the application updater; no new SD image is required.

### Recovering from a queued USB FAT32 check failure

If normal **Sync queue & reconnect**, **Force sync & reconnect**, or boot
sync reports `FAT32 check failed`, USB remains disconnected and queued
files are retained. The `publish-incomplete` marker intentionally prevents
reattachment. Do not delete it or reformat the image.

Finish all transfers, keep USB disconnected and power connected, and update
AmigaBridge using **Check & install now**. In the **USB management** window,
the **FAT32 recovery** section appears when the queued image is marked
incomplete. Confirm that transfers are finished and USB is disconnected,
then click **Repair FAT32 (with backup)**. If you have a separate backup
and explicitly accept the risk of permanent file loss, tick the additional
risk checkbox and click **DANGER: Repair without backup**.
Both actions use the same offline controller checks and verified sync;
the Transfers window reports progress without further page reloads.
The controls are unavailable while the image is exported/mounted,
another operation is running, or Direct FTP is active.

Alternatively, connect by SSH and run:

```sh
sudo amigabridge status
sudo amigabridge repair
```

The command is available only for an offline queued-mode image with the
publish-incomplete marker. It creates a separate sparse pre-repair backup
under `/var/lib/amigabridge/fat32-recovery-*/amiga.img`, flushes it to disk,
repairs the FAT32 metadata, then retries normal sync. The original controller
lock is held throughout. The incoming queue is only archived after fresh
read-only checks pass, and the USB drive is reconnected only after verified
sync. The backup and repair can take considerable time on a Pi Zero W; the
Transfers window reports the current phase. Copy the backup to another
device when possible.

If basic repair succeeds but sync fails (for example, because of insufficient
space), resolve the reported problem before retrying normal sync. If the
FAT32 check still fails, preserve the backup and leave USB disconnected.
Repair can change or truncate damaged files; no repair can guarantee recovery
of unsaved host-side writes. If you have a separate backup and explicitly
accept the risk, the opt-in shortcut is `sudo amigabridge repair --skip-backup`.
It skips the new backup, not the integrity verification.

### Recovering from a Direct FTP FAT32 check failure

A message such as `Leaving filesystem unchanged` means the read-only check
(`fsck.vfat -n`) detected inconsistencies but did not repair them. Dirty-bit
and boot-sector warnings alone may be minor, but differing FAT copies or
orphaned clusters need investigation. Do not ignore the non-zero check result
or manually remove the Direct FTP marker.

Finish all transfers and close the FTP client. Ensure THEA1200 is safely
ejected and USB is disconnected. After updating AmigaBridge and attempting
`sudo amigabridge direct-end` (which must have unmounted the image), run:

```sh
sudo amigabridge status
sudo amigabridge direct-repair
```

This **explicit CLI-only recovery** works only with an offline image and the
Direct FTP recovery marker. It creates a separate sparse backup under
`/var/lib/amigabridge/fat32-recovery-*/amiga.img`, flushes it to disk, and
then runs the dosfstools automatic repair and verification pass. Repair can
salvage orphaned chains into recovery files, alter metadata or truncate
damaged files. The backup preserves the pre-repair image. No USB attachment
is allowed until a fresh read-only FAT check succeeds; ordinary FTP is then
restored. If the check still fails, the backup remains and USB stays
disconnected. Never force a connection. A backup on the same SD card does
not protect against SD failure; copy it to another device when possible.

Allow several minutes (potentially much longer on a Pi Zero W). Keep power
connected and ensure sufficient free SD space. If the backup fails, no
repair is attempted. If there is insufficient space, arrange an offline
backup to external storage and manual recovery instead. If you already have a backup of the image, or accept the risk of losing
damaged files, you can explicitly skip the new backup to save time:

```sh
sudo amigabridge direct-repair --skip-backup
```

This opt-in shortcut does not create a new repair copy. The same offline
ownership checks, FAT32 repair, fresh read-only verification and USB
interlock still apply. The normal command continues to back up first.
Never interrupt an active filesystem repair or force USB online.
Automatic return continues to use read-only verification and never runs
repair automatically.

## Troubleshooting

The original Raspberry Pi Zero W Rev 1.1 is the intended target. You can test AmigaBridge using a PC as the USB host instead of THEA1200. Wi-Fi reachability confirms that the Pi has booted; it does **not** mean the virtual USB disk is ready yet.

### 1. Check power, cable and first-boot configuration

- Use the Pi's micro-USB port marked **USB**, not **PWR IN**, with a known-good data-capable USB cable. A charge-only cable can power the Pi without allowing USB enumeration. Do not connect a second power source using an ordinary USB connection that permits backfeeding.
- The Zero W's green activity LED can remain on when idle; a steady LED alone does not establish a boot failure.
- Before first boot, edit `amigabridge.ini` on the visible FAT boot partition. Use your 2.4 GHz WPA2 Wi-Fi SSID/password, an admin password of at least 12 characters, the correct country and an appropriate virtual disk size.
- A 64 GB card is recommended for the default `usb_size_gib = 24`; use `usb_size_gib = 10` for a 32 GB card. First-boot provisioning checks for the expanded root partition and space for the disk, transfer queue and OS.
- First boot requires Internet access for the package installation. Allow 10–30 minutes or longer, particularly on the original single-core Zero W. The Pi may reboot during initial expansion. Do not interrupt an active installation.

### 2. Check network connectivity

Look for `amigabridge` in your router's connected devices. From Windows PowerShell or a terminal:

```sh
ping amigabridge.local
ssh amiga@amigabridge.local
```

If hostname resolution fails, use the IP address assigned by your router. Log in using the admin password you selected in the configuration. If SSH is unavailable after allowing first boot to finish, shut down safely if possible, remove the SD card only when powered off, and inspect `amigabridge-status.txt` on bootfs. If the file is absent, setup may not have started; check the SD card, flash verification and power supply. If the original INI remains, provisioning has not completed; correct any reported configuration issue before retrying.

### 3. Check provisioning and virtual disk creation

Once connected through SSH, run:

```sh
sudo amigabridge status
sudo cat /boot/firmware/amigabridge-status.txt
sudo systemctl status amigabridge-setup --no-pager
sudo journalctl -u amigabridge-setup -b --no-pager -n 60
sudo ls -lh /var/lib/amigabridge/
df -h /
```

For example, the following status indicates that the Pi is running, but initial provisioning has not yet created the virtual USB image:

```text
USB: disconnected
Image: not created
Queued files: 0
SD free: 51.9 GiB
```

If the boot status says `Wi-Fi connected. Installing Samba packages (Internet required; several minutes).` (v1.1), or the equivalent Samba/HTTPS message in v1.2, package installation is in progress or stopped at that stage. Check the service and follow the live log:

```sh
sudo journalctl -u amigabridge-setup -f
```

Press Ctrl+C to exit the log viewer; this does not stop installation. If package downloads or installation are progressing, wait. If they fail, check Internet/DNS connectivity, the reported package error and available space. Do not restart the setup while package installation is still running. Once the error is resolved, retry a failed setup:

```sh
sudo systemctl restart amigabridge-setup
```

A successful first boot creates the FAT32 image at `/var/lib/amigabridge/amiga.img`, attaches the writable USB gadget, enables the SMB shares and records a `READY` status. Typical controller status is `USB: connected (writable)` and `Image: ready`. A connected status here means the gadget is bound to the Pi's device controller; it does not by itself prove the host has enumerated it.

### 4. Diagnose USB enumeration

If the image is ready but the PC or THEA1200 does not see a drive, run:

```sh
ls -l /sys/class/udc/
cat /sys/class/udc/*/state
sudo dmesg | grep -Ei 'dwc2|gadget|mass_storage|udc|configfs'
sudo journalctl -u amigabridge-usb -b --no-pager -n 60
```

| UDC state or result | Interpretation |
| --- | --- |
| `configured` | Host USB enumeration reached the configured state. Check whether the host has recognized the storage and its FAT32 partition. |
| `not-attached` | The controller does not report an attached USB host. Check the data cable and USB port. |
| `addressed` | Host enumeration has progressed but is not yet configured. Check host and kernel logs. |
| Empty UDC directory | No USB device controller is registered. Check the Pi model, boot overlay and kernel logs. |

The expected peripheral-mode overlay in `/boot/firmware/config.txt` is `dtoverlay=dwc2,dr_mode=peripheral`. Do not add a competing USB gadget driver.

If the image is ready, not marked incomplete, and the gadget is disconnected, try:

```sh
sudo amigabridge connect
```

On Windows, open **Device Manager** to check for USB mass storage or an unknown USB device, then open Disk Management (Win+R, `diskmgmt.msc`). Look for a disk named **AMIGABRIDGE** or a FAT32 volume without a drive letter. Never initialize or format the virtual disk as a troubleshooting step.

### 5. USB and FTP both unavailable after reboot

USB boot synchronization is ordered **before** Samba and the optional FTP
server, and the application updater waits for boot synchronization to finish.
A pending network service may be normal while the Pi Zero W is copying queued
files. The dashboard and SSH remain independent of boot synchronization.

If both USB and FTP are unavailable, collect the current service states and
the boot journal:

```sh
sudo amigabridge status
sudo systemctl status amigabridge-usb.service amigabridge-ftp.service --no-pager -l
sudo systemctl list-jobs
sudo journalctl -b -u amigabridge-usb.service -u amigabridge-ftp.service --no-pager -n 100
ls -l /sys/class/udc/
```

Look for `Checking incoming transfer queue`, `Checking virtual FAT32 drive`,
`Publishing queued files`, and `USB connected (writable)`. Do not interrupt
a running sync or remove power. Earlier builds could have boot-time ordering
problems when the sync service itself attempted to restart a network writer.
Get the latest application using the updater after any active synchronization
has completed:

```sh
sudo systemctl start amigabridge-update.service
sudo systemctl daemon-reload
```

If the boot job has finished and the controller reports `Image: ready` and
`USB: disconnected`, run `sudo amigabridge connect` to reattach the existing
drive without recopying files. Then, if FTP is already configured, run
`sudo systemctl start amigabridge-ftp.service`. To confirm the service is
listening, run `sudo ss -ltnp | grep ':21 '`.

If the image is incomplete or the journal reports a FAT32 check failure,
do **not** force a connection, format the drive, or remove the incomplete
marker. Back up the image before investigating the filesystem. If the journal
shows a USB operation is still running or an update was deferred, wait for
the operation to finish; do not kill the sync process or forcibly delete
its lock file.

### 6. Preserve existing data

If the controller reports an incomplete image or FAT32 check failure, preserve the original disk image and back it up before any repair. Never mount or repair the image while the USB gadget is connected. Finish any writes, safely eject from the host, then shut down using `sudo amigabridge shutdown` before removing power. Back up files and Amiga saves before reflashing.

When reporting a problem, include the Pi model, image version, SD card capacity, boot status, controller status, service logs and USB controller state. Redact Wi-Fi/admin passwords, other credentials and any sensitive network details. Do not share the populated `amigabridge.ini`.

## v1.2 release

The [v1.2 release](https://github.com/gmartijn/AmigaBridge/releases/tag/v1.2)
is intended to contain `AmigaBridge_v1.2.img.xz` and its SHA-256 checksum.
The release workflow builds from the merged source, runs the test suite,
verifies the upstream image and inserted payload, and publishes only a
successfully validated image. Existing configured cards can use the
application updater instead of reflashing.

## Build an SD card image

On a Linux host with at least 8 GB of free storage, install the standard build dependencies (Debian/Ubuntu):

```sh
sudo apt install curl xz-utils e2fsprogs mtools python3
./scripts/build-image.sh
```

This downloads the pinned official Raspberry Pi OS Bookworm Lite ARMHF image, verifies its SHA-256, adds the project payload and boot configuration, checks the ext4 filesystem and produces a compressed SD image in `dist/`. No root access is needed for the build itself.

A previously downloaded official image may be supplied using `BASE_IMAGE=/path/to/official.img.xz`. Use `--raw` to skip compression. Fresh builds are functionally equivalent, not guaranteed byte-identical to the original v1.1 artifact, because file timestamps and compression may differ. The [checksum](AmigaBridge_v1.1.img.xz.sha256) refers to the original delivered v1.1 image, not a reconstruction. The binary image is intentionally excluded from Git history.

### Build on Windows 10/11

The [PowerShell wrapper](scripts/build-image-windows.ps1) uses Ubuntu or Debian in WSL 2 to run the same verified Linux builder; it does not require a separate native ext4 implementation, Raspberry Pi, SD card or HDMI cable during the build.

If WSL is not already installed, run this once in an Administrator PowerShell (see [Microsoft's WSL installation guide](https://learn.microsoft.com/windows/wsl/install)):

```powershell
wsl --install -d Ubuntu
```

Reboot if prompted, launch Ubuntu once and create its Linux user/password. Check your distribution name with `wsl --list --verbose`. Make sure you have at least 8 GiB free in WSL and sufficient Windows disk space for the WSL virtual disk and final image (10–12 GB or more recommended).

From the repository's root in PowerShell, run:

```powershell
.\scripts\build-image-windows.ps1 -InstallDependencies
```

This installs the required packages inside WSL (sudo may request your WSL password), downloads the pinned Raspberry Pi OS base, checks its SHA-256, builds in WSL's Linux filesystem, verifies the image and copies the output back to the Windows `dist` folder. The PowerShell script also checks the copied artifact using `Get-FileHash`.

After the dependencies are installed, simply run `.\scripts\build-image-windows.ps1`. Optional parameters:

| Parameter | Effect |
| --- | --- |
| `-Distribution Ubuntu-24.04` | Use a particular installed Debian/Ubuntu WSL distribution instead of the default `Ubuntu`. |
| `-InstallDependencies` | Install or repair the Linux build prerequisites. |
| `-Raw` | Produce an uncompressed `.img` instead of `.img.xz`. |
| `-BaseImage "C:\Downloads\official.img.xz"` | Use a previously downloaded **pinned official Raspberry Pi OS** base image (its checksum must match; not a previous AmigaBridge release). |

The default output is `dist\AmigaBridge_v1.2.img.xz` plus `dist\AmigaBridge_v1.2.img.xz.sha256`. Select the image via **Use custom** in Raspberry Pi Imager, then follow the headless configuration steps above. The wrapper only builds files; it never flashes or modifies a physical SD card. If PowerShell blocks the script, inspect it and follow your Windows execution-policy requirements rather than changing system-wide settings.

## Development and validation

```sh
python3 -m unittest discover -s tests -v
bash -n scripts/build-image.sh scripts/enable-lan-web.sh scripts/build-image-wsl.sh scripts/enable-lan-ip.sh
```

The tests cover file transfer, collision preservation, identical-file handling and retry behavior using temporary directories, plus TLS certificate and LAN gateway configuration tests. The project is experimental: boot, USB enumeration, write compatibility and host-port power are still unverified on physical THEA1200 / Pi hardware.

**Always safely eject and shut down before removing power.** The writable image contains Amiga-side changes and must be backed up before filesystem repair or reflashing. If FAT32 verification fails, the drive is kept disconnected rather than automatically reformatted.

## Support this project

If AmigaBridge makes your THEA1200 experience a little easier, voluntary donations are appreciated and help support further development and hardware testing.

[Donate via PayPal](https://www.paypal.com/cgi-bin/webscr?cmd=_donations&business=gmartijn%40yahoo.com&item_name=AmigaBridge&currency_code=EUR) — `gmartijn@yahoo.com`

Thank you for supporting AmigaBridge!

This project is independent of Retro Games Ltd and Raspberry Pi Ltd.
