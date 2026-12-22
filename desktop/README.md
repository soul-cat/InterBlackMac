# Desktop EFI — macOS 15 / macOS 26

This desktop folder contains reference EFI packages for the desktop Hackintosh:

- `macOS-15/EFI` — original macOS 15 Sequoia EFI backup, including the pre-Tahoe Broadcom/Wi-Fi and legacy kext configuration.
- `macOS-26/EFI` — final Dual-R4 EFI for macOS 26 Tahoe, with Darwin-version-isolated Broadcom and HDA drivers.

The original dual-boot archive also contains a second `EFI13/` copy from the backup package. Do not mix the desktop `MacPro7,1` SMBIOS, USBMap, CPUFriend data or Broadcom kexts with the 930QCG notebook EFI.

All public copies have their real SMBIOS identity fields cleared; generate your own values before use.
