# Bill of materials — AmigaBridge v1.2

The minimal design uses one USB cable for both data and power. The target board is the **original Raspberry Pi Zero W or Zero WH**, which has built-in 2.4 GHz Wi-Fi and USB peripheral mode. A plain Pi Zero without Wi-Fi is not suitable for this exact configuration.

## Required

| Qty | Component | Specification / purchasing notes |
| ---: | --- | --- |
| 1 | Raspberry Pi Zero W | Original model, 512 MB RAM, built-in Wi-Fi; Zero WH or Zero 2 W also supported by the 32-bit image. |
| 1 | microSD card | 64 GB recommended, genuine quality card; high-endurance preferred. 32 GB works with a smaller virtual drive (e.g. 10 GiB). |
| 1 | Pi Zero enclosure | Case specifically compatible with the original Pi Zero family; GPIO headers and cooling fan are not required. |
| 1 | USB-A male to Micro-USB-B male cable | A short, good-quality **power and data** cable, not a charge-only cable or a USB-A-to-micro-USB OTG host adapter. |

The case is recommended for protection, but is not electrically required.

## Existing equipment / prerequisites

- Retro Games THEA1200 with a free USB port and an adequate manufacturer-compatible power supply.
- A PC with a microSD reader, Raspberry Pi Imager and SSH client.
- 2.4 GHz Wi-Fi network; internet access for the first-boot Samba and HTTPS software installation.
- No HDMI cable, monitor, keyboard, soldering, external drive or GPIO header is required.

## Optional

| Qty | Component | When needed |
| ---: | --- | --- |
| 1 | USB voltage/current meter with data pass-through | Validate host USB voltage and current draw during power-up and file transfers. |
| 1 | Compatible externally powered USB hub | If THEA1200's USB power budget is insufficient; verify that its downstream port supports the required data and power. |
| 1 | 5.1 V micro-USB power supply and a suitable power-isolated USB data connection | Alternative to bus power only if necessary. Do not connect separate power sources via an ordinary USB connection that permits backfeeding. |

## Wiring

```text
PC / home network
        |
     Wi-Fi
        |
Raspberry Pi Zero W  (microSD + case)
        | USB port, NOT PWR IN
        | USB-A to Micro-USB-B power + data cable
        |
THEA1200 USB host port
```

**Important:** USB bus power is a design assumption, not a tested hardware guarantee. THEA1200's per-port current capacity has not been verified. Watch for instability, resets, low-voltage indications and failed transfers. Safely eject the virtual drive and shut down the Pi before turning off the console.

At the default 24 GiB virtual size, retain adequate SD space for Raspberry Pi OS, incoming files, the writable image and sent-file archives. Remove unneeded files from the sent archive after backing them up. Prices are intentionally omitted because they vary by seller and availability.
