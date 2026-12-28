"""Unit tests for confirmation-gated schematic fixer."""

import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from jlc_preflight.fixer import apply_fix_plan, build_fix_plan
from jlc_preflight.reviewer import Finding, ReviewReport


class TestFixer(unittest.TestCase):
    def _sample_report(self) -> ReviewReport:
        return ReviewReport(
            project_dir="/tmp/demo",
            project_name="demo",
            findings=[
                Finding(
                    rule_id="SCH-001",
                    stage="schematic",
                    severity="CRITICAL",
                    title="Missing Type-C CC resistors",
                    detail="...",
                    suggestion="...",
                    designators=["USB1"],
                ),
                Finding(
                    rule_id="SCH-002",
                    stage="schematic",
                    severity="WARNING",
                    title="Missing I2C pull-ups",
                    detail="...",
                    suggestion="...",
                    designators=["U2"],
                ),
                Finding(
                    rule_id="SCH-004",
                    stage="schematic",
                    severity="WARNING",
                    title="Missing USB ESD",
                    detail="...",
                    suggestion="...",
                    designators=["USB1"],
                ),
            ],
        )

    def test_build_fix_plan_and_rule_filter(self) -> None:
        report = self._sample_report()
        full_plan = build_fix_plan(report)
        self.assertEqual([a.rule_id for a in full_plan], ["SCH-001", "SCH-002", "SCH-004"])
        self.assertEqual(full_plan[0].lcsc_part, "C23186")
        self.assertEqual(full_plan[0].quantity, 2)
        self.assertEqual(full_plan[1].lcsc_part, "C22837")
        self.assertEqual(full_plan[1].quantity, 2)
        self.assertEqual(full_plan[2].lcsc_part, "C7519")

        filtered = build_fix_plan(report, only_rules={"SCH-004"})
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0].rule_id, "SCH-004")

    def test_apply_fix_plan_calls_bridge_and_locates(self) -> None:
        report = self._sample_report()
        plan = build_fix_plan(report, only_rules={"SCH-004"})
        bridge = MagicMock()
        bridge.place_schematic_part_by_lcsc.return_value = {
            "primitiveId": "e999",
            "designator": "D?",
            "lcscPart": "C7519",
        }
        bridge.locate_primitives.return_value = {"selected": True}

        res = apply_fix_plan(bridge, plan, session_id="s1")
        self.assertEqual(res["applied_count"], 1)
        bridge.place_schematic_part_by_lcsc.assert_called_once()
        bridge.locate_primitives.assert_called_once_with(
            ["e999"], domain="sch", session_id="s1"
        )
        bridge.toast.assert_called_once()


if __name__ == "__main__":
    unittest.main()
