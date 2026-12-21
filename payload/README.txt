AMIGABRIDGE v1.2 – HEADLESS SETUP, WRITABLE USB
For Raspberry Pi Zero W or Zero 2 W and THEA1200

BUILD: Raspberry Pi OS Bookworm Lite 32-bit, official 2026-12-18 release.
Custom experimental image; not a Retro Games or Raspberry Pi product.
Source image SHA256: d871a558effbe213200fa4b65d393657768c30a77e363a83033391d76f31de96

INSTALL
1. Download AmigaBridge_v1.2.img.xz and use Raspberry Pi Imager:
   Choose Device > Raspberry Pi Zero W; OS > Use custom > select the file
   (decompress .xz first if your flashing app does not support it). Skip
   Imager's OS customisation; this image uses its own configuration.
   Select your 64 GB microSD carefully. Flashing erases the entire card.
2. Remove and reinsert the microSD into your PC. Open bootfs and edit
   amigabridge.ini using a plain-text editor. Enter your own 2.4 GHz WPA2
   Wi-Fi SSID/password and a strong admin password (at least 12 chars).
   Save EXACTLY as amigabridge.ini (not .ini.txt). Country NL by default.
   Choose usb_size_gib=24 for 64 GB, 10 for 32 GB. Do not send credentials
   to anyone. The file is deleted after successful provisioning, but deleted
   FAT files may be recoverable; keep the card secure.
3. Insert the card into the Pi; connect a USB-A to micro-USB DATA cable from
   THEA1200 to the Pi port marked USB, not PWR IN. Do not attach a second
   power source with an ordinary cable. THEA1200's available USB power is
   not verified; if the Pi reboots, loses Wi-Fi or disconnects repeatedly,
   use an appropriate powered hub or isolated external power arrangement.
4. Switch on THEA1200. First boot expands the SD; it may reboot. Allow 10-30
   minutes or more on Zero W and Internet access for the automatic Samba and HTTPS gateway
   installation. Do not interrupt power. The virtual writable USB appears
   when installation finishes.
