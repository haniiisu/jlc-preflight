"""Closed-loop unit tests for SMT Extended -> Basic Library BOM optimizer."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from jlc_preflight.bom_optimizer import (
    apply_bom_optimizations_to_eprj3,
    plan_bom_optimizations,
)

EXTENDED_BOM_SCH = """
{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","uuid":"opt-sch"}|
{"type":"WIRE","id":"w1","ticket":1}||{"net":"VCC"}|
{"type":"COMPONENT","id":"r1","ticket":1}||{"x":100,"y":100}|
{"type":"ATTR","id":"a1","ticket":1}||{"parentId":"r1","key":"Designator","value":"R1"}|
{"type":"ATTR","id":"a2","ticket":1}||{"parentId":"r1","key":"Value","value":"10kΩ"}|
{"type":"ATTR","id":"a3","ticket":1}||{"parentId":"r1","key":"Manufacturer Part","value":"0603-10K-EXT"}|
{"type":"ATTR","id":"a4","ticket":1}||{"parentId":"r1","key":"Supplier Part","value":"C999999"}|
{"type":"COMPONENT","id":"c1","ticket":1}||{"x":200,"y":100}|
{"type":"ATTR","id":"a5","ticket":1}||{"parentId":"c1","key":"Designator","value":"C1"}|
{"type":"ATTR","id":"a6","ticket":1}||{"parentId":"c1","key":"Value","value":"100nF"}|
{"type":"ATTR","id":"a7","ticket":1}||{"parentId":"c1","key":"Manufacturer Part","value":"0603-100nF"}|
{"type":"ATTR","id":"a8","ticket":1}||{"parentId":"c1","key":"Supplier Part","value":""}|
"""


class TestBomOptimizer(unittest.TestCase):
    def test_plan_apply_and_auto_recheck_clears_smt_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "opt_demo"
            (root / "sch" / "S1").mkdir(parents=True)
            (root / "sch" / "S1" / "P1.esch2").write_text(
                EXTENDED_BOM_SCH, encoding="utf-8"
            )

            plan = plan_bom_optimizations(root)
            self.assertEqual(len(plan), 2)
            by_desig = {r.designator: r for r in plan}
            self.assertEqual(by_desig["R1"].new_lcsc, "C25804")
            self.assertEqual(by_desig["C1"].new_lcsc, "C14663")
            self.assertEqual(by_desig["R1"].estimated_saving_cny, 20)

            res = apply_bom_optimizations_to_eprj3(root, plan)
            self.assertEqual(res["updated_records"], 2)
            self.assertIn("SMT-001", res["before"]["rules"])
            self.assertIn("SMT-002", res["before"]["rules"])
            # After applying V3 append-only ATTR updates, both SMT-001 and SMT-002 clear!
            self.assertNotIn("SMT-001", res["after"]["rules"])
            self.assertNotIn("SMT-002", res["after"]["rules"])


if __name__ == "__main__":
    unittest.main()
