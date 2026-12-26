"""按任务区间只读核对本次开机的媒体服务，不保存原始日志。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

TASK = "com.apple.mediaanalysisd.preheat"
PHOTOS = "com.apple.mediaanalysisd.photos.full"
FAILED = "Compiler failed to build request"
BEGIN = f"Calling launch handler for {TASK}"
MODEL_START = "Begin SCMLHandler.init"
MODEL_END = "End SCMLHandler.init"
DRIVER = "AppleIntelICLGraphicsMTLDriver"
IMAGE = f"/System/Library/Extensions/{DRIVER}.bundle/Contents/MacOS/{DRIVER}"
PREDICATE = (
    'process == "mediaanalysisd" AND ('
    f'eventMessage CONTAINS "{TASK}" OR eventMessage CONTAINS "{PHOTOS}" OR '
    f'eventMessage == "{FAILED}" OR '
    'eventMessage CONTAINS "SCMLHandler.init")'
)
NO_ERRORS, HAS_ERRORS, INCOMPLETE = 0, 1, 2
TIME_FORMAT = "%Y-%m-%d %H:%M:%S.%f%z"


@dataclass
class Window:
    pid: int
    start: datetime
    end: datetime | None = None
    ended_by: str | None = None
    failures: int = 0
    in_model: int = 0
    model_active: bool = False
    model_complete: bool = False

    def update(self, timestamp: datetime, sender: str, message: str) -> None:
        if timestamp < self.start:
            raise ValueError("预热时间顺序异常")
        if sender == "SensitiveContentAnalysisML":
            if message == MODEL_START:
                self.model_active = True
            if message == MODEL_END and self.model_active:
                self.model_active = False
                self.model_complete = True
        if sender == "Metal" and message == FAILED:
            self.failures += 1
            self.in_model += int(self.model_active)

    def summary(self) -> dict:
        return {
            "进程": self.pid,
            "开始": self.start.isoformat(timespec="microseconds"),
            "结束": self.end.isoformat(timespec="microseconds") if self.end else None,
            "耗时秒": round((self.end - self.start).total_seconds(), 3)
            if self.end
            else None,
            "编译失败日志数": self.failures,
            "模型初始化期间": self.in_model if self.model_complete else None,
            "结束方式": self.ended_by,
        }


@dataclass
class TaskLog:
    task: str
    runs: list[Window] = field(default_factory=list)
    current: dict[int, Window] = field(default_factory=dict)
    unmatched: int = 0

    def consume(self, event: dict) -> None:
        pid, message = event["processID"], event["eventMessage"]
        sender = Path(event.get("senderImagePath", "")).name
        timestamp = datetime.strptime(event["timestamp"], TIME_FORMAT)
        related = sender == "BackgroundSystemTasks" and self.task in message
        if related and message == f"Calling launch handler for {self.task}":
            self.current[pid] = Window(pid, timestamp)
            self.runs.append(self.current[pid])
        if pid in self.current:
            self.current[pid].update(timestamp, sender, message)
        if not related:
            return
        if message.startswith("Marking task ") and message.endswith(" complete"):
            self.finish(pid, timestamp, "已完成")
        elif message.startswith("Acking task ") and message.endswith(" expired"):
            self.finish(pid, timestamp, "已确认到期")

    def finish(self, pid: int, timestamp: datetime, reason: str) -> None:
        run = self.current.pop(pid, None)
        if not run:
            self.unmatched += 1
            return
        run.end = timestamp
        run.ended_by = reason


def selected_events(lines: Iterable[str], boot: str, user: int) -> Iterable[dict]:
    for line in lines:
        if not line.strip():
            continue
        event = json.loads(line)
        if event.get("bootUUID") != boot or event.get("userID") != user:
            continue
        if Path(event.get("processImagePath", "")).name == "mediaanalysisd":
            yield event


def analyze(events: Iterable[dict]) -> tuple[dict, int]:
    preheat = TaskLog(TASK)
    photos = TaskLog(PHOTOS)
    total = 0
    for event in events:
        preheat.consume(event)
        photos.consume(event)
        if (
            event["eventMessage"] == FAILED
            and Path(event["senderImagePath"]).name == "Metal"
        ):
            total += 1
    during = sum(run.failures for run in preheat.runs if run.end)
    complete = (
        bool(preheat.runs)
        and not preheat.unmatched
        and all(run.ended_by == "已完成" for run in preheat.runs)
    )
    code = (HAS_ERRORS if during else NO_ERRORS) if complete else INCOMPLETE
    return {
        "本次启动可查失败日志数": total,
        "完整预热区间内": during,
        "未归入完整预热区间": total - during,
        "预热缺失起点": preheat.unmatched,
        "预热记录": [run.summary() for run in preheat.runs],
        "照片任务缺失起点": photos.unmatched,
        "照片任务记录": [run.summary() for run in photos.runs],
    }, code


def output(*args: str) -> str:
    return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL).strip()


def session_tag(boot: str, uid: int) -> str:
    """关联同次启动、同一用户的两份报告，不输出原始启动 UUID。"""
    if not boot.strip():
        raise ValueError("没有启动会话")
    return hashlib.sha256(
        f"MetalCheck/{boot.strip().upper()}/{uid}".encode()
    ).hexdigest()


def image_uuid() -> str | None:
    try:
        info = output("/usr/bin/dyld_info", "-uuid", IMAGE)
    except (OSError, subprocess.CalledProcessError):
        return None
    match = re.search(r"\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b", info)
    return match[0].upper() if match else None


def current_uid() -> int:
    """提权读取日志后，仍只检查调用 sudo 的登录用户。"""
    value = os.environ.get("SUDO_UID")
    return int(value) if value is not None else os.getuid()


def audit() -> int:
    uid = current_uid()
    boot = output("/usr/sbin/sysctl", "-n", "kern.bootsessionuuid")
    args = ["/usr/bin/log", "show", "--last", "boot", "--info", "--style", "ndjson"]
    with subprocess.Popen(
        [*args, "--predicate", PREDICATE], stdout=subprocess.PIPE, text=True
    ) as proc:
        if proc.stdout is None:
            raise RuntimeError("没有日志输出流")
        result, code = analyze(selected_events(proc.stdout, boot, uid))
    if proc.returncode != 0:
        raise RuntimeError("读取统一日志失败")
    result["系统构建"] = output("/usr/bin/sw_vers", "-buildVersion")
    result["启动标记"] = session_tag(boot, uid)
    result["系统ICL映像UUID"] = image_uuid()
    result["判读"] = {
        NO_ERRORS: "可查的完整预热区间未见编译失败，不能单凭此项确认修复",
        HAS_ERRORS: "可查的完整预热区间仍有编译失败",
        INCOMPLETE: "未取得完整预热记录，不能判定",
    }[code]
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return code


if __name__ == "__main__":
    try:
        sys.exit(audit())
    except (
        OSError,
        subprocess.CalledProcessError,
        ValueError,
        KeyError,
        RuntimeError,
    ) as error:
        sys.stderr.write(f"检查未完成，无法判定（{type(error).__name__}）\n")
        sys.exit(INCOMPLETE)
