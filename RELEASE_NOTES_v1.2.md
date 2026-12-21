## AmigaBridge v1.2

Headless, writable USB storage for THEA1200 using a Raspberry Pi Zero W or Zero 2 W.

- Authenticated HTTPS dashboard on the local IP or hostname.
- A1200-inspired dashboard branding and automatic application updates.
- Separate Samba and optional legacy FTP upload shares, boot-time publishing and conflict-safe file archiving.
- Live incoming transfer status and queue-to-USB copy, verification and archive progress.
- Optional exclusive Direct FTP mode uploads directly into the FAT32 image at /usb without a queue copy.
- Automatic return to writable USB after 60 seconds without FTP traffic and with no active clients/transfers; manual return is also available.
- USB-first boot ordering and more detailed recovery diagnostics.
- Linux and Windows/WSL image builders.

**Installation:** verify the SHA-256 checksum, flash the compressed image using Raspberry Pi Imager's custom image option, and edit `amigabridge.ini` on the visible boot partition. Follow the README and use a trusted Wi-Fi network. Existing v1.2 users can bootstrap application updates without reflashing.

**Safety:** Direct FTP and USB share exclusive ownership of the same FAT32 image. Safely eject before switching modes. Direct FTP can overwrite or delete Amiga saves. Plain FTP is opt-in and unencrypted; never expose it to the Internet. Back up your files before upgrading. The build and tests are automated; these latest changes have not been independently hardware-tested on a Pi Zero W.
