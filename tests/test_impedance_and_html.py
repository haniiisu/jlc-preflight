"""Unit tests for JLC stackup impedance calculator & interactive HTML dashboard."""

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from jlc_preflight.html_report import compute_readiness_score, render_html_report
from jlc_preflight.impedance import (
    JLC_STACKUPS,
    build_stackup_recommendations,
    ipc2221_ampacity_a,
    ipc2221_min_width_mil,
    solve_diff_width_mil,
    solve_single_ended_width_mil,
)
from jlc_preflight.reviewer import review_eprj3_dir


class TestImpedanceAndHtml(unittest.TestCase):
    def test_jlc_stackup_impedance_physical_bounds(self) -> None:
        s3313 = JLC_STACKUPS["JLC04161H-3313"]
        w50 = solve_single_ended_width_mil(s3313, 50.0)
        w90 = solve_diff_width_mil(s3313, 90.0, spacing_mil=6.0)
        self.assertTrue(5.0 <= w50 <= 9.5, f"Unexpected 3313 50ohm width: {w50}")
        self.assertTrue(4.0 <= w90 <= 8.5, f"Unexpected 3313 90ohm diff width: {w90}")

        s7628 = JLC_STACKUPS["JLC04161H-7628"]
        w50_7628 = solve_single_ended_width_mil(s7628, 50.0)
        self.assertGreater(w50_7628, w50)

    def test_ipc2221_forward_inverse_consistency(self) -> None:
        w_2a = ipc2221_min_width_mil(2.0, copper_oz=1.0, delta_t_c=10.0)
        i_check = ipc2221_ampacity_a(w_2a, copper_oz=1.0, delta_t_c=10.0)
        self.assertAlmostEqual(i_check, 2.0, delta=0.05)

    def test_stackup_detection_and_html_dashboard(self) -> None:
        recs = build_stackup_recommendations({"USB_DP", "USB_DM", "ETH_TXP", "RF_ANT"})
        buses = [r["bus"] for r in recs["detected_high_speed_rules"]]
        self.assertIn("USB 2.0 差分", buses)
        self.assertIn("射频 / 天线单端", buses)

        report = review_eprj3_dir(REPO_ROOT / "examples" / "case1-esp32-typec")
        score = compute_readiness_score(report)
        self.assertTrue(0 <= score <= 100)

        html_out = render_html_report(report, ai_summary="测试 AI 深度改版建议")
        self.assertIn("<!DOCTYPE html>", html_out)
        self.assertIn("JLC-PreFlight 打板前终审仪表盘", html_out)
        self.assertIn("测试 AI 深度改版建议", html_out)
        self.assertIn("#嘉立创EDA AI生态热身赛", html_out)


if __name__ == "__main__":
    unittest.main()
