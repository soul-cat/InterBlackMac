# InterBlackMac

Multi-model OpenCore EFI collection for Intel Hackintosh systems, currently including:

| Machine | Target macOS | EFI path |
|---|---:|---|
| Desktop — MSI B760 / i5-12400F / RX 6600 XT | macOS 15 Sequoia | [`desktop/macOS-15/EFI`](desktop/macOS-15/EFI) |
| Desktop — MSI B760 / i5-12400F / RX 6600 XT | macOS 26 Tahoe | [`desktop/macOS-26/EFI`](desktop/macOS-26/EFI) |
| Samsung Galaxy Book Flex 930QCG / NP930QCG | macOS 26 Tahoe | [`930QCG/EFI`](930QCG/EFI) |

The repository is intended as a public, extensible reference for multiple machines. Each machine keeps its own EFI, ACPI, USB mapping, SMBIOS, kexts and boot arguments.

## Important privacy notice

All published `config.plist` files have had their real machine identity fields cleared:

```text
SystemSerialNumber = ""
MLB                = ""
SystemUUID         = ""
ROM                = ""
```

You MUST generate your own SMBIOS identity before using any EFI. Never reuse the original machine's serial, MLB, UUID or ROM. The original raw backups are not included in this repository history.

## Desktop configuration

Shared hardware:

- Intel Core i5-12400F, 6 cores / 12 threads
- MSI B760 DDR4 motherboard
- AMD Radeon RX 6600 XT, 8 GB
- Realtek RTL8125 Ethernet
- Broadcom BCM43xx Wi-Fi + Bluetooth
- ALC897 audio
- WD SN580 NVMe

Two separate EFI configurations are provided because the macOS versions need different driver sets:

- `desktop/macOS-15/EFI` — macOS 15 Sequoia EFI, including the older Broadcom/Wi-Fi and legacy audio configuration.
- `desktop/macOS-26/EFI` — macOS 26 Tahoe EFI with Darwin-version-isolated Broadcom and HDA drivers (`SimpleBCM`, `SimpleHDA` and related kexts).

Do not mix the desktop EFI with the 930QCG EFI. The desktop uses `MacPro7,1`; the 930QCG uses `MacBookPro16,2`.

## 930QCG configuration

- Samsung Galaxy Book Flex 930QCG / NP930QCG
- Intel Core i5-1035G4, 4 cores / 8 threads
- Intel Iris Plus Graphics
- Intel CNVi Wi-Fi + Intel Bluetooth
- VoodooI2C / VoodooPS2 input
- ACPI battery, LID, ALS, FN keys and USB mapping are machine-specific
- `ForbiddenItlwm`, `BTLEAdvFixup`, `IntelBluetoothFirmware` and related kexts are experimental; verify against your exact macOS build

## Usage

1. Back up your current EFI first.
2. Choose only the folder matching your machine and macOS version.
3. Generate new SMBIOS values for your machine.
4. Review `boot-args`, SIP (`csr-active-config`) and kext versions.
5. Test from a USB EFI before replacing the internal EFI.
6. Do not use a desktop EFI on a laptop or a laptop EFI on a desktop.

## Validation

`validation.txt` records the OpenCore `ocvalidate` results where available. `plutil` and sanitization checks were also run before publication.

## Repository structure

```text
InterBlackMac/
├── desktop/
│   ├── macOS-15/EFI/
│   └── macOS-26/EFI/
├── 930QCG/EFI/
├── docs/
├── tools/
├── README.md
├── SECURITY.md
└── SHA256SUMS.txt
```

## Upstream software

This repository includes OpenCore and third-party kexts. Each component remains under its upstream license. See the upstream OpenCore, Lilu, VirtualSMC, WhateverGreen, AppleALC, VoodooI2C, VoodooPS2, IntelBluetooth, ForbiddenItlwm and related project pages for source and license details.

Only use these files for compatible hardware research and personal testing. macOS installation and EFI modification carry risk of data loss.
