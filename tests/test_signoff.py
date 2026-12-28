"""Unit tests for JLCPCB tape-out & SMT sign-off pack generator."""

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from jlc_preflight.signoff import build_signoff_pack, format_signoff_markdown


class TestSignoffPack(unittest.TestCase):
    def test_real_esp32c3_signoff_identifies_polarity_parts(self) -> None:
        pack = build_signoff_pack(REPO_ROOT / "examples" / "real-esp32c3-iot")
        self.assertEqual(pack.total_bom_parts, 17)
        self.assertEqual(pack.gate_decision, "CONDITIONAL_GO")
        pol_desigs = {p.designator for p in pack.polarity_items}
        # U1 (AMS1117), U2 (ESP32-C3), D1 (WS2812B), LED1 should all appear in polarity table
        for expected in ("U1", "U2", "D1", "LED1"):
            self.assertIn(expected, pol_desigs)

        md = format_signoff_markdown(pack)
        self.assertIn("嘉立创投板 / SMT 签核单", md)
        self.assertIn("极性器件 SMT 3D 方向核对表", md)

    def test_buggy_case1_is_no_go(self) -> None:
        pack = build_signoff_pack(REPO_ROOT / "examples" / "case1-esp32-typec")
        self.assertEqual(pack.gate_decision, "NO_GO")
        self.assertGreater(len(pack.blocking_issues), 0)


if __name__ == "__main__":
    unittest.main()
