"""Unit tests for JlcEdaBridge CLI wrapper."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from jlc_preflight.bridge import BridgeError, JlcEdaBridge


def _completed(payload: dict, returncode: int = 0) -> MagicMock:
    m = MagicMock()
    m.stdout = json.dumps(payload)
    m.stderr = ""
    m.returncode = returncode
    return m


class TestJlcEdaBridge(unittest.TestCase):
    def setUp(self) -> None:
        self.bridge = JlcEdaBridge(executable="lceda-pro")

    @patch("jlc_preflight.bridge.subprocess.run")
    def test_doctor_success(self, mock_run: MagicMock) -> None:
        mock_run.return_value = _completed(
            {"ok": True, "value": {"connected": True, "bridgeVersion": "4.1.126"}}
        )
        res = self.bridge.doctor()
        self.assertTrue(res["connected"])
        self.assertEqual(res["bridgeVersion"], "4.1.126")

    @patch("jlc_preflight.bridge.subprocess.run")
    def test_error_envelope_raises(self, mock_run: MagicMock) -> None:
        mock_run.return_value = _completed(
            {"ok": False, "error": {"code": "NO_SESSION", "message": "not found"}},
            returncode=1,
        )
        with self.assertRaises(BridgeError):
            self.bridge.doctor()

    @patch("jlc_preflight.bridge.subprocess.run")
    def test_resolve_session_picks_alive(self, mock_run: MagicMock) -> None:
        mock_run.return_value = _completed(
            {
                "ok": True,
                "value": [
                    {"sessionId": "s-dead", "status": "closed", "origin": "cli", "title": "old"},
                    {"sessionId": "s-live", "status": "alive", "origin": "user", "title": "curr"},
                ],
            }
        )
        self.assertEqual(self.bridge.resolve_session(), "s-live")

    @patch("jlc_preflight.bridge.subprocess.run")
    def test_locate_primitives_uses_stdin_for_multiline(self, mock_run: MagicMock) -> None:
        mock_run.return_value = _completed(
            {"ok": True, "value": {"selected": True, "bounds": {"x": 0}}}
        )
        res = self.bridge.locate_primitives(["p1"], domain="sch", session_id="s-live")
        self.assertTrue(res["selected"])
        call_args = mock_run.call_args.args[0]
        self.assertIn("--code-file", call_args)
        self.assertIn("-", call_args)


if __name__ == "__main__":
    unittest.main()
