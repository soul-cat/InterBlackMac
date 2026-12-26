# 930QCG EFI

仅用于三星 Galaxy Book Flex 930QCG / NP930QCG。原始 SMBIOS 身份字段已清空，使用前请生成自己的值。

这是一套面向 macOS 26 Tahoe 的参考配置。实际使用前请逐项验证 Wi‑Fi、蓝牙、VoodooI2C 输入、USB 端口、电池/ACPI、音频和睡眠唤醒。详细说明见仓库根目录 README。

## 媒体分析 Metal 驱动

[MetalCheck](MetalCheck/README.md) 记录 25G450 的 ICL 媒体分析编译故障与十段驱动修正。包含系统候选驱动签名、OpenCore 信任组件配置、系统加载探针及编译活动验收工具。驱动二进制、专用 CA 和私钥不随源码仓库发布，必须自行核对并签名。

## 内屏光标重影

如果静止的指针边缘有碎线，而包含指针的截图正常，可以参考 [ICLCursor](ICLCursor/README.md)。它在用户登录后启用软件光标，只核验过 macOS 26.7.5（25G450）的单内屏环境。请在 macOS 用户目录中安装，勿复制到 EFI 分区。