5. On the same LAN, open Windows Explorer: \\amigabridge\incoming
   If name resolution fails try \\amigabridge.local\incoming or use the IP
   given by your router. Mac Finder > Go > Connect to Server:
   smb://amigabridge.local/incoming. Username amiga, your admin password.
   SSH: ssh amiga@amigabridge.local (or the Pi's IP).
6. Copy files to incoming. At every Pi boot, it checks the virtual FAT32
   disk and transfers queued files before presenting it to THEA1200.
   To sync without rebooting, finish all SMB file transfers, safely eject
   the USB drive on THEA1200 (exit any running game using it) and run:
     sudo amigabridge publish
   Samba is temporarily stopped during transfer. If the destination already
   contains a different file of the same name, a new .pc-HASH filename is
   used; existing Amiga files are never overwritten or deleted. Identical
   files are not recopied. Successfully transferred files move to:
     \\amigabridge\sent
   You can delete sent archive files when you no longer need them.
   The incoming share is a transfer queue, NOT a live view of Amiga saves.
   No reverse sync: files created by THEA1200 remain on the virtual disk.
   Do not use Workbench's live System/Work drives on this virtual USB.

WEB MANAGEMENT (direct HTTPS, no SSH tunnel required)
From the same private IPv4 Wi-Fi subnet, open:
  https://amigabridge.local:8443/ or https://<PI-LAN-IP>:8443/
  sudo amigabridge-webctl urls   (prints the current IP URL on the Pi)
Username: amiga. Password: web_password, or admin_password if left empty.
First, obtain the unique device CA certificate using the safely removed SD
card or trusted SSH/SCP: /boot/firmware/AmigaBridge-LAN-CA.crt
Verify its SHA-256 fingerprint over trusted SSH:
  sudo amigabridge-webctl fingerprint
Import the verified CA into your browser/OS trusted certificate store.
Do not bypass TLS warnings. The certificate covers the approved hostname
and assigned private IPv4 Wi-Fi address(es). If the IP changes, restarting
the gateway issues a new CA and certificate; verify and trust the new CA,
removing the old one from the client trust store. Reserve the Pi's address
in your router's DHCP settings to keep its URL and CA stable.
Older v1.2 images may return HTTP 421 for IP URLs; run the latest source's
scripts/enable-lan-ip.sh over SSH using sudo. No reflashing is needed.
The dashboard lets you sync, disconnect/connect, view status, shut down.
Nginx authenticates HTTPS requests and allows only the private Wi-Fi subnet.
Do not expose the dashboard, SMB or SSH on the public Internet.
If your network changes, reboot or restart amigabridge-web-lan.service.
To recover via the original SSH tunnel, keep this terminal open:
  ssh -L 8080:127.0.0.1:8080 amiga@amigabridge.local
and open http://localhost:8080/ on your computer.

COMMANDS (over SSH):
  sudo amigabridge status
  sudo amigabridge publish
  sudo amigabridge disconnect
  sudo amigabridge connect
  sudo amigabridge shutdown
  sudo journalctl -u amigabridge-setup -b --no-pager
  sudo journalctl -u amigabridge-usb -b --no-pager
  sudo systemctl restart amigabridge-setup
When finished, safely eject from THEA1200 and use the shutdown command.
Wait until Pi activity stops before turning off THEA1200. Unexpected power
loss risks corrupting the OS, queue and writable FAT32 image. This version
uses ext4 journaling and a dirty marker, not a read-only OS.
If FAT32 check fails, the drive stays disconnected; the original image
at /var/lib/amigabridge/amiga.img is preserved. Back it up before using FAT
repair tools. Do not reflash until you have backed up Amiga-side saves and
PC files. Never mount this image while the USB gadget is connected.
If a transfer is interrupted, the next startup retries if the filesystem
passes its check; no existing image will be reformatted automatically.
FAT32 cannot store files >=4 GiB or certain filenames. Empty/invalid queues
or conflicts may require manual intervention; see the service logs.
If the USB drive never appears, restart the THEA1200 after first setup.
Actual USB enumeration, boot, writable Amiga compatibility and power
sufficiency have not been validated on physical hardware.

TROUBLESHOOTING
If SSH is unavailable after 30 min, safely power down if possible, then
reinsert the SD card into the PC and read amigabridge-status.txt in bootfs.
Check Wi-Fi configuration and network access. The setup retries automatically.
If setup hasn't completed the original ini remains; correct it and reboot.
If the ini was deleted and you need to change Wi-Fi later, use SSH/nmcli
or reflash (which erases files; back up the share and USB image first).
If Windows says drive must be formatted after flashing, CANCEL; Windows
does not understand the Linux partition. Edit only the FAT bootfs partition.


OPTIONAL APPLICATION UPDATES AND LEGACY FTP
------------------------------------------
See the repository README for installing the updater on older cards.
New source builds check GitHub main after boot and every six hours.
Disable automatic updates with auto_update = false before first boot
or via the authenticated dashboard. Updates install code as root;
enable only if you trust the repository maintainers.
Optional legacy FTP requires the separate scripts/enable-ftp.sh
installer from the latest checkout. It is disabled by default, uses
a unique amigaftp account and port 21, and writes to /incoming.
Plain FTP is unencrypted; use only a trusted LAN. Finish transfers
and safely eject USB before syncing. Do not forward FTP ports.


LIVE TRANSFER STATUS AND DIRECT FTP
----------------------------------
The dashboard refreshes transfer status every five seconds, showing
queued files, current sizes, observable open write handles, and
progress during queue-to-USB synchronization.
Optional Direct FTP disconnects THEA1200 USB while the Pi mounts the
actual FAT32 drive under /usb in the FTP client. Select Direct FTP (auto return) or (manual return) only after safely
ejecting the USB drive and finishing transfers.
Direct uploads bypass the queue, can overwrite/delete Amiga saves, and
are not archived. Finish transfers and select End Direct FTP & reconnect
USB before using THEA1200 again. In auto-return mode, the Pi reconnects
after 60 seconds with no FTP traffic or active clients. Close your FTP
client when finished. Initial grace is two minutes. Never attempt simultaneous writable
access. See the repository README for recovery after interrupted power.
