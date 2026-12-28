"""Regression tests for the 3 reproducible example .eprj3 projects (T1-T3)."""

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from jlc_preflight.fixer import build_fix_plan
from jlc_preflight.reviewer import review_eprj3_dir


class TestExampleProjects(unittest.TestCase):
    def test_case1_esp32_typec(self) -> None:
        report = review_eprj3_dir(REPO_ROOT / "examples" / "case1-esp32-typec")
        rules = {f.rule_id for f in report.findings}
        for expected in ("SCH-001", "SCH-003", "SCH-004", "SCH-006", "SYNC-001", "SMT-002"):
            self.assertIn(expected, rules)
        plan = build_fix_plan(report, only_rules={"SCH-001", "SCH-004"})
        self.assertEqual([a.lcsc_part for a in plan], ["C23186", "C7519"])

    def test_case2_dcdc_power(self) -> None:
        report = review_eprj3_dir(REPO_ROOT / "examples" / "case2-dcdc-power")
        rules = {f.rule_id for f in report.findings}
        for expected in ("SCH-003", "PCB-001", "SMT-001", "SMT-002"):
            self.assertIn(expected, rules)
        self.assertNotIn("SCH-001", rules)

    def test_case3_4layer_highspeed(self) -> None:
        report = review_eprj3_dir(REPO_ROOT / "examples" / "case3-4layer-highspeed")
        rules = {f.rule_id for f in report.findings}
        for expected in ("PCB-001", "PCB-003", "SCH-004"):
            self.assertIn(expected, rules)
        # Type-C already has R1 + R2 (two 5.1kΩ resistors), so SCH-001 must NOT fire
        self.assertNotIn("SCH-001", rules)

    def test_real_gui_openable_esp32c3_iot_project(self) -> None:
        report = review_eprj3_dir(REPO_ROOT / "examples" / "real-esp32c3-iot")
        self.assertEqual(report.schematic_component_count, 17)
        self.assertEqual(report.metrics["netlist_source"], "pcb_pad_net")
        self.assertGreaterEqual(report.metrics["netlist_net_count"], 11)
        rules = {f.rule_id for f in report.findings}
        # USB_CC1 / USB_CC2 are properly pulled down to GND via 5.1kΩ -> no false positive
        self.assertNotIn("SCH-001", rules)
        for expected in ("SCH-003", "SCH-004", "SCH-006", "PCB-003"):
            self.assertIn(expected, rules)


if __name__ == "__main__":
    unittest.main()
