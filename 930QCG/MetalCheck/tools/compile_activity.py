"""按当前启动会话、用户、客户进程和活动 ID 核对 Metal 编译器日志。"""

from __future__ import annotations

import hashlib
import json
import plistlib
import re
import subprocess
import sys
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from statistics import median

from tools.native_preheat import (
    FAILED,
    PHOTOS,
    TASK,
    TIME_FORMAT,
    TaskLog,
    Window,
    current_uid,
    output,
    session_tag,
)

MEDIA = "mediaanalysisd"
TEST_CLIENTS = ("DriverLoad", "PortCheck", "PoolRepro")
SERVICE = "MTLCompilerService"
SOURCE = "MTLBuildLibraryFromSourceToArchive"
REQUEST = re.compile(r"^Compilation (BEGIN|SUCCESS) \(ParentProcessName=(\w+)_(\d+)\)")
MILLIS = 1_000
TGL = "AppleIntelTGLGraphicsMTLDriver"
ICL = "AppleIntelICLGraphicsMTLDriver"
TAHOE_TGL_SHA = "7ae02fe7b6df6e708db1d2670589a46ada45cac1b21c20d7750d9412d5c7a3c3"
REGISTERED = re.compile(r'"MetalPluginName"\s*=\s*"([^"]+)"')
Key = tuple[str, int, int]
Span = tuple[datetime, datetime]


def predicate(clients: tuple[str, ...]) -> str:
    starts = " OR ".join(
        f'eventMessage CONTAINS "ParentProcessName={c}_"' for c in clients
    )
    names = " OR ".join(f'process == "{c}"' for c in clients)
    return (
        f'(process == "{SERVICE}" AND ({starts})) OR '
        f'(({names}) AND eventMessage == "{FAILED}") OR '
        f'(process == "{MEDIA}" AND (eventMessage CONTAINS "{TASK}" '
        f'OR eventMessage CONTAINS "{PHOTOS}"))'
    )


def decode(event: dict, clients: tuple[str, ...]) -> tuple[Key, str] | None:
    process = Path(event.get("processImagePath", "")).name
    sender = Path(event.get("senderImagePath", "")).name
    text = event.get("eventMessage", "")
    activity = event.get("activityIdentifier", 0)
    if not activity:
        return None
    if process in clients and sender == "Metal" and text == FAILED:
        return (process, event["processID"], activity), "failed"
    if process != SERVICE or sender != "MTLCompiler":
        return None
    match = REQUEST.match(text)
    if not match or match[2] not in clients:
        return None
    key = match[2], int(match[3]), activity
    if match[1] == "BEGIN" and f"Build request: {SOURCE} " in text:
        return key, "started"
    if match[1] == "SUCCESS" and f"TYPE={SOURCE}" in text:
        return key, "succeeded"
    return None


@dataclass
class Request:
    started: list[datetime] = field(default_factory=list)
    failed: list[datetime] = field(default_factory=list)
    succeeded: list[datetime] = field(default_factory=list)

    def outcome(self) -> tuple[str, Span | None]:
        endings = self.failed + self.succeeded
        if len(self.started) != 1 or len(endings) != 1:
            return "未配对或冲突", None
        if endings[0] < self.started[0]:
            return "时间倒序", None
        if self.succeeded:
            return "明确成功", None
        return "明确失败", (self.started[0], self.failed[0])


def union_seconds(spans: list[Span]) -> float:
    elapsed = 0.0
    end = None
    for start, finish in sorted(spans):
        if end is not None:
            start = max(start, end)
        if finish > start:
            elapsed += (finish - start).total_seconds()
            end = finish
    return round(elapsed, 3)


def summarize(requests: Iterable[Request]) -> dict:
    counts: dict[str, int] = {
        "开始记录": 0,
        "明确失败": 0,
        "明确成功": 0,
        "未配对或冲突": 0,
        "时间倒序": 0,
    }
    spans = []
    for req in requests:
        counts["开始记录"] += len(req.started)
        status, span = req.outcome()
        counts[status] += 1
        if span:
            spans.append(span)
    durations = [(end - start).total_seconds() * MILLIS for start, end in spans]
    totals: dict[str, int | float | None] = dict(counts)
    totals["失败区间去重秒数"] = union_seconds(spans)
    totals["失败间隔中位数毫秒"] = round(median(durations), 3) if durations else None
    return totals


