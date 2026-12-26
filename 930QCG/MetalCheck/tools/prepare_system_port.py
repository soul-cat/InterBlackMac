"""在本地构建目录内准备 OpenCore 加载项；不连接或修改目标系统。"""

from __future__ import annotations

import argparse
import plistlib
from pathlib import Path

DRIVER = "AppleIntelICLGraphicsMTLDriver.bundle"
ANCHOR = "AMFIAnchor.kext"
INJECTOR = "MetalCheckAnchor.kext"
KERNEL_MIN = "20.0.0"
KERNEL_MAX = "25.99.99"


def entry(bundle: str, executable: str) -> dict:
    return {
        "Arch": "x86_64",
        "BundlePath": bundle,
        "Comment": "MetalCheck ICL 原版/修正版实验",
        "Enabled": True,
        "ExecutablePath": executable,
        "MaxKernel": KERNEL_MAX,
        "MinKernel": KERNEL_MIN,
        "PlistPath": "Contents/Info.plist",
    }


def add_anchors(config: dict) -> int:
    entries = config["Kernel"]["Add"]
    if any(item["BundlePath"] in (ANCHOR, INJECTOR) for item in entries):
        raise ValueError("配置已含 MetalCheck 信任组件，不能重复插入")
    lilu = next(i for i, item in enumerate(entries) if item["BundlePath"] == "Lilu.kext")
    entries[lilu + 1 : lilu + 1] = [
        entry(ANCHOR, "Contents/MacOS/AMFIAnchor"),
        entry(INJECTOR, ""),
    ]
    return lilu + 1


def prepare(source: Path, config_output: Path, payload: Path) -> None:
    config = plistlib.loads(source.read_bytes())
    position = add_anchors(config)
    output = config_output
    output.write_bytes(plistlib.dumps(config))
    if not any(item["BundlePath"] == "WhateverGreen.kext" for item in config["Kernel"]["Add"]):
        raise ValueError("保留原生 ICL 图形栈需要现有 WhateverGreen")
    if not (payload / DRIVER).is_dir():
        raise ValueError("候选 ICL 驱动包不存在")
    print(f"已在 Lilu 后的索引 {position} 插入 AMFIAnchor 和专用注入器。")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("payload", type=Path)
    parser.add_argument("--config-output", type=Path, required=True)
    args = parser.parse_args()
    if args.config_output.exists() or not args.payload.is_dir():
        raise ValueError("配置文件已存在或候选目录不存在")
    prepare(args.config, args.config_output, args.payload)


if __name__ == "__main__":
    main()
