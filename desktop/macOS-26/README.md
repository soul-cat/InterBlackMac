# 台式机 macOS 26 EFI

这是当前台式机使用的 Tahoe 参考 EFI，包含 `MacPro7,1` SMBIOS 机型、按 Darwin 版本隔离的 Broadcom/HDA 驱动、USB 映射和 CPU 配置。真实 SMBIOS 身份字段已清空。

使用前请生成自己的 SMBIOS 身份，并核对 `boot-args`、SIP 和 kext 版本。
