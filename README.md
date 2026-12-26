# InterBlackMac

多机型 OpenCore EFI 资料库，目前包含：

| 机型 | 目标系统 | EFI 路径 |
|---|---:|---|
| 台式机 — MSI B760 / i5-12400F / RX 6600 XT | macOS 15 Sequoia | [`desktop/macOS-15/EFI`](desktop/macOS-15/EFI) |
| 台式机 — MSI B760 / i5-12400F / RX 6600 XT | macOS 26 Tahoe | [`desktop/macOS-26/EFI`](desktop/macOS-26/EFI) |
| 三星 Galaxy Book Flex 930QCG / NP930QCG | macOS 26 Tahoe | [`930QCG/EFI`](930QCG/EFI) |

这是一个面向多台机器的公开参考资料库。后续可按机型继续增加目录；每个机型保留独立的 EFI、ACPI、USB 映射、SMBIOS、kext 和启动参数，不能互相混用。

## 重要：隐私与身份字段

仓库中所有 `config.plist` 都已清空真实机器身份字段：

```text
SystemSerialNumber = ""
MLB                = ""
SystemUUID         = ""
ROM                = ""
```

使用前必须为自己的机器生成新的 SMBIOS 身份，不要复用原机器的序列号、MLB、UUID 或 ROM。原始完整备份、NVRAM 快照和个人日志没有放入本仓库历史。

## 台式机配置

共用硬件：

- Intel Core i5-12400F，6 核 12 线程
- MSI B760 DDR4 主板
- AMD Radeon RX 6600 XT，8 GB 显存
- Realtek RTL8125 有线网卡
- Broadcom Wi‑Fi + 蓝牙
- ALC897 音频
- WD SN580 NVMe

由于 macOS 15 和 macOS 26 需要的无线、音频驱动不同，仓库分成两套 EFI：

- `desktop/macOS-15/EFI` — macOS 15 Sequoia EFI，保留旧 Broadcom/Wi‑Fi 和旧音频配置。
- `desktop/macOS-26/EFI` — macOS 26 Tahoe EFI，使用按 Darwin 版本隔离的 Broadcom/HDA 驱动，例如 `SimpleBCM`、`SimpleHDA` 等。

不要把台式机 EFI 与 930QCG EFI 混用：台式机使用 `MacPro7,1`，930QCG 使用 `MacBookPro16,2`。

## 930QCG 配置

- 三星 Galaxy Book Flex 930QCG / NP930QCG
- Intel Core i5-1035G4，4 核 8 线程
- Intel Iris Plus Graphics 核显
- Intel CNVi Wi‑Fi + Intel 蓝牙
- VoodooI2C / VoodooPS2 输入
- ACPI 电池、LID、ALS、FN 键和 USB 映射均为该机型专用
- `ForbiddenItlwm`、`BTLEAdvFixup`、`IntelBluetoothFirmware` 等驱动属于实验性方案，使用前要核对具体 macOS 版本
- [ICLCursor](930QCG/ICLCursor/README.md) 是可选的用户级工具，用于缓解 930QCG 登录后内屏指针重影，无需修改 EFI
- [MetalCheck](930QCG/MetalCheck/README.md) 记录 ICL 媒体分析的十段驱动修正与系统加载验证，不包含驱动二进制或签名私钥

## 使用方法

1. 先备份当前能启动的 EFI。
2. 只选择与你的机型和 macOS 版本对应的目录。
3. 生成自己的 SMBIOS 身份字段。
4. 核对 `boot-args`、SIP（`csr-active-config`）和 kext 版本。
5. 建议先用 U 盘验证，再替换内置盘 EFI。
6. 不要把台式机 EFI 用在笔记本上，也不要把笔记本 EFI 用在台式机上。

## 校验

`validation.txt` 记录了 OpenCore `ocvalidate` 的检查结果；`SHA256SUMS.txt` 提供文件校验值。发布前已执行 `plutil` 和敏感字段检查。

## 目录结构

```text
InterBlackMac/
├── desktop/
│   ├── macOS-15/EFI/
│   └── macOS-26/EFI/
├── 930QCG/
│   ├── EFI/
│   ├── ICLCursor/
│   └── MetalCheck/
├── docs/
├── tools/
├── README.md
├── SECURITY.md
├── validation.txt
└── SHA256SUMS.txt
```

## 上游软件与风险

本仓库包含 OpenCore 及第三方 kext。各组件遵循上游许可证，源码和许可证请查看 OpenCore、Lilu、VirtualSMC、WhateverGreen、AppleALC、VoodooI2C、VoodooPS2、IntelBluetooth、ForbiddenItlwm 等项目页面。

这些文件仅用于兼容性研究和个人测试。安装 macOS、修改 EFI 和更换驱动都可能导致系统无法启动或数据丢失，请先备份。
