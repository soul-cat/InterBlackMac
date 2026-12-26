"""用合成事件验证跨进程配对和并发区间计时。"""

import json
import plistlib
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from tools import compile_activity as trace

BOOT = "test"
UID = 501
PID = 123
BG = "BackgroundSystemTasks"
CLIENT = trace.MEDIA
CONTEXT = f"ParentProcessName={CLIENT}_{PID}"
BEGIN = f"Compilation BEGIN ({CONTEXT}) Build request: {trace.SOURCE} - source"
SUCCESS = f"Compilation SUCCESS ({CONTEXT}) (TYPE={trace.SOURCE}<private>): Time 1 ms"
TASK_START = f"Calling launch handler for {trace.TASK}"
TASK_END = f"Marking task <BGTask: {trace.TASK}> complete"


def event(seconds: int, action: str, activity: int = 1) -> dict:
    process = CLIENT
    sender = BG
    if action.startswith("Compilation"):
        process, sender = trace.SERVICE, "MTLCompiler"
    if action == trace.FAILED:
        sender = "Metal"
    when = datetime.fromisoformat("2026-12-26T12:00:00+08:00") + timedelta(
        seconds=seconds
    )
    return {
        "timestamp": when.strftime(trace.TIME_FORMAT),
        "bootUUID": BOOT,
        "userID": UID,
        "processImagePath": f"/example/{process}",
        "senderImagePath": f"/example/{sender}",
        "processID": PID if process == CLIENT else 900,
        "eventMessage": action,
        "activityIdentifier": activity,
    }


def summary(*events: dict) -> dict:
    return trace.analyze(map(json.dumps, events), BOOT, UID, (CLIENT,))


def per_process(*events: dict) -> dict:
    return summary(*events)["按进程"][f"{CLIENT}_{PID}"]


class CompilerPairingTests(unittest.TestCase):
    def test_registry_filters_unrelated_properties(self) -> None:
        entries = f'"MetalPluginName" = "{trace.ICL}"\n"MetalPluginName" = "unrelated"'
        package = plistlib.dumps({"CFBundleShortVersionString": "24.5.9"})
        with (
            patch.object(trace, "output", return_value=entries),
            patch.object(trace.Path, "read_bytes", return_value=package),
        ):
            self.assertEqual(
                trace.graphics_snapshot(),
                [{"注册名": trace.ICL, "对应目录的包版本": "24.5.9"}],
            )

    def test_tgl_label_does_not_certify_file(self) -> None:
        samples = [plistlib.dumps({"CFBundleShortVersionString": "16.0.32"}), b"other"]
        with patch.object(trace.Path, "read_bytes", side_effect=samples):
            match = trace.intel_plugin(trace.TGL)
        self.assertFalse(match["与上游 Tahoe 0.4.6 主文件相同"])

    def test_parallel_requests(self) -> None:
        samples = [
            event(0, TASK_START),
            event(1, BEGIN),
            event(2, BEGIN, 2),
            event(3, trace.FAILED),
            event(5, trace.FAILED, 2),
            event(6, BEGIN, 3),
            event(7, SUCCESS, 3),
            event(8, TASK_END),
        ]
        row = summary(*samples)["按任务"][trace.TASK][0]
        self.assertEqual(row["进程"], PID)
        self.assertEqual(row["开始"], "2026-12-26T12:00:00.000000+08:00")
        self.assertEqual(row["结束"], "2026-12-26T12:00:08.000000+08:00")
        self.assertEqual(row["开始记录"], 3)
        self.assertEqual(row["明确失败"], 2)
        self.assertEqual(row["明确成功"], 1)
        self.assertEqual(row["失败区间去重秒数"], 4)
        self.assertEqual(row["失败间隔中位数毫秒"], 2500)

    def test_different_pid_not_paired(self) -> None:
        data = summary(event(0, BEGIN), dict(event(1, trace.FAILED), processID=PID + 1))
        self.assertEqual(len(data["按进程"]), 2)
        for row in data["按进程"].values():
            self.assertEqual(row["明确失败"], 0)
            self.assertEqual(row["未配对或冲突"], 1)

    def test_incomplete_duplicate_conflict(self) -> None:
        for samples in (
            [event(0, BEGIN)],
            [event(0, BEGIN), event(1, BEGIN), event(2, SUCCESS)],
            [event(0, BEGIN), event(1, trace.FAILED), event(2, SUCCESS)],
        ):
            with self.subTest(samples=samples):
                row = per_process(*samples)
                self.assertEqual(row["未配对或冲突"], 1)
                self.assertEqual(row["明确成功"] + row["明确失败"], 0)

    def test_negative_duration(self) -> None:
        row = per_process(event(4, BEGIN), event(2, trace.FAILED))
        self.assertEqual(row["时间倒序"], 1)
        self.assertEqual(row["失败区间去重秒数"], 0)

    def test_wrong_clients_and_pipelines(self) -> None:
        request = event(0, BEGIN)
        data = summary(
            dict(request, userID=UID + 1),
            dict(request, bootUUID="other"),
            event(1, BEGIN.replace(CLIENT, "DriverLoad")),
            event(3, SUCCESS.replace(trace.SOURCE, "MTLBuildFunctions")),
            event(4, BEGIN.replace(trace.SOURCE, "MTLBuildFunctions")),
            dict(request, activityIdentifier=0),
            {},
        )
        self.assertEqual(data["按进程"], {})

    def test_cross_boundary_request(self) -> None:
        report = summary(
            event(1, BEGIN),
            event(2, TASK_START),
            event(3, trace.FAILED),
            event(4, TASK_END),
        )
        self.assertEqual(report["按任务"][trace.TASK][0]["明确失败"], 0)
        self.assertEqual(report["按进程"][f"{CLIENT}_{PID}"]["明确失败"], 1)

    def test_nested_intervals(self) -> None:
        start = datetime.now()
        spans = [
            (start + timedelta(seconds=i), start + timedelta(seconds=j))
            for i, j in [(9, 12), (0, 6), (1, 2), (6, 7), (0, 6)]
        ]
        self.assertEqual(trace.union_seconds(spans), 10)
