"""不调用系统日志，使用合成记录检查跨启动、进程与不完整日志。"""

import json
import unittest
from unittest.mock import patch

from tools import native_preheat as audit

USER = 501
BOOT = "example"
BG = "BackgroundSystemTasks"
MODEL = "SensitiveContentAnalysisML"
DONE = f"Marking task <BGNonRepeatingSystemTask: {audit.TASK}> complete"


def event(sender: str, message: str, pid: int = 8) -> dict:
    return {
        "senderImagePath": f"/test/{sender}",
        "processImagePath": "/test/mediaanalysisd",
        "timestamp": "2026-12-26 12:35:00.000001+0800",
        "processID": pid,
        "eventMessage": message,
        "bootUUID": BOOT,
        "userID": USER,
    }


BEGIN = event(BG, audit.BEGIN)
END = event(BG, DONE)
ERROR = event("Metal", audit.FAILED)


class NativePreheatTests(unittest.TestCase):
    def test_sudo_preserves_login_user(self) -> None:
        with patch.dict(audit.os.environ, {"SUDO_UID": "501"}):
            self.assertEqual(audit.current_uid(), USER)
        with patch.dict(audit.os.environ, clear=True):
            self.assertEqual(audit.current_uid(), audit.os.getuid())

    def test_session_tag_separates_users_and_boots(self) -> None:
        tag = audit.session_tag(BOOT, USER)
        self.assertEqual(tag, audit.session_tag(BOOT.upper(), USER))
        self.assertNotEqual(tag, audit.session_tag("next", USER))
        self.assertNotEqual(tag, audit.session_tag(BOOT, USER + 1))
        self.assertNotIn(BOOT, tag)
        with self.assertRaises(ValueError):
            audit.session_tag("", USER)

    def test_complete_and_unrelated(self) -> None:
        events = [
            ERROR,
            BEGIN,
            event(MODEL, audit.MODEL_START),
            ERROR,
            event("Metal", audit.FAILED, 12),
            event(MODEL, audit.MODEL_END),
            ERROR,
            event("Other", audit.FAILED),
            END,
            ERROR,
        ]
        summary, code = audit.analyze(events)
        self.assertEqual(code, audit.HAS_ERRORS)
        self.assertEqual(summary["完整预热区间内"], 2)
        self.assertEqual(summary["未归入完整预热区间"], 3)
        self.assertEqual(summary["预热记录"][0]["模型初始化期间"], 1)

    def test_incomplete(self) -> None:
        for records in (
            [],
            [ERROR],
            [BEGIN, ERROR],
            [END],
            [BEGIN, BEGIN, END],
            [BEGIN, event(BG, DONE, 9)],
            [END, BEGIN, END],
        ):
            with self.subTest(records=records):
                self.assertEqual(audit.analyze(records)[1], audit.INCOMPLETE)

    def test_later_failures_not_attributed_to_boot(self) -> None:
        summary, code = audit.analyze([BEGIN, END, ERROR])
        self.assertEqual(code, audit.NO_ERRORS)
        self.assertEqual(summary["未归入完整预热区间"], 1)
        self.assertIsNone(summary["预热记录"][0]["模型初始化期间"])

    def test_other_users_and_boots_are_ignored(self) -> None:
        rows = [
            BEGIN,
            dict(ERROR, bootUUID="earlier"),
            dict(ERROR, userID=USER + 1),
            dict(ERROR, processImagePath="/test/other"),
            END,
            {"finished": True},
        ]
        events = audit.selected_events(map(json.dumps, rows), BOOT, USER)
        self.assertEqual(audit.analyze(events)[1], audit.NO_ERRORS)

    def test_multiple_runs(self) -> None:
        summary, code = audit.analyze([BEGIN, ERROR, END, BEGIN, END])
        self.assertEqual(code, audit.HAS_ERRORS)
        self.assertEqual([r["编译失败日志数"] for r in summary["预热记录"]], [1, 0])

    def test_expiration_is_not_completion(self) -> None:
        expired = event(BG, f"Acking task {audit.TASK} expired")
        self.assertEqual(audit.analyze([BEGIN, expired])[1], audit.INCOMPLETE)

    def test_background_work_until_ack(self) -> None:
        start = event(BG, f"Calling launch handler for {audit.PHOTOS}")
        request = event(BG, f"Received request to expire {audit.PHOTOS}")
        end = event(BG, f"Acking task {audit.PHOTOS} expired")
        summary, code = audit.analyze([BEGIN, END, start, ERROR, request, ERROR, end])
        self.assertEqual(code, audit.NO_ERRORS)
        self.assertEqual(summary["照片任务记录"][0]["编译失败日志数"], 2)
        self.assertEqual(summary["照片任务记录"][0]["结束方式"], "已确认到期")
        self.assertEqual(summary["完整预热区间内"], 0)
