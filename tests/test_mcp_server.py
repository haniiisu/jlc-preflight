"""Unit tests for JLC-PreFlight zero-dependency MCP stdio server."""

import io
import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from jlc_preflight.mcp_server import handle_rpc_message, serve_stdio


class TestMcpServer(unittest.TestCase):
    def test_initialize_and_tools_list(self) -> None:
        init_resp = handle_rpc_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertIsNotNone(init_resp)
        assert init_resp is not None
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "jlc-preflight")

        notif = handle_rpc_message({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.assertIsNone(notif)

        list_resp = handle_rpc_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert list_resp is not None
        names = [t["name"] for t in list_resp["result"]["tools"]]
        for expected in (
            "preflight_review",
            "preflight_inspect",
            "preflight_calc_stackup",
            "preflight_locate",
            "preflight_fix",
            "preflight_optimize_bom",
            "preflight_validate",
        ):
            self.assertIn(expected, names)

    def test_stdio_tool_call_review_and_stackup(self) -> None:
        reqs = [
            {"jsonrpc": "2.0", "id": 1, "method": "ping"},
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "preflight_review",
                    "arguments": {
                        "project_dir": str(REPO_ROOT / "examples" / "case1-esp32-typec"),
                        "format": "json",
                    },
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "preflight_calc_stackup",
                    "arguments": {"stackup": "JLC04161H-3313", "current_a": 2.0},
                },
            },
        ]
        in_buf = io.StringIO("\n".join(json.dumps(r) for r in reqs) + "\n")
        out_buf = io.StringIO()
        rc = serve_stdio(in_buf, out_buf)
        self.assertEqual(rc, 0)

        resps = [json.loads(line) for line in out_buf.getvalue().splitlines() if line.strip()]
        self.assertEqual(len(resps), 3)
        self.assertEqual(resps[0]["result"], {})

        review_text = resps[1]["result"]["content"][0]["text"]
        review_data = json.loads(review_text)
        self.assertFalse(resps[1]["result"]["isError"])
        self.assertEqual(review_data["project_name"], "case1-esp32-typec")

        stackup_data = json.loads(resps[2]["result"]["content"][0]["text"])
        self.assertEqual(stackup_data["stackup"]["code"], "JLC04161H-3313")


if __name__ == "__main__":
    unittest.main()
