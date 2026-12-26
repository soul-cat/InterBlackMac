# 媒体分析诊断

在 Intel 版 macOS 上用 `make test` 编译并执行基础 Metal 检查。仅使用合成图像，在诊断进程内观察公开接口，不读取照片库，不修改用户偏好、系统文件或其他进程。文档和注释使用中文。函数不超过 30 行。

## 当前系统移植

- 目标：三星 NP930QCG、8086:8A5A、macOS 25G450；OTA 暂不验收。
- `docs/mem/icl-system-port.md` 记录最新实机状态；从这里续接，不重做应用内适配。
- `make test-system-port` 验证 OpenCore 配置生成与部署脚本语法。
- 部署仅限明确批准后的目标机。先验证未修改重建原版，再验证十段修正版；每步重启并检查 WindowServer 和 mediaanalysisd 实际映射。
- 目标机只读日志工具：`/usr/bin/python3 -BS -` 从标准输入运行 `tools/native_preheat.py`；`tools/compile_activity.py` 需同进程注入 `tools.native_preheat`，避免落地个人资料。
