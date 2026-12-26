"""Unit tests for dual-stage Pre-Flight Review Engine."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from jlc_preflight.reviewer import format_markdown, review_eprj3_dir


BUGGY_SCH = """
{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","uuid":"sch-bug"}|
{"type":"COMPONENT","id":"usb1","ticket":1}||{"x":100,"y":100}|
{"type":"ATTR","id":"a1","ticket":1}||{"parentId":"usb1","key":"Designator","value":"USB1"}|
{"type":"ATTR","id":"a2","ticket":1}||{"parentId":"usb1","key":"Manufacturer Part","value":"TYPE-C 16PIN"}|
{"type":"ATTR","id":"a3","ticket":1}||{"parentId":"usb1","key":"Supplier Part","value":"C2765186"}|
{"type":"COMPONENT","id":"u1","ticket":1}||{"x":200,"y":100}|
{"type":"ATTR","id":"a4","ticket":1}||{"parentId":"u1","key":"Designator","value":"U1"}|
{"type":"ATTR","id":"a5","ticket":1}||{"parentId":"u1","key":"Manufacturer Part","value":"ESP32-C3"}|
{"type":"ATTR","id":"a6","ticket":1}||{"parentId":"u1","key":"Supplier Part","value":""}|
{"type":"COMPONENT","id":"j_dc","ticket":1}||{"x":50,"y":50}|
{"type":"ATTR","id":"a7","ticket":1}||{"parentId":"j_dc","key":"Designator","value":"J1"}|
{"type":"ATTR","id":"a8","ticket":1}||{"parentId":"j_dc","key":"Manufacturer Part","value":"DC-005"}|
{"type":"ATTR","id":"a9","ticket":1}||{"parentId":"j_dc","key":"Supplier Part","value":"C381116"}|
{"type":"WIRE","id":"w1","ticket":1}||{"net":"I2C_SDA"}|
{"type":"WIRE","id":"w2","ticket":1}||{"net":"I2C_SCL"}|
"""

BUGGY_PCB = """
{"type":"DOCHEAD","ticket":1}||{"docType":"PCB","uuid":"pcb-bug"}|
{"type":"COMPONENT","id":"p_usb1","ticket":1}||{"x":10,"y":10}|
{"type":"ATTR","id":"pa1","ticket":1}||{"parentId":"p_usb1","key":"Designator","value":"USB1"}|
{"type":"PAD_NET","id":"pn1","ticket":1}||{"padNet":"VBUS"}|
{"type":"PAD","id":"pad1","ticket":1}||{"layerId":1,"x":100,"y":100}|
{"type":"TEXT","id":"txt1","ticket":1}||{"layerId":3,"x":105,"y":102,"text":"USB1"}|
{"type":"VIA","id":"v1","ticket":1}||{"holeDiameter":8.0,"diameter":16.0}|
{"type":"LAYER_PHYS","id":"lp1","ticket":1}||{"material":"","thickness":0}|
{"type":"LAYER_PHYS","id":"lp2","ticket":1}||{"material":"","thickness":0}|
{"type":"LAYER_PHYS","id":"lp3","ticket":1}||{"material":"","thickness":0}|
{"type":"LAYER_PHYS","id":"lp4","ticket":1}||{"material":"","thickness":0}|
"""


class TestReviewer(unittest.TestCase):
    def test_detects_all_schematic_pcb_sync_and_smt_defects(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "demo_buggy"
            (root / "sch" / "S1").mkdir(parents=True)
            (root / "pcb").mkdir(parents=True)
            (root / "sch" / "S1" / "P1.esch2").write_text(BUGGY_SCH, encoding="utf-8")
            (root / "pcb" / "PCB1.epcb2").write_text(BUGGY_PCB, encoding="utf-8")

            report = review_eprj3_dir(
                root,
                live_bom_info={
                    "C2765186": {"found": True, "partClass": "Extended Part"},
                    "C381116": {"found": True, "partClass": "Basic Part"},
                },
            )
            rule_ids = {f.rule_id for f in report.findings}

            self.assertIn("SCH-001", rule_ids)   # missing 5.1k CC resistors
            self.assertIn("SCH-002", rule_ids)   # missing I2C pull-ups
            self.assertIn("SCH-003", rule_ids)   # missing 100nF decoupling
            self.assertIn("SCH-004", rule_ids)   # missing USB ESD
            self.assertIn("SCH-007", rule_ids)   # missing DC reverse polarity guard
            self.assertIn("SYNC-001", rule_ids)  # U1/J1 missing on PCB
            self.assertIn("PCB-001", rule_ids)   # unrouted PCB
            self.assertIn("PCB-002", rule_ids)   # small via drill < 0.3mm
            self.assertIn("PCB-003", rule_ids)   # unset 4L stackup
            self.assertIn("PCB-004", rule_ids)   # silkscreen on pad
            self.assertIn("SMT-001", rule_ids)   # U1 missing LCSC Cxxxx
            self.assertIn("SMT-002", rule_ids)   # live BOM extended fee

            self.assertEqual(report.metrics["bom_source"], "live_lcsc_api")
            self.assertEqual(report.metrics["bom_basic_count"], 1)
            self.assertEqual(report.metrics["bom_extended_count"], 1)
            self.assertEqual(report.metrics["estimated_extended_fee_cny"], 20)

            md = format_markdown(report)
            self.assertIn("嘉立创 SMT 在线核算", md)
            self.assertIn("¥20", md)


if __name__ == "__main__":
    unittest.main()
