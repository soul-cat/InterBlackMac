"""候选包的离线检查，使用合成着色器，不加载驱动。"""

import unittest

from tools import verify_candidate as candidate


def fixture() -> tuple[list[bytes], dict]:
    entries, sources = [], []
    for i in range(candidate.SOURCE_COUNT):
        text = f"kernel void k{i}() {{ air_convert__uint4(); }}".encode()
        changed = (
            text.replace(b"void k", b"void K", 1)
            if i < candidate.EXTENDED_COUNT
            else None
        )
        sources.append(changed or text)
        entries.append(
            {
                "kernel": f"k{i}",
                "length": len(text),
                "before": candidate.sha(text),
                "media_dense": candidate.sha(changed) if changed else None,
            }
        )
    return sources, {
        "driver_uuid": candidate.UUID,
        "build": candidate.BUILD,
        "shaders": entries,
    }


class CandidateTests(unittest.TestCase):
    def test_matching_set(self) -> None:
        sources, profile = fixture()
        checks = candidate.match_templates(b"\0".join(reversed(sources)), profile)
        self.assertTrue(checks["清单逐段匹配"])
        self.assertEqual(checks["修正命中"], candidate.EXTENDED_COUNT)
        self.assertEqual(
            checks["保留原文"], candidate.SOURCE_COUNT - candidate.EXTENDED_COUNT
        )

    def test_wrong_metadata(self) -> None:
        _, profile = fixture()
        for key in ("driver_uuid", "build"):
            with self.assertRaises(ValueError):
                candidate.validate_profile({**profile, key: "other"})

    def test_missing_or_duplicate(self) -> None:
        sources, profile = fixture()
        for example in (
            sources[:-1],
            sources + sources[:1],
            sources[1:] + sources[1:2],
        ):
            self.assertFalse(
                candidate.match_templates(b"\0".join(example), profile)["清单逐段匹配"]
            )

    def test_does_not_accept_changed_retained_kernel(self) -> None:
        sources, profile = fixture()
        sources[-1] = sources[-1].replace(b"void k", b"void K", 1)
        report = candidate.match_templates(b"\0".join(sources), profile)
        self.assertFalse(report["清单逐段匹配"])
        self.assertEqual(report["修正命中"], candidate.EXTENDED_COUNT)

    def test_wrong_scope(self) -> None:
        _, profile = fixture()
        profile["shaders"][0]["media_dense"] = None
        with self.assertRaises(ValueError):
            candidate.validate_profile(profile)
