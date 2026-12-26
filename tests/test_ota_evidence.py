"""检查同一启动、旧回执和其他数据卷不能成为升级成功证据。"""

import unittest
from datetime import datetime

from tools import ota_evidence as ota


def sample(marker: str, day: int) -> dict:
    return {
        "采集时间": f"2026-12-{day:02d}T05:00:00+00:00",
        "数据卷标记": "same-data",
        "系统构建": marker,
        "启动标记": marker,
        "快照标记": marker,
        "启动自只读快照": True,
        "启动快照封印": True,
        "系统更新记录": [f"2026-12-{day:02d}T04:30:00+00:00"],
        "已加载内核驱动": {ota.ICL: "v", ota.FRAMEBUFFER: "v"},
        "系统ICL映像UUID": "example",
    }


class OTATests(unittest.TestCase):
    def test_matching_evidence(self) -> None:
        self.assertTrue(
            all(ota.changes(sample("before", 1), sample("after", 2)).values())
        )

    def test_missing_transition_not_accepted(self) -> None:
        before = sample("before", 1)
        missing = {
            "数据卷标记": "different",
            "系统构建": "before",
            "启动标记": "before",
            "快照标记": "before",
            "系统更新记录": [],
            "启动自只读快照": False,
            "启动快照封印": False,
            "已加载内核驱动": {ota.ICL: "v"},
            "系统ICL映像UUID": None,
        }
        for key, value in missing.items():
            with self.subTest(field=key):
                after = sample("after", 2)
                after[key] = value
                self.assertFalse(all(ota.changes(before, after).values()))

    def test_stale_and_future_receipts(self) -> None:
        for day in ("01", "03"):
            after = sample("after", 2)
            after["系统更新记录"] = [f"2026-12-{day}T03:00:00+00:00"]
            self.assertFalse(all(ota.changes(sample("before", 1), after).values()))

    def test_filter_mismatched_receipts(self) -> None:
        row = {
            "displayName": "macOS 26.7.5",
            "displayVersion": "26.7.5",
            "processName": "softwareupdated",
            "date": datetime(2026, 12, 23),
        }
        entries = [
            row,
            dict(row, processName="Installer"),
            dict(row, displayVersion="26.7.4"),
            dict(row, displayName="Safari"),
        ]
        self.assertEqual(ota.receipts(entries, "26.7.5"), ["2026-12-23T00:00:00+00:00"])
