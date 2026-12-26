"""Unit tests for JLCEDA Pro V3 log-document parser."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from jlc_preflight.parser import parse_v3_log_stream, parse_v3_log_text


SAMPLE_MULTI_SECTION_LOG = """
{"type":"DOCHEAD","ticket":1}||{"docType":"SYMBOL","uuid":"sym-1"}|
{"type":"ATTR","id":"sym_a1","ticket":1}||{"parentId":"","key":"Symbol","value":"USB-C"}|
{"type":"DOCHEAD","ticket":10}||{"docType":"SCH_PAGE","uuid":"sch-1"}|
{"type":"COMPONENT","id":"u1","ticket":1}||{"x":100,"y":200,"rotation":0}|
{"type":"ATTR","id":"a1","ticket":1}||{"parentId":"u1","key":"Designator","value":"U1"}|
{"type":"ATTR","id":"a2","ticket":1}||{"parentId":"u1","key":"Manufacturer Part","value":"ESP32-C3"}|
{"type":"ATTR","id":"a2","ticket":3}||{"parentId":"u1","key":"Manufacturer Part","value":"ESP32-C3-MINI-1"}|
{"type":"ATTR","id":"a2","ticket":2}||{"parentId":"u1","key":"Manufacturer Part","value":"STALE"}|
{"type":"ATTR","id":"a3","ticket":1}||{"parentId":"u1","key":"Supplier Part","value":"C2838502"}|
{"type":"COMPONENT","id":"r_del","ticket":1}||{"x":0,"y":0}|
{"type":"COMPONENT","id":"r_del","ticket":2}||""|
"""


class TestV3LogParser(unittest.TestCase):
    def test_multi_section_stream_and_primary_selection(self) -> None:
        sections = parse_v3_log_stream(SAMPLE_MULTI_SECTION_LOG)
        self.assertEqual(len(sections), 2)
        self.assertEqual(sections[0].doc_type, "SYMBOL")
        self.assertEqual(sections[1].doc_type, "SCH_PAGE")

        primary = parse_v3_log_text(SAMPLE_MULTI_SECTION_LOG)
        self.assertEqual(primary.doc_type, "SCH_PAGE")
        self.assertEqual(primary.uuid, "sch-1")

    def test_component_attr_merge_and_deletion(self) -> None:
        primary = parse_v3_log_text(SAMPLE_MULTI_SECTION_LOG)
        comps = primary.extract_components()
        self.assertEqual(len(comps), 1)
        self.assertEqual(comps[0].designator, "U1")
        self.assertEqual(comps[0].manufacturer_part, "ESP32-C3-MINI-1")
        self.assertEqual(comps[0].lcsc_part, "C2838502")


if __name__ == "__main__":
    unittest.main()
