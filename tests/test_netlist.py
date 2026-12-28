"""Unit tests for pin-to-net topology engine and net-level hardware checks."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from jlc_preflight.netlist import build_netlist_from_jlceda_json
from jlc_preflight.reviewer import review_eprj3_dir


TOPO_SCH = """
{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","uuid":"topo-sch"}|
{"type":"COMPONENT","id":"usb1","ticket":1}||{"x":100,"y":100}|
{"type":"ATTR","id":"a1","ticket":1}||{"parentId":"usb1","key":"Designator","value":"USB1"}|
{"type":"ATTR","id":"a2","ticket":1}||{"parentId":"usb1","key":"Manufacturer Part","value":"TYPE-C 16PIN"}|
{"type":"ATTR","id":"a3","ticket":1}||{"parentId":"usb1","key":"Supplier Part","value":"C2765186"}|
{"type":"COMPONENT","id":"r1","ticket":1}||{"x":150,"y":100}|
{"type":"ATTR","id":"a4","ticket":1}||{"parentId":"r1","key":"Designator","value":"R1"}|
{"type":"ATTR","id":"a5","ticket":1}||{"parentId":"r1","key":"Value","value":"5.1kΩ"}|
{"type":"ATTR","id":"a6","ticket":1}||{"parentId":"r1","key":"Supplier Part","value":"C23186"}|
{"type":"COMPONENT","id":"r2","ticket":1}||{"x":170,"y":100}|
{"type":"ATTR","id":"a7","ticket":1}||{"parentId":"r2","key":"Designator","value":"R2"}|
{"type":"ATTR","id":"a8","ticket":1}||{"parentId":"r2","key":"Value","value":"5.1kΩ"}|
{"type":"ATTR","id":"a9","ticket":1}||{"parentId":"r2","key":"Supplier Part","value":"C23186"}|
{"type":"COMPONENT","id":"r3","ticket":1}||{"x":220,"y":100}|
{"type":"ATTR","id":"a10","ticket":1}||{"parentId":"r3","key":"Designator","value":"R3"}|
{"type":"ATTR","id":"a11","ticket":1}||{"parentId":"r3","key":"Value","value":"4.7kΩ"}|
{"type":"ATTR","id":"a12","ticket":1}||{"parentId":"r3","key":"Supplier Part","value":"C22837"}|
{"type":"COMPONENT","id":"u1","ticket":1}||{"x":300,"y":100}|
{"type":"ATTR","id":"a13","ticket":1}||{"parentId":"u1","key":"Designator","value":"U1"}|
{"type":"ATTR","id":"a14","ticket":1}||{"parentId":"u1","key":"Manufacturer Part","value":"STM32F103C8T6"}|
{"type":"ATTR","id":"a15","ticket":1}||{"parentId":"u1","key":"Supplier Part","value":"C8734"}|
{"type":"COMPONENT","id":"c1","ticket":1}||{"x":350,"y":100}|
{"type":"ATTR","id":"a16","ticket":1}||{"parentId":"c1","key":"Designator","value":"C1"}|
{"type":"ATTR","id":"a17","ticket":1}||{"parentId":"c1","key":"Value","value":"100nF"}|
{"type":"ATTR","id":"a18","ticket":1}||{"parentId":"c1","key":"Supplier Part","value":"C14663"}|
"""


class TestNetlistTopology(unittest.TestCase):
    def test_catches_unwired_cc_wrong_i2c_pullup_and_uncoupled_rail(self) -> None:
        # Even though R1 & R2 (two 5.1k) and C1 (100nF) exist in BOM,
        # topology shows:
        # - USB1 CC2 is NOT connected to R2 (R2 is on UNRELATED net)
        # - I2C_SDA has R3 pulled to GND instead of 3V3!
        # - U1 uses 1V8 rail with NO 100nF cap (C1 is only on 3V3)
        jlceda_netlist = json.dumps(
            {
                "components": [
                    {"designator": "USB1", "pins": {"A5": "USB_CC1", "B5": "USB_CC2", "A1": "GND"}},
                    {"designator": "R1", "pins": {"1": "USB_CC1", "2": "GND"}},
                    {"designator": "R2", "pins": {"1": "SOME_OTHER_NET", "2": "GND"}},
                    {"designator": "R3", "pins": {"1": "I2C_SDA", "2": "GND"}},
                    {"designator": "U1", "pins": {"1": "3V3", "2": "1V8", "3": "GND", "4": "I2C_SDA"}},
                    {"designator": "C1", "pins": {"1": "3V3", "2": "GND"}},
                ]
            }
        )
        netlist = build_netlist_from_jlceda_json(jlceda_netlist)
        self.assertEqual(netlist.source, "jlceda_netlist_json")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "topo_demo"
            (root / "sch" / "S1").mkdir(parents=True)
            (root / "sch" / "S1" / "P1.esch2").write_text(TOPO_SCH, encoding="utf-8")

            report = review_eprj3_dir(root, netlist=netlist)
            by_rule = {f.rule_id: f for f in report.findings}

            self.assertIn("SCH-001", by_rule)
            self.assertIn("USB_CC2", by_rule["SCH-001"].detail)
            self.assertIn("SCH-002", by_rule)
            self.assertIn("I2C_SDA", by_rule["SCH-002"].detail)
            self.assertIn("SCH-003", by_rule)
            self.assertIn("1V8", by_rule["SCH-003"].detail)

    def test_passes_when_topology_is_properly_connected(self) -> None:
        jlceda_netlist = json.dumps(
            {
                "components": [
                    {"designator": "USB1", "pins": {"A5": "USB_CC1", "B5": "USB_CC2", "A1": "GND"}},
                    {"designator": "R1", "pins": {"1": "USB_CC1", "2": "GND"}},
                    {"designator": "R2", "pins": {"1": "USB_CC2", "2": "GND"}},
                    {"designator": "R3", "pins": {"1": "I2C_SDA", "2": "3V3"}},
                    {"designator": "U1", "pins": {"1": "3V3", "2": "GND", "3": "I2C_SDA"}},
                    {"designator": "C1", "pins": {"1": "3V3", "2": "GND"}},
                ]
            }
        )
        netlist = build_netlist_from_jlceda_json(jlceda_netlist)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "topo_good"
            (root / "sch" / "S1").mkdir(parents=True)
            (root / "sch" / "S1" / "P1.esch2").write_text(TOPO_SCH, encoding="utf-8")

            report = review_eprj3_dir(root, netlist=netlist)
            rules = {f.rule_id for f in report.findings}
            self.assertNotIn("SCH-001", rules)
            self.assertNotIn("SCH-002", rules)
            self.assertNotIn("SCH-003", rules)


if __name__ == "__main__":
    unittest.main()
