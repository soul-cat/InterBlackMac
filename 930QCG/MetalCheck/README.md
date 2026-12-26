# Intel Ice Lake 媒体分析 Metal 诊断

当前阶段验收三星系统实际选用修正版 ICL 驱动、媒体预热和照片分析完成且编译失败消失、相关卡顿改善。OTA 兼容性暂缓验收，保留已有基线。

[ICL 系统移植开发包 0.3.0](docs/ICL系统移植-0.3.0.md)验证原生 ICL 外部驱动与 AMFIAnchor 信任路线。原版系统对照已让 WindowServer 和 mediaanalysisd 使用 `/Library/GPUBundles`；十段修正版处于真实任务验收阶段。最新实机状态见[在途快照](docs/mem/icl-system-port.md)，不是仅由静态签名推断完成。

[ICL 系统移植开发包 0.2.0](docs/ICL系统移植-0.2.0.md)加入可选的第十段源码转换、候选包核对、系统服务编译验收和 OTA 证据比对。当前未安装到系统，不能作为系统驱动安装器使用。

[与上游系统验证的对照](docs/ICL与上游系统验证.md)核对了完整的 Xe 驱动包，并按活动 ID 对齐了苹果媒体服务与 Metal 编译器的日志。在项目目录用 `/usr/bin/python3 -BS -m tools.compile_activity` 只读检查当前启动的请求。加 `--diagnostics` 可另查本项目已有的诊断进程。没有配对记录不能视为编译成功。

[系统部署评估](docs/ICL系统部署评估.md)区分系统服务、普通诊断进程和显式要求库验证的测试宿主。在目标机运行 `/usr/bin/python3 -IBS tools/native_preheat.py` 可只读检查当前启动的媒体预热和照片分析日志，无需运行模型。预热期间有错误返回 1，记录不完整返回 2，未见错误返回 0。照片任务单独列出。运行 `make test-preheat` 检查日志分类逻辑。

[独立驱动实测](docs/ICL独立驱动实测.md)记录三星上缓存原版、重建原版、九段修正版和十段实验版的实际设备来源、编译错误和数值对照。只在诊断进程内加载，未安装系统驱动。

[ICLShaderPort 0.1.0 的实现与三星实测](docs/ICLShaderPort-0.1.0.md)包含等长源码构建工具、C 静态库和应用内模块。通过 `make port` 构建，使用 `make test-port` 验证。系统媒体服务仍在使用原生驱动。

用于复现 macOS Tahoe 26.7.5（25G450）上 Intel Iris Plus G4 驱动生成的池化着色器编译错误。只作用在本程序内。工具不连接正在运行的媒体分析服务，不读取照片、不写系统偏好、不安装插件。系统可能为正常的 Metal 编译建立缓存。

**开发及验证包，未安装到系统媒体服务。** 方案 B 的结果和限制见[实机验收](docs/方案B-验收.md)。历史时间线见[首次诊断](docs/20261226-媒体分析Metal编译.md)。

[WhateverXe 移植评估](docs/WhateverXe-移植评估.md)记录了两代驱动的 18 段源码对比、向量转换边界测试和系统接入限制。可在保留对照样本的环境运行 `make audit-xe` 复核。

## 运行

在 Intel Mac 上使用 Xcode 命令行工具。基础测试包含一个计算核、两种池化的数值比对和无效模式检查。

```sh
make test
```

在 25G450 的原生 Ice Lake 驱动环境下，`make verify-icl` 检查数值、完整源码匹配次数和编译失败数。该目标要求适配实际命中。程序在显示上层运算成功时仍有可能发生底层编译错误。

编译产生的 `build/libICLPooling.a` 和 [ICLPooling.h](src/ICLPooling.h) 可用于调用方有源码控制权的程序。由调用方在提交源码前显式执行 `ICLShaderSource(device, source, options.languageVersion)`。静态库只提供查询和字符串转换函数，没有启动项、系统挂钩或后台服务。单独运行验收程序或复制静态库均不会修复其他进程。

以下命令分别观察默认行为和诊断进程内的修正。测试有 CPU 开销，使用后台优先级。预热实验仅在 25G450 上核实了系统私有模型的调用方式。遇到版本或框架变化，应先核实接口。

```sh
taskpolicy -b ./build/MetalCheck pool
taskpolicy -b ./build/MetalCheck pool adapt
taskpolicy -b ./build/MetalCheck preheat
taskpolicy -b ./build/MetalCheck preheat adapt
```

- `basic` 编译一个小型 Metal 计算核，在 GPU 上执行并读回结果。
- `pool` 对 FP32、FP16 的 4×4 四通道数组做 2×2 平均池化和最大池化，与 CPU 参考值逐个比较。
- `model` 在诊断进程内初始化系统的图像分类模型，不传入任何外部图片。
- `mask` 使用 320×320 的空白 BGRA 缓冲区运行 Vision 前景分割。空图得到零个对象是预期情况。
- `preheat` 顺序执行 `model` 和 `mask`，打印阶段计数及累计计数。它复现引发报错的两段工作，不会启动整个系统预热任务。
- `plain` 不观察 Metal 方法，只可从系统日志核实编译次数。`brief` 在收集到三个失败后提早结束，退出码为 12。`adapt` 仅当系统构建、驱动、语言版本和完整着色器都匹配时才在本进程内替换四行声明。`verify` 要求零失败及对应阶段的完整命中数。
- `build/PoolRepro` 是独立复现程序，只链接标准图形框架，使用合成数值。它不含适配库和观察器，使用统一日志核对是否出现 `Compiler failed to build request`。

## 结果判读

进程返回成功表示上层请求完成或数值比对通过。Intel 路径失败时框架仍可能交付正确结果。判定编译修正有效还应检查失败数为零、改用向量构造次数大于零，并与默认路径匹配。输出显示的是 API 调用次数，缓存可能减少实际交给编译服务的数量。

同类故障和向量构造方案参考 [WhateverXe #84](https://github.com/b00t0x/WhateverXe/issues/84)。此处是用户态独立诊断，未安装 WhateverXe。
