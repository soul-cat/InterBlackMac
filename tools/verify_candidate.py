"""只读核对 25G450 的 ICL 候选包。不会安装、载入或重签候选文件。"""

from __future__ import annotations

import argparse
import hashlib
import json
import plistlib
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

DRIVER = "AppleIntelICLGraphicsMTLDriver"
BUILD = "25G450"
UUID = "455229FE-6C7B-3F38-8115-9634D9A1A0D5"
KERNEL_ID = "0x8a5a8086"
PROFILE = Path(__file__).resolve().parents[1] / "build" / f"ICLPort-{BUILD}.json"
SOURCE_COUNT = 18
EXTENDED_COUNT = 10
UNSIGNED_OR_UNTRUSTED = 3
WRONG_INPUT = 2
TEXT_SHA = "06d6455c491f62c7e713d21e4b3c4c43b96915d6028fcbf6aae553a03f05442a"
SECTION = re.compile(
    r'\.sectname:\s+"__text".*?\.size:\s+(0x[\da-f]+).*?\.offset:\s+(0x[\da-f]+)',
    re.IGNORECASE | re.DOTALL,
)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_profile(profile: dict) -> None:
    if profile["driver_uuid"] != UUID or profile["build"] != BUILD:
        raise ValueError("不是 25G450 ICL 的构建清单")
    entries = profile["shaders"]
    names = {entry["kernel"] for entry in entries}
    after = [entry["media_dense"] for entry in entries if entry["media_dense"]]
    if len(entries) != SOURCE_COUNT or len(names) != SOURCE_COUNT:
        raise ValueError("清单的着色器总数或名称不一致")
    if len(after) != EXTENDED_COUNT or len(set(after)) != EXTENDED_COUNT:
        raise ValueError("缺少十段版的独立输出摘要")


def match_templates(blob: bytes, profile: dict) -> dict:
    validate_profile(profile)
    actual = Counter(
        (sha(s), len(s))
        for s in blob.split(b"\0")
        if b"kernel void" in s and b"air_convert__uint4" in s
    )
    expected = Counter()
    transformed = unchanged = 0
    for entry in profile["shaders"]:
        target = entry["media_dense"]
        key = (target or entry["before"], entry["length"])
        expected[key] += 1
        if actual[key] == 1:
            transformed += int(bool(target))
            unchanged += int(not target)
    return {
        "修正命中": transformed,
        "保留原文": unchanged,
        "清单逐段匹配": actual == expected,
    }


def verify_graphics_pair(path: Path) -> None:
    contents = path / "Contents"
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    expected = {
        "CFBundleIdentifier": f"com.apple.driver.{DRIVER}",
        "CFBundleExecutable": DRIVER,
        "CFBundleVersion": "24.0.5",
        "NSPrincipalClass": "MTLIGAccelDevice",
    }
    if any(info.get(key) != value for key, value in expected.items()):
        raise ValueError("候选 Metal 组件的名称、主类或版本与目标不符")
    kext = Path(
        "/System/Library/Extensions/AppleIntelICLGraphics.kext/Contents/Info.plist"
    )
    providers = plistlib.loads(kext.read_bytes())
    matches = [
        p
        for p in providers["IOKitPersonalities"].values()
        if KERNEL_ID in p.get("IOPCIPrimaryMatch", "").lower().split()
    ]
    if providers["CFBundleVersion"] != expected["CFBundleVersion"] or not any(
        p.get("MetalPluginName") == DRIVER for p in matches
    ):
        raise ValueError("本机系统 ICL 组件和目标 8086:8A5A 声明不匹配")


def verify_text(path: Path, blob: bytes) -> None:
    # -validate_only 会抑制其余查询的输出，必须单独执行。
    subprocess.run(
        ["/usr/bin/dyld_info", "-validate_only", str(path)],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    args = [
        "/usr/bin/dyld_info",
        "-uuid",
        "-load_commands",
        str(path),
    ]
    report = subprocess.check_output(args, text=True)
    section = SECTION.search(report)
    if not section or UUID not in report or "[x86_64h]" not in report:
        raise ValueError("独立映像缺少目标架构、UUID 或代码段")
    size, offset = (int(value, 16) for value in section.groups())
    if sha(blob[offset : offset + size]) != TEXT_SHA:
        raise ValueError("独立映像指令段已变化")


def check_signature(path: Path, *options: str) -> bool:
    command = ["/usr/bin/codesign", "--verify", "--strict", *options, str(path)]
    return (
        subprocess.run(command, stderr=subprocess.DEVNULL, check=False).returncode == 0
    )


def inspect(path: Path) -> dict:
    path = path.resolve(strict=True)
    system = subprocess.check_output(["/usr/bin/sw_vers", "-buildVersion"], text=True)
    if system.strip() != BUILD:
        raise ValueError("操作系统已更新，需重新确认 ICL 输入")
    verify_graphics_pair(path)
    binary = path / "Contents/MacOS" / DRIVER
    if binary.is_symlink() or not binary.is_file():
        raise ValueError("缺少独立的 ICL 主文件")
    blob = binary.read_bytes()
    verify_text(binary, blob)
    checks = match_templates(blob, json.loads(PROFILE.read_text(encoding="utf-8")))
    checks["主文件摘要"] = sha(blob)
    checks["严格静态签名校验"] = check_signature(path, "--deep")
    checks["满足本机证书信任要求"] = check_signature(path, "-R=anchor trusted")
    checks["满足苹果签名要求"] = check_signature(path, "-R=anchor apple")
    checks["运行结论"] = "未执行，静态结果不能证明系统服务接受或 OTA 兼容"
    return checks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path, help="已存在的 ICL Metal 包目录")
    try:
        checks = inspect(parser.parse_args().bundle)
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        subprocess.CalledProcessError,
        plistlib.InvalidFileException,
    ) as error:
        sys.stderr.write(f"无法完成候选包核对，{error}\n")
        return WRONG_INPUT
    sys.stdout.write(json.dumps(checks, indent=2, ensure_ascii=False) + "\n")
    if not checks["清单逐段匹配"]:
        return WRONG_INPUT
    return (
        0
        if checks["严格静态签名校验"] and checks["满足本机证书信任要求"]
        else UNSIGNED_OR_UNTRUSTED
    )


if __name__ == "__main__":
    sys.exit(main())