def in_window(entries: dict[Key, Request], window: Window) -> dict:
    matched = []
    for (client, pid, _), req in entries.items():
        if client != MEDIA or pid != window.pid:
            continue
        stamps = req.failed + req.succeeded + req.started
        if window.end and min(stamps) >= window.start and max(stamps) <= window.end:
            matched.append(req)
    return {
        "进程": window.pid,
        "开始": window.start.isoformat(timespec="microseconds"),
        "结束": window.end.isoformat(timespec="microseconds") if window.end else None,
        **summarize(matched),
    }


def analyze(
    lines: Iterable[str], boot: str, uid: int, clients: tuple[str, ...]
) -> dict:
    tasks = {task: TaskLog(task) for task in (TASK, PHOTOS)}
    entries: dict[Key, Request] = defaultdict(Request)
    for line in lines:
        event = json.loads(line)
        if event.get("bootUUID") != boot or event.get("userID") != uid:
            continue
        if Path(event.get("processImagePath", "")).name == MEDIA:
            for task in tasks.values():
                task.consume(event)
        decoded = decode(event, clients)
        if decoded:
            key, stage = decoded
            stamp = datetime.strptime(event["timestamp"], TIME_FORMAT)
            getattr(entries[key], stage).append(stamp)
    grouped = defaultdict(list)
    for (client, pid, _), req in entries.items():
        grouped[f"{client}_{pid}"].append(req)
    return {
        "按进程": {key: summarize(reqs) for key, reqs in grouped.items()},
        "按任务": {
            name: [in_window(entries, run) for run in task.runs if run.end]
            for name, task in tasks.items()
        },
        "说明": "仅统计有记录的请求。缺记录不代表成功，区间并集不是 CPU 时间。",
    }


def intel_plugin(name: str) -> dict:
    root = Path("/Library/GPUBundles" if name == TGL else "/System/Library/Extensions")
    bundle = root / f"{name}.bundle" / "Contents"
    details: dict[str, str | bool] = {"注册名": name}
    try:
        meta = plistlib.loads((bundle / "Info.plist").read_bytes())
        details["对应目录的包版本"] = meta.get("CFBundleShortVersionString")
        if name == TGL:
            blob = (bundle / "MacOS" / name).read_bytes()
            details["与上游 Tahoe 0.4.6 主文件相同"] = (
                hashlib.sha256(blob).hexdigest() == TAHOE_TGL_SHA
            )
    except (OSError, plistlib.InvalidFileException):
        details["目录核对"] = "不可用"
    return details


def graphics_snapshot() -> list[dict]:
    try:
        view = output(
            "/usr/sbin/ioreg",
            "-r",
            "-c",
            "IntelAccelerator",
            "-d",
            "1",
            "-l",
            "-w",
            "0",
        )
    except (OSError, subprocess.CalledProcessError):
        return []
    names = set(REGISTERED.findall(view)) & {ICL, TGL}
    return [intel_plugin(name) for name in sorted(names)]


def main() -> int:
    if sys.argv[1:] not in ([], ["--diagnostics"]):
        raise ValueError("仅支持可选参数 --diagnostics")
    clients = (MEDIA, *TEST_CLIENTS) if sys.argv[1:] else (MEDIA,)
    uid = current_uid()
    boot = output("/usr/sbin/sysctl", "-n", "kern.bootsessionuuid")
    args = ["/usr/bin/log", "show", "--last", "boot", "--info", "--style", "ndjson"]
    with subprocess.Popen(
        [*args, "--predicate", predicate(clients)], stdout=subprocess.PIPE, text=True
    ) as proc:
        if proc.stdout is None:
            raise RuntimeError("日志流不可用")
        report = analyze(proc.stdout, boot, uid, clients)
    if proc.returncode != 0:
        raise RuntimeError("系统日志读取失败")
    report["系统构建"] = output("/usr/bin/sw_vers", "-buildVersion")
    report["启动标记"] = session_tag(boot, uid)
    report["Intel 加速器声明"] = graphics_snapshot()
    sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return 0 if report["按进程"] else 2


if __name__ == "__main__":
    sys.exit(main())
