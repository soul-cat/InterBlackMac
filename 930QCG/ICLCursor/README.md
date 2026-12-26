# 三星 930QCG 登录后光标修复

适用于这台 Intel 版三星 Galaxy Book Flex 的 macOS 26.7.5（25G450）。程序让 WindowServer 将真实系统指针合成到桌面，绕开有碎线的独立硬件光标层。用户登录后，Aqua 启动项以 `Interactive` 类型运行一次，完成检查后退出。无需重启、录屏、输入监控或管理员权限。

登录时程序立即检查显示条件。会话未完成登录、内屏熄灭或读取暂时失败时，每隔 100 毫秒重查，最多等待约 8 秒。连续两次确认同一块内屏可用且缩放为默认值后才切换。已生效时直接退出。切换后约 2 秒内复核三次，只有确认仍在原内屏和控制台、本程序设置的精确倍率仍在且合成持续无效时才尝试撤回。若倍率被改回默认值或用户另选了缩放，程序不会强行重新设置。

实现利用了这个系统版本的显示缩放行为。把会话缩放调至单精度下紧邻 1 的较大数 `1.0000001192092896` 时，系统会切换到软件光标。以 1920 像素宽度计算，整屏宽度的理论变化小于 0.00023 像素。显示设置仍是原分辨率，指针大小偏好不变。系统的实时缩放状态会显示为开启。

程序只对当前控制台的单块内屏、原缩放为 1 且没有开启缩放的会话应用。用户已有其他倍率、登录时外接屏幕、系统版本变化时都会跳过。程序使用私有接口，升级后需重新核实。登录前、后续显示器热插拔或辅助功能缩放变化不在一次性启动项的控制范围内。软件合成可能增加指针延迟，录屏或远程工具也可能将指针纳入画面。

## 构建与首次安装

在目标机器的图形桌面中打开终端，进入 `930QCG/ICLCursor`，先运行 `make test`。它会编译程序，验证签名和启动项，运行模拟测试，只读查询当前图形会话。需要安装 Xcode 命令行工具。

以下命令仅用于首次安装。命令会复制[启动项模板](src/local.930qcg.iclcursor.plist)，用当前用户的实际主目录替换 `__HOME__`。启动项加载后会立即尝试应用，无需管理员权限。

```sh
(
    set -eu
    bin="$HOME/Library/Application Support/ICLCursor/ICLCursor"
    label=local.930qcg.iclcursor
    agent="$HOME/Library/LaunchAgents/$label.plist"
    if test -e "$bin" || test -e "$agent"; then
        echo "已存在程序或启动项，停止安装" >&2
        exit 1
    fi
    mkdir -p "$(dirname "$bin")" "$(dirname "$agent")"
    install -m 700 build/ICLCursor "$bin"
    install -m 600 "src/$label.plist" "$agent"
    /usr/libexec/PlistBuddy -c "Set :ProgramArguments:0 $bin" "$agent"
    launchctl bootstrap "gui/$(id -u)" "$agent"
)
```

## 查看和撤回

查看当前状态，期望看到 `硬件光标=0 桌面合成=1`。

```sh
"$HOME/Library/Application Support/ICLCursor/ICLCursor" --status
```

只恢复本次会话，下一次登录仍会自动应用。恢复操作只识别本工具的精确倍率。

```sh
"$HOME/Library/Application Support/ICLCursor/ICLCursor" --restore
```

停用自动应用并恢复本次会话。以下命令保留程序和配置文件。

```sh
launchctl disable "gui/$(id -u)/local.930qcg.iclcursor"
launchctl bootout "gui/$(id -u)/local.930qcg.iclcursor"
"$HOME/Library/Application Support/ICLCursor/ICLCursor" --restore
```

重新启用已停用的启动项。

```sh
launchctl enable "gui/$(id -u)/local.930qcg.iclcursor"
launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/local.930qcg.iclcursor.plist"
```

状态读数只能确认光标绘制方式。旧版在一次登录中从显示指针到切换合成用了约 37 秒。新版已验证能在软件光标生效时保留现状并退出，完整重启后的切换耗时尚未测量。
