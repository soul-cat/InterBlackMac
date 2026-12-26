"""只用合成 JSON 验证媒体编译记录验收。"""

from __future__ import annotations

import unittest

from tools.acceptance import evaluate
from tools.native_preheat import PHOTOS, TASK

BOOT = "boot-session-example"
PID = 688
START = "2026-12-26T12:35:31.901234+08:00"
END = "2026-12-26T12:36:36.300123+08:00"
PHOTOS_START = "2026-12-26T12:56:58.329123+08:00"
PHOTOS_END = "2026-12-26T13:02:04.380123+08:00"
TASKS = (("预热", "预热记录", TASK), ("照片", "照片任务记录", PHOTOS))


def native_row(
    pid: int = PID,
    start: str = START,
    end: str = END,
    duration: float = 64.399,
) -> dict:
    return {
        "进程": pid,
        "开始": start,
        "结束": end,
        "耗时秒": duration,
        "编译失败日志数": 0,
        "模型初始化期间": 0,
        "结束方式": "已完成",
    }


def activity_row(
    pid: int = PID, start: str = START, end: str = END, failures: int = 0
) -> dict:
    return {
        "进程": pid,
        "开始": start,
        "结束": end,
        "开始记录": 2 + failures,
        "明确失败": failures,
        "明确成功": 2,
        "未配对或冲突": 0,
        "时间倒序": 0,
    }


def documents(build: str = "25G450") -> tuple[dict, dict]:
    native = {
        "启动标记": BOOT,
        "系统构建": build,
        "预热缺失起点": 0,
        "照片任务缺失起点": 0,
        "预热记录": [native_row()],
        "照片任务记录": [
            native_row(start=PHOTOS_START, end=PHOTOS_END, duration=306.051)
        ],
    }
    activity = {
        "启动标记": BOOT,
        "系统构建": build,
        "按任务": {
            TASK: [activity_row()],
            PHOTOS: [activity_row(start=PHOTOS_START, end=PHOTOS_END)],
        },
    }
    return native, activity


class AcceptanceTests(unittest.TestCase):
    def test_accepts_matched_preheat_and_photos_intervals(self) -> None:
        native, activity = documents()
        report = evaluate(native, activity)
        self.assertTrue(report["通过"])
        self.assertEqual(report["任务"]["预热"]["状态"], "通过")
        self.assertEqual(report["任务"]["照片"]["状态"], "通过")
        self.assertIn("不代表驱动", report["范围"])

    def test_allows_multiple_intervals_from_one_process(self) -> None:
        native, activity = documents()
        second_start = "2026-12-26T12:40:00.000000+08:00"
        second_end = "2026-12-26T12:41:04.399000+08:00"
        native["预热记录"].append(native_row(start=second_start, end=second_end))
        activity["按任务"][TASK].append(
            activity_row(start=second_start, end=second_end)
        )
        report = evaluate(native, activity)
        self.assertTrue(report["通过"])
        self.assertEqual(report["任务"]["预热"]["匹配区间数"], 2)

    def test_allows_matching_future_build(self) -> None:
        native, activity = documents("25G5511c")
        self.assertTrue(evaluate(native, activity)["通过"])

    def test_rejects_missing_or_stale_metadata(self) -> None:
        for field, value in (("启动标记", ""), ("系统构建", "25G429")):
            with self.subTest(field=field):
                native, activity = documents()
                activity[field] = value
                self.assertFalse(evaluate(native, activity)["通过"])

    def test_rejects_cross_session(self) -> None:
        native, activity = documents()
        activity["启动标记"] = "different-session"
        report = evaluate(native, activity)
        self.assertFalse(report["通过"])
        self.assertEqual(report["任务"]["预热"]["状态"], "拒绝")

    def test_rejects_missing_task_start(self) -> None:
        native, activity = documents()
        native["照片任务缺失起点"] = 1
        self.assertFalse(evaluate(native, activity)["通过"])

    def test_rejects_pid_or_interval_mismatch(self) -> None:
        cases = (
            {"进程": PID + 1},
            {"开始": "2026-12-26T12:35:32.901234+08:00"},
            {"结束": "2026-12-26T12:36:37.300123+08:00"},
        )
        for change in cases:
            with self.subTest(change=change):
                native, activity = documents()
                activity["按任务"][TASK][0].update(change)
                report = evaluate(native, activity)
                self.assertFalse(report["通过"])
                self.assertIn(
                    "预热任务的编译区间缺失、越界或时间不匹配",
                    report["任务"]["预热"]["拒绝原因"],
                )

    def test_rejects_expired_or_incomplete_interval(self) -> None:
        native, activity = documents()
        native["照片任务记录"][0]["结束方式"] = "已确认到期"
        self.assertFalse(evaluate(native, activity)["通过"])

    def test_rejects_overlapping_task_intervals_for_same_pid(self) -> None:
        native, activity = documents()
        overlap_start = "2026-12-26T12:36:00.000000+08:00"
        overlap_end = "2026-12-26T12:37:00.000000+08:00"
        native["照片任务记录"] = [
            native_row(start=overlap_start, end=overlap_end, duration=60.0)
        ]
        activity["按任务"][PHOTOS] = [
            activity_row(start=overlap_start, end=overlap_end)
        ]
        report = evaluate(native, activity)
        self.assertFalse(report["通过"])
        self.assertTrue(
            any("区间重叠" in reason for reason in report["任务"]["照片"]["拒绝原因"])
        )

    def test_rejects_missing_and_duplicate_intervals(self) -> None:
        for field in ("预热记录", "照片任务记录"):
            with self.subTest(field=field):
                native, activity = documents()
                native[field] = []
                self.assertFalse(evaluate(native, activity)["通过"])
        native, activity = documents()
        native["预热记录"].append(native_row())
        self.assertFalse(evaluate(native, activity)["通过"])

    def test_rejects_extra_or_duplicate_activity_intervals(self) -> None:
        native, activity = documents()
        activity["按任务"][TASK].append(activity_row())
        self.assertFalse(evaluate(native, activity)["通过"])
        native, activity = documents()
        activity["按任务"][TASK][0]["开始"] = "2026-12-26T12:40:00.000000+08:00"
        self.assertFalse(evaluate(native, activity)["通过"])

    def test_rejects_no_requests_or_no_explicit_success(self) -> None:
        cases = ({"开始记录": 0, "明确成功": 0}, {"明确成功": 0})
        for changes in cases:
            with self.subTest(changes=changes):
                native, activity = documents()
                activity["按任务"][TASK][0].update(changes)
                self.assertFalse(evaluate(native, activity)["通过"])

    def test_rejects_failures_conflicts_and_omissions(self) -> None:
        cases = (
            {"明确失败": 1, "开始记录": 3},
            {"未配对或冲突": 1},
            {"时间倒序": 1},
            {"开始记录": 3},
        )
        for changes in cases:
            with self.subTest(changes=changes):
                native, activity = documents()
                activity["按任务"][TASK][0].update(changes)
                self.assertFalse(evaluate(native, activity)["通过"])

    def test_rejects_failure_count_mismatch(self) -> None:
        native, activity = documents()
        native["预热记录"][0]["编译失败日志数"] = 1
        self.assertFalse(evaluate(native, activity)["通过"])


if __name__ == "__main__":
    unittest.main()
