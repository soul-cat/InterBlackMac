"""OpenCore 信任组件准备的合成回归，不操作 ESP。"""

import copy
import unittest

from tools import prepare_system_port as port


class PrepareSystemPortTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = {
            "Kernel": {
                "Add": [
                    {"BundlePath": "Lilu.kext"},
                    {"BundlePath": "WhateverGreen.kext"},
                ]
            }
        }

    def test_inserts_after_lilu(self) -> None:
        changed = port.add_anchors(self.config)
        self.assertEqual(changed, 1)
        names = [entry["BundlePath"] for entry in self.config["Kernel"]["Add"]]
        self.assertEqual(
            names, ["Lilu.kext", port.ANCHOR, port.INJECTOR, "WhateverGreen.kext"]
        )
        self.assertEqual(self.config["Kernel"]["Add"][2]["ExecutablePath"], "")

    def test_preserves_existing_entries(self) -> None:
        before = copy.deepcopy(self.config)
        port.add_anchors(self.config)
        self.assertEqual(self.config["Kernel"]["Add"][0], before["Kernel"]["Add"][0])
        self.assertEqual(self.config["Kernel"]["Add"][-1], before["Kernel"]["Add"][-1])

    def test_rejects_duplicate(self) -> None:
        port.add_anchors(self.config)
        with self.assertRaises(ValueError):
            port.add_anchors(self.config)


if __name__ == "__main__":
    unittest.main()
