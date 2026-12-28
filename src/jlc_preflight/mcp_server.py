"""Zero-dependency Model Context Protocol (MCP) stdio server for JLC-PreFlight.

Implements JSON-RPC 2.0 over stdio (supporting both newline-delimited JSON and
Content-Length framing) so Google Antigravity, Claude Code, Codex, Cursor, and
Trae can mount JLC-PreFlight as native hardware pre-flight review tools.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, TextIO

from . import __version__
from .bom_optimizer import apply_bom_optimizations_to_eprj3, plan_bom_optimizations
from .bridge import JlcEdaBridge
from .diff_engine import diff_eprj3_dirs, format_diff_markdown
from .fixer import apply_fix_plan, build_fix_plan
from .html_report import render_html_report
from .impedance import JLC_STACKUPS, build_stackup_recommendations, ipc2221_min_width_mil
from .netlist import build_netlist_from_jlceda_json
from .parser import inspect_eprj3_dir
from .reviewer import format_markdown, review_eprj3_dir
from .signoff import build_signoff_pack, format_signoff_markdown

MCP_PROTOCOL_VERSION = "2024-11-05"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "preflight_review",
        "description": "对嘉立创 EDA `.eprj3` 工程执行原理图防呆 + 网表拓扑 + PCB/DFM/SMT 双阶段终审，支持实时查立创库核算换料费。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_dir": {"type": "string", "description": "本地 .eprj3 工程文件夹路径"},
                "format": {"type": "string", "enum": ["md", "json", "html"], "default": "md"},
                "stackup": {"type": "string", "enum": list(JLC_STACKUPS.keys()), "default": "JLC04161H-3313"},
                "live_bom": {"type": "boolean", "default": False, "description": "是否通过本地 EDA 实时查询官方基础库/扩展库"},
                "live_netlist": {"type": "boolean", "default": False, "description": "是否通过本地 EDA 拉取实时原理图网表"},
                "session_id": {"type": "string", "description": "可选：指定 EDA 会话 ID"},
            },
            "required": ["project_dir"],
        },
    },
    {
        "name": "preflight_inspect",
        "description": "静态解析 `.eprj3` 工程目录，返回所有主文档、器件清单、位号及 LCSC 立创编号。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_dir": {"type": "string", "description": "本地 .eprj3 工程文件夹路径"},
            },
            "required": ["project_dir"],
        },
    },
    {
        "name": "preflight_calc_stackup",
        "description": "计算嘉立创官方免费 4/6 层标准叠层下的 50Ω/90Ω/100Ω/120Ω 推荐线宽与 IPC-2221 载流线宽。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "stackup": {"type": "string", "enum": list(JLC_STACKUPS.keys()), "default": "JLC04161H-3313"},
                "current_a": {"type": "number", "default": 2.0, "description": "目标直流电流（安培）"},
            },
        },
    },
    {
        "name": "preflight_locate",
        "description": "在当前打开的嘉立创 EDA 专业版编辑器中高亮选中并居中缩放至指定图元 ID。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "primitive_ids": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                "domain": {"type": "string", "enum": ["sch", "pcb"], "default": "sch"},
                "session_id": {"type": "string"},
            },
            "required": ["primitive_ids"],
        },
    },
    {
        "name": "preflight_fix",
        "description": "生成原理图防呆补放计划（默认 dry-run 预览；仅在用户明确确认后传 apply=true 执行实机补放并定位）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_dir": {"type": "string"},
                "rules": {"type": "array", "items": {"type": "string"}, "description": "可选：仅修复指定规则（如 SCH-001, SCH-002, SCH-004）"},
                "apply": {"type": "boolean", "default": False},
                "session_id": {"type": "string"},
            },
            "required": ["project_dir"],
        },
    },
    {
        "name": "preflight_optimize_bom",
        "description": "识别 BOM 中可替换为嘉立创 SMT 基础库的非基础/缺失料号并估算省费（默认 dry-run；apply_eprj3=true 执行 V3 追加写入并自动复检）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_dir": {"type": "string"},
                "apply_eprj3": {"type": "boolean", "default": False},
            },
            "required": ["project_dir"],
        },
    },
    {
        "name": "preflight_validate",
        "description": "调用嘉立创官方 `lceda-pro format validate` 校验 `.eprj3` 工程下全部 `.esch2/.epcb2/.epan2` 文件格式。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_dir": {"type": "string"},
                "lenient": {"type": "boolean", "default": False},
            },
            "required": ["project_dir"],
        },
    },
    {
        "name": "preflight_diff",
        "description": "对比新旧两版 `.eprj3` 工程的 BOM 变更、网表引脚连接变化及审板风险回归，生成 ECO 改版验收报告。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "old_dir": {"type": "string", "description": "旧版本 .eprj3 工程目录"},
                "new_dir": {"type": "string", "description": "新版本 .eprj3 工程目录"},
                "format": {"type": "string", "enum": ["md", "json"], "default": "md"},
            },
            "required": ["old_dir", "new_dir"],
        },
    },
    {
        "name": "preflight_signoff",
        "description": "生成嘉立创投板/SMT 签核单（GO/NO_GO 放行结论、全部极性器件 3D 方向核对表及投板前必查清单）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_dir": {"type": "string", "description": "本地 .eprj3 工程文件夹路径"},
                "format": {"type": "string", "enum": ["md", "json"], "default": "md"},
            },
            "required": ["project_dir"],
        },
    },
]


def dispatch_tool(name: str, arguments: dict[str, Any] | None = None) -> str:
    """Execute a named MCP tool and return a UTF-8 text payload."""
    args = arguments or {}

    if name == "preflight_inspect":
        return json.dumps(inspect_eprj3_dir(args["project_dir"]), ensure_ascii=False, indent=2)

    if name == "preflight_review":
        project_dir = args["project_dir"]
        live_bom = None
        live_netlist = None
        if args.get("live_bom") or args.get("live_netlist"):
            bridge = JlcEdaBridge()
            sid = args.get("session_id")
            if args.get("live_bom"):
                prelim = inspect_eprj3_dir(project_dir)
                lcsc_ids = sorted(
                    {
                        c["lcsc_part"].upper()
                        for doc in prelim["documents"]
                        if doc["doc_type"] == "SCH_PAGE"
                        for c in doc["components"]
                        if c.get("add_into_bom") and c.get("lcsc_part")
                    }
                )
                live_bom = bridge.lookup_lcsc_parts(lcsc_ids, session_id=sid)
            if args.get("live_netlist"):
                raw_nl = bridge.get_schematic_netlist(session_id=sid, fmt="JLCEDA")
                live_netlist = build_netlist_from_jlceda_json(raw_nl)

        report = review_eprj3_dir(
            project_dir,
            live_bom_info=live_bom,
            netlist=live_netlist,
            stackup_code=str(args.get("stackup") or "JLC04161H-3313"),
        )
        fmt = str(args.get("format") or "md")
        if fmt == "json":
            return json.dumps(report.to_dict(), ensure_ascii=False, indent=2)
        if fmt == "html":
            return render_html_report(report)
        return format_markdown(report)

    if name == "preflight_calc_stackup":
        stackup = str(args.get("stackup") or "JLC04161H-3313")
        current_a = float(args.get("current_a", 2.0))
        info = build_stackup_recommendations({"USB_DP", "USB_DM", "ETH_TXP", "RF_ANT"}, stackup_code=stackup)
        info["requested_current_a"] = current_a
        info["min_trace_width_1oz_dt10c_mil"] = ipc2221_min_width_mil(current_a, copper_oz=1.0, delta_t_c=10.0)
        info["min_trace_width_1oz_dt20c_mil"] = ipc2221_min_width_mil(current_a, copper_oz=1.0, delta_t_c=20.0)
        return json.dumps(info, ensure_ascii=False, indent=2)

    if name == "preflight_locate":
        bridge = JlcEdaBridge()
        res = bridge.locate_primitives(
            list(args["primitive_ids"]),
            domain=str(args.get("domain") or "sch"),
            session_id=args.get("session_id"),
        )
        return json.dumps(res, ensure_ascii=False, indent=2)

    if name == "preflight_fix":
        report = review_eprj3_dir(args["project_dir"])
        only = set(args["rules"]) if args.get("rules") else None
        plan = build_fix_plan(report, only_rules=only)
        if not args.get("apply", False):
            return json.dumps(
                {
                    "mode": "dry-run",
                    "action_count": len(plan),
                    "actions": [a.to_dict() for a in plan],
                },
                ensure_ascii=False,
                indent=2,
            )
        bridge = JlcEdaBridge()
        res = apply_fix_plan(bridge, plan, session_id=args.get("session_id"))
        return json.dumps({"mode": "applied", **res}, ensure_ascii=False, indent=2)

    if name == "preflight_optimize_bom":
        plan = plan_bom_optimizations(args["project_dir"])
        if not args.get("apply_eprj3", False):
            return json.dumps(
                {
                    "mode": "dry-run",
                    "replacement_count": len(plan),
                    "estimated_saving_cny": sum(r.estimated_saving_cny for r in plan),
                    "replacements": [r.to_dict() for r in plan],
                },
                ensure_ascii=False,
                indent=2,
            )
        res = apply_bom_optimizations_to_eprj3(args["project_dir"], plan)
        return json.dumps({"mode": "applied-and-rechecked", **res}, ensure_ascii=False, indent=2)

    if name == "preflight_validate":
        bridge = JlcEdaBridge()
        root = Path(args["project_dir"]).resolve()
        files = [
            p
            for p in sorted(root.rglob("*"))
            if p.is_file() and p.suffix.lower() in (".esch2", ".epcb2", ".epan2")
        ]
        results = []
        all_ok = True
        for p in files:
            r = bridge.validate_eprj3_file(str(p), lenient=bool(args.get("lenient", False)))
            ok = bool(r.get("ok", False))
            if not ok:
                all_ok = False
            results.append({"file": p.relative_to(root).as_posix(), "ok": ok, "summary": r.get("summary", {})})
        return json.dumps({"ok": all_ok, "project_dir": str(root), "files": results}, ensure_ascii=False, indent=2)

    if name == "preflight_diff":
        diff = diff_eprj3_dirs(args["old_dir"], args["new_dir"])
        if str(args.get("format") or "md") == "json":
            return json.dumps(diff.to_dict(), ensure_ascii=False, indent=2)
        return format_diff_markdown(diff)

    if name == "preflight_signoff":
        pack = build_signoff_pack(args["project_dir"])
        if str(args.get("format") or "md") == "json":
            return json.dumps(pack.to_dict(), ensure_ascii=False, indent=2)
        return format_signoff_markdown(pack)

    raise ValueError(f"Unknown tool: {name}")


def handle_rpc_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Process a single JSON-RPC 2.0 MCP message and return a response dict (or None for notifications)."""
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    # Notifications have no id and require no response
    if req_id is None and method in ("notifications/initialized", "notifications/cancelled"):
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "jlc-preflight", "version": __version__},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        tool_name = str(params.get("name") or "")
        tool_args = params.get("arguments") or {}
        try:
            text = dispatch_tool(tool_name, tool_args)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": text}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Error: {exc}"}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_stdio(in_stream: TextIO = sys.stdin, out_stream: TextIO = sys.stdout) -> int:
    """Run the MCP JSON-RPC 2.0 server loop over stdio (newline-delimited JSON)."""
    for raw_line in in_stream:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(msg, dict):
            continue
        resp = handle_rpc_message(msg)
        if resp is not None:
            out_stream.write(json.dumps(resp, ensure_ascii=False) + "\n")
            out_stream.flush()
    return 0
