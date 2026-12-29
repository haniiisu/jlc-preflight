"""Unit tests for zero-dependency local Web Workbench API dispatcher."""

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from jlc_preflight.web_ui import WORKBENCH_HTML, discover_projects, handle_api


class TestWebUi(unittest.TestCase):
    def test_workbench_html_and_project_discovery(self) -> None:
        self.assertIn("JLC-PreFlight 本地可视化审板工作台", WORKBENCH_HTML)
        projects = discover_projects()
        self.assertTrue(any("real-esp32c3-iot" in p["path"] for p in projects))

    def test_api_review_stackup_signoff_diff(self) -> None:
        proj = str(REPO_ROOT / "examples" / "real-esp32c3-iot")

        code, rev = handle_api("/api/review", {"project_dir": proj, "stackup": "JLC04161H-3313"})
        self.assertEqual(code, 200)
        self.assertTrue(rev["ok"])
        self.assertEqual(rev["report"]["schematic_component_count"], 17)

        code, st = handle_api("/api/stackup", {"stackup": "JLC04161H-3313", "current_a": 2.5})
        self.assertEqual(code, 200)
        self.assertTrue(st["ok"])
        self.assertGreater(st["data"]["min_trace_width_1oz_dt10c_mil"], 30.0)

        code, sg = handle_api("/api/signoff", {"project_dir": proj})
        self.assertEqual(code, 200)
        self.assertEqual(sg["signoff"]["gate_decision"], "CONDITIONAL_GO")

        code, df = handle_api(
            "/api/diff",
            {
                "old_dir": str(REPO_ROOT / "examples" / "case1-esp32-typec"),
                "new_dir": proj,
            },
        )
        self.assertEqual(code, 200)
        self.assertTrue(df["ok"])


if __name__ == "__main__":
    unittest.main()
