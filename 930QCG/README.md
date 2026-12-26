# 930QCG EFI

仅用于三星 Galaxy Book Flex 930QCG / NP930QCG。原始 SMBIOS 身份字段已清空，使用前请生成自己的值。

这是一套面向 macOS 26 Tahoe 的参考配置。实际使用前请逐项验证 Wi‑Fi、蓝牙、VoodooI2C 输入、USB 端口、电池/ACPI、音频和睡眠唤醒。详细说明见仓库根目录 README。

## 内屏光标重影

如果静止的指针边缘有碎线，而包含指针的截图正常，可以参考 [ICLCursor](ICLCursor/README.md)。它在用户登录后启用软件光标，只核验过 macOS 26.7.5（25G450）的单内屏环境。请在 macOS 用户目录中安装，勿复制到 EFI 分区。
