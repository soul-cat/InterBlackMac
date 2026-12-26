"""核实系统更新的前后证据。只取聚合信息，不启动软件更新。"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import plistlib
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from tools.native_preheat import image_uuid, output, session_tag

HISTORY = Path("/Library/Receipts/InstallHistory.plist")
ICL = "com.apple.driver.AppleIntelICLGraphics"
FRAMEBUFFER = "com.apple.driver.AppleIntelICLLPGraphicsFramebuffer"
SYSTEM_UPDATE = "softwareupdated"


def disk(path: str) -> dict:
    raw = subprocess.check_output(["/usr/sbin/diskutil", "info", "-plist", path])
    return plistlib.loads(raw)


def fingerprint(label: str, value: str) -> str:
    if not value:
        raise ValueError("缺少卷或快照身份")
    return hashlib.sha256(f"MetalCheck/{label}/{value}".encode()).hexdigest()


def receipts(records: list[dict], version: str) -> list[str]:
    dates = []
    for entry in records:
        if entry.get("processName") != SYSTEM_UPDATE:
            continue
        if entry.get("displayVersion") != version:
            continue
        if not entry.get("displayName", "").startswith("macOS "):
            continue
        created = entry.get("date")
        if isinstance(created, datetime):
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            dates.append(created.astimezone(timezone.utc).isoformat())
    return sorted(dates)


def loaded_versions() -> dict[str, str]:
    versions = {}
    for line in output("/usr/sbin/kextstat", "-l").splitlines():
        fields = line.split()
        if len(fields) >= 7 and fields[5] in (ICL, FRAMEBUFFER):
            versions[fields[5]] = fields[6].strip("()")
    return versions


def snapshot() -> dict:
    root = disk("/")
    data = disk("/System/Volumes/Data")
    history = plistlib.loads(HISTORY.read_bytes())
    version = output("/usr/bin/sw_vers", "-productVersion")
    boot = output("/usr/sbin/sysctl", "-n", "kern.bootsessionuuid")
    return {
        "采集时间": datetime.now(timezone.utc).isoformat(),
        "系统构建": output("/usr/bin/sw_vers", "-buildVersion"),
        "系统版本": version,
        "启动标记": session_tag(boot, os.getuid()),
        "数据卷标记": fingerprint("data", data["VolumeUUID"]),
        "快照标记": fingerprint("snapshot", root["APFSSnapshotUUID"]),
        "启动自只读快照": root.get("APFSSnapshot") is True
        and root.get("WritableVolume") is False,
        "启动快照封印": root.get("Sealed") in ("Yes", True),
        "系统更新记录": receipts(history, version),
        "已加载内核驱动": loaded_versions(),
        "系统ICL映像UUID": image_uuid(),
    }


def changes(before: dict, after: dict) -> dict[str, bool]:
    first = datetime.fromisoformat(before["采集时间"])
    second = datetime.fromisoformat(after["采集时间"])
    new = set(after["系统更新记录"]) - set(before["系统更新记录"])
    updated = any(first < datetime.fromisoformat(t) <= second for t in new)
    return {
        "同一数据卷": bool(before["数据卷标记"])
        and before["数据卷标记"] == after["数据卷标记"],
        "采集时间递增": first < second,
        "更换系统构建": bool(after["系统构建"])
        and before["系统构建"] != after["系统构建"],
        "更换启动会话": bool(after["启动标记"])
        and before["启动标记"] != after["启动标记"],
        "更换启动快照": bool(after["快照标记"])
        and before["快照标记"] != after["快照标记"],
        "更新后快照只读且封印": after["启动自只读快照"] is True
        and after["启动快照封印"] is True,
        "新增当前版本更新记录": updated,
        "ICL内核组件在运行": all(
            after["已加载内核驱动"].get(k) for k in (ICL, FRAMEBUFFER)
        ),
        "可识别ICL系统映像": bool(after["系统ICL映像UUID"]),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"), type=Path)
    args = parser.parse_args()
    if not args.compare:
        print_json(snapshot())
        return 0
    before, after = [json.loads(f.read_text(encoding="utf-8")) for f in args.compare]
    checks = changes(before, after)
    print_json(
        {
            "系统更新证据": checks,
            "说明": "仅核对更新记录与运行状态，不能单独证明增量下载、修正版被系统采用或卡顿消失。",
        }
    )
    return 0 if all(checks.values()) else 2


def print_json(report: dict) -> None:
    sys.stdout.write(json.dumps(report, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        KeyError,
        ValueError,
        TypeError,
        OSError,
        subprocess.CalledProcessError,
        plistlib.InvalidFileException,
    ) as exc:
        sys.stderr.write(f"无法核实更新证据（{type(exc).__name__}）\n")
        sys.exit(2)
