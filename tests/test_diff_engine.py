"""Unit tests for hardware ECO revision diff & regression guard."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from jlc_preflight.diff_engine import diff_eprj3_dirs, format_diff_markdown

OLD_SCH = """
{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","uuid":"old-sch"}|
{"type":"WIRE","id":"w1","ticket":1}||{"net":"VBUS"}|
{"type":"COMPONENT","id":"usb1","ticket":1}||{"x":100,"y":100}|
{"type":"ATTR","id":"a1","ticket":1}||{"parentId":"usb1","key":"Designator","value":"USB1"}|
{"type":"ATTR","id":"a2","ticket":1}||{"parentId":"usb1","key":"Manufacturer Part","value":"TYPE-C 16PIN"}|
{"type":"ATTR","id":"a3","ticket":1}||{"parentId":"usb1","key":"Supplier Part","value":"C2765186"}|
{"type":"COMPONENT","id":"r1","ticket":1}||{"x":150,"y":100}|
{"type":"ATTR","id":"a4","ticket":1}||{"parentId":"r1","key":"Designator","value":"R1"}|
{"type":"ATTR","id":"a5","ticket":1}||{"parentId":"r1","key":"Value","value":"5.1kΩ"}|
{"type":"ATTR","id":"a6","ticket":1}||{"parentId":"r1","key":"Supplier Part","value":"C999999"}|
"""

NEW_SCH = """
{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","uuid":"new-sch"}|
{"type":"WIRE","id":"w1","ticket":1}||{"net":"VBUS"}|
{"type":"COMPONENT","id":"usb1","ticket":1}||{"x":100,"y":100}|
{"type":"ATTR","id":"a1","ticket":1}||{"parentId":"usb1","key":"Designator","value":"USB1"}|
{"type":"ATTR","id":"a2","ticket":1}||{"parentId":"usb1","key":"Manufacturer Part","value":"TYPE-C 16PIN"}|
{"type":"ATTR","id":"a3","ticket":1}||{"parentId":"usb1","key":"Supplier Part","value":"C2765186"}|
{"type":"COMPONENT","id":"r1","ticket":1}||{"x":150,"y":100}|
{"type":"ATTR","id":"a4","ticket":1}||{"parentId":"r1","key":"Designator","value":"R1"}|
{"type":"ATTR","id":"a5","ticket":1}||{"parentId":"r1","key":"Value","value":"5.1kΩ"}|
{"type":"ATTR","id":"a6","ticket":1}||{"parentId":"r1","key":"Supplier Part","value":"C23186"}|
{"type":"COMPONENT","id":"r2","ticket":1}||{"x":180,"y":100}|
{"type":"ATTR","id":"a7","ticket":1}||{"parentId":"r2","key":"Designator","value":"R2"}|
{"type":"ATTR","id":"a8","ticket":1}||{"parentId":"r2","key":"Value","value":"5.1kΩ"}|
{"type":"ATTR","id":"a9","ticket":1}||{"parentId":"r2","key":"Supplier Part","value":"C23186"}|
{"type":"COMPONENT","id":"d1","ticket":1}||{"x":220,"y":100}|
{"type":"ATTR","id":"a10","ticket":1}||{"parentId":"d1","key":"Designator","value":"D1"}|
{"type":"ATTR","id":"a11","ticket":1}||{"parentId":"d1","key":"Manufacturer Part","value":"USBLC6-2SC6"}|
{"type":"ATTR","id":"a12","ticket":1}||{"parentId":"d1","key":"Supplier Part","value":"C7519"}|
"""


class TestEcoDiffEngine(unittest.TestCase):
    def test_detects_bom_changes_and_resolved_risks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old_dir = Path(tmp) / "rev1"
            new_dir = Path(tmp) / "rev2"
            (old_dir / "sch" / "S1").mkdir(parents=True)
            (new_dir / "sch" / "S1").mkdir(parents=True)
            (old_dir / "sch" / "S1" / "P1.esch2").write_text(OLD_SCH, encoding="utf-8")
            (new_dir / "sch" / "S1" / "P1.esch2").write_text(NEW_SCH, encoding="utf-8")

            diff = diff_eprj3_dirs(old_dir, new_dir)
            self.assertEqual([x["designator"] for x in diff.bom_added], ["D1", "R2"])
            self.assertEqual(len(diff.bom_changed), 1)
            self.assertEqual(diff.bom_changed[0].old_value, "C999999")
            self.assertEqual(diff.bom_changed[0].new_value, "C23186")
            self.assertGreater(diff.score_delta, 0)
            self.assertTrue(any("SCH-001" in r for r in diff.resolved_findings))
            self.assertTrue(any("SCH-004" in r for r in diff.resolved_findings))

            md = format_diff_markdown(diff)
            self.assertIn("ECO 差异报告", md)
            self.assertIn("SCH-001", md)


if __name__ == "__main__":
    unittest.main()
