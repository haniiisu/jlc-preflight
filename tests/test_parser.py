"""Unit tests for JLCEDA Pro V3 log-document parser."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from jlc_preflight.parser import parse_v3_log_text


SAMPLE_LOG = """
{"type":"DOCTYPE","id":"doc1","ticket":1}||{"docType":"SCH_PAGE","client":"c1"}|
{"type":"COMPONENT","id":"u1","ticket":1}||{"designator":"U1","value":"ESP32-S3"}|
{"type":"COMPONENT","id":"u1","ticket":3}||{"designator":"U1","value":"ESP32-S3-WROOM-1"}|
{"type":"COMPONENT","id":"u1","ticket":2}||{"designator":"U1","value":"OLD_VALUE"}|
{"type":"COMPONENT","id":"r_del","ticket":1}||{"designator":"R99","value":"10k"}|
{"type":"COMPONENT","id":"r_del","ticket":2}||""|
"""


class TestV3LogParser(unittest.TestCase):
    def test_ticket_merge_and_deletion(self) -> None:
        doc = parse_v3_log_text(SAMPLE_LOG)
        self.assertEqual(doc.doc_type, "SCH_PAGE")
        comps = doc.by_type("COMPONENT")
        self.assertEqual(len(comps), 1)
        self.assertEqual(comps[0]["value"], "ESP32-S3-WROOM-1")
        self.assertEqual(comps[0]["_ticket"], 3)


if __name__ == "__main__":
    unittest.main()
