# 台式机 EFI

本目录包含台式机两套参考 EFI：

- `macOS-15/EFI`：macOS 15 Sequoia 原始 EFI，保留旧 Broadcom/Wi‑Fi 和旧音频配置。
- `macOS-26/EFI`：macOS 26 Tahoe 最终 EFI，使用按 Darwin 版本隔离的 Broadcom 和 HDA 驱动。

两套 EFI 都使用 `MacPro7,1`，真实 SMBIOS 身份字段已清空。不要与 930QCG 的 `MacBookPro16,2` EFI 混用。
