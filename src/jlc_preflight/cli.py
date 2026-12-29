"""CLI entry point for JLC-PreFlight."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from .ai_agent import VENDOR_PRESETS, run_ai_review
from .bom_optimizer import apply_bom_optimizations_to_eprj3, plan_bom_optimizations
from .bridge import BridgeError, JlcEdaBridge
from .diff_engine import diff_eprj3_dirs, format_diff_markdown
from .fixer import apply_fix_plan, build_fix_plan
from .html_report import render_html_report
from .impedance import JLC_STACKUPS, build_stackup_recommendations, ipc2221_min_width_mil
from .mcp_server import serve_stdio
from .netlist import build_netlist_from_jlceda_json
from .parser import inspect_eprj3_dir
from .reviewer import format_markdown, review_eprj3_dir
from .signoff import build_signoff_pack, format_signoff_markdown
from .web_ui import serve_web_ui


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="jlc-preflight",
        description="JLCEDA Pro Pre-Flight Schematic & PCB Review CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    inspect_cmd = sub.add_parser("inspect", help="Inspect an unpacked .eprj3 folder")
    inspect_cmd.add_argument("project_dir", type=Path, help="Path to .eprj3 directory")

    review_cmd = sub.add_parser(
        "review",
        help="Run Stage 1 (Schematic) + Stage 2 (PCB/DFM/SMT) pre-flight review",
    )
    review_cmd.add_argument("project_dir", type=Path, help="Path to .eprj3 directory")
    review_cmd.add_argument(
        "--format",
        choices=("md", "json", "html"),
        default="md",
        help="Output format (default: md; use html for interactive dashboard)",
    )
    review_cmd.add_argument(
        "--stackup",
        choices=tuple(JLC_STACKUPS.keys()),
        default="JLC04161H-3313",
        help="Target JLCPCB standard stackup for impedance recommendations",
    )
    review_cmd.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Optional file path to write the report",
    )
    review_cmd.add_argument(
        "--live-bom",
        action="store_true",
        help="Query official JLCPCB Part Class (Basic/Extended) via live JLCEDA Pro bridge",
    )
    review_cmd.add_argument(
        "--live-netlist",
        action="store_true",
        help="Fetch live schematic JLCEDA netlist via running editor for pin-level topology checks",
    )
    review_cmd.add_argument("--session", default=None, help="Optional session ID for live flags")

    fix_cmd = sub.add_parser(
        "fix",
        help="Preview (dry-run) or apply confirmed schematic fixes in running editor",
    )
    fix_cmd.add_argument("project_dir", type=Path, help="Path to .eprj3 directory")
    fix_cmd.add_argument(
        "--rules",
        nargs="+",
        default=None,
        help="Optional rule IDs to fix (e.g. SCH-001 SCH-004)",
    )
    fix_cmd.add_argument(
        "--apply",
        action="store_true",
        help="Actually place components in the running JLCEDA Pro schematic (default: dry-run preview)",
    )
    fix_cmd.add_argument("--session", default=None, help="Optional session ID")

    opt_cmd = sub.add_parser(
        "optimize-bom",
        help="Plan (dry-run) or apply Extended -> Basic Library replacements with auto-recheck",
    )
    opt_cmd.add_argument("project_dir", type=Path, help="Path to .eprj3 directory")
    opt_cmd.add_argument(
        "--apply-eprj3",
        action="store_true",
        help="Append V3 ticket+1 ATTR updates to .esch2 and run automatic Before->After recheck",
    )

    calc_cmd = sub.add_parser(
        "calc-stackup",
        help="Calculate JLCPCB standard stackup impedance & IPC-2221 trace ampacity",
    )
    calc_cmd.add_argument(
        "--stackup",
        choices=tuple(JLC_STACKUPS.keys()),
        default="JLC04161H-3313",
        help="JLCPCB stackup code (default: JLC04161H-3313)",
    )
    calc_cmd.add_argument(
        "--current-a",
        type=float,
        default=2.0,
        help="Target DC current in Amps for min trace width calculation (default: 2.0)",
    )

    ai_cmd = sub.add_parser(
        "ai-review",
        help="Run deterministic pre-flight + deep multi-model AI Agent hardware review",
    )
    ai_cmd.add_argument("project_dir", type=Path, help="Path to .eprj3 directory")
    ai_cmd.add_argument(
        "--vendor",
        choices=tuple(VENDOR_PRESETS.keys()),
        default="deepseek",
        help="LLM vendor preset (default: deepseek)",
    )
    ai_cmd.add_argument("--model", default=None, help="Optional model ID override")
    ai_cmd.add_argument(
        "--format",
        choices=("md", "html"),
        default="md",
        help="Output format (default: md; html embeds AI analysis into interactive dashboard)",
    )
    ai_cmd.add_argument("--out", type=Path, default=None, help="Optional output file path")

    diff_cmd = sub.add_parser(
        "diff",
        help="Compare two .eprj3 revisions across BOM, netlist topology, and pre-flight risk regressions",
    )
    diff_cmd.add_argument("old_dir", type=Path, help="Path to baseline (old) .eprj3 directory")
    diff_cmd.add_argument("new_dir", type=Path, help="Path to updated (new) .eprj3 directory")
    diff_cmd.add_argument(
        "--format",
        choices=("md", "json"),
        default="md",
        help="Output format (default: md)",
    )
    diff_cmd.add_argument("--out", type=Path, default=None, help="Optional output file path")

    sign_cmd = sub.add_parser(
        "signoff",
        help="Generate JLCPCB PCB/SMT tape-out sign-off pack with polarity audit table",
    )
    sign_cmd.add_argument("project_dir", type=Path, help="Path to .eprj3 directory")
    sign_cmd.add_argument(
        "--format",
        choices=("md", "json"),
        default="md",
        help="Output format (default: md)",
    )
    sign_cmd.add_argument("--out", type=Path, default=None, help="Optional output file path")

    sub.add_parser("doctor", help="Check local JLCEDA Pro CLI bridge status")
    sub.add_parser("sessions", help="List active JLCEDA Pro editor sessions")
    sub.add_parser("mcp", help="Run JLC-PreFlight as a stdio MCP (Model Context Protocol) server")

    ui_cmd = sub.add_parser("ui", help="Launch local interactive Web Workbench in browser (zero deps)")
    ui_cmd.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    ui_cmd.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    ui_cmd.add_argument("--no-browser", action="store_true", help="Do not auto-open browser")

    val_cmd = sub.add_parser(
        "validate",
        help="Validate all .esch2/.epcb2/.epan2 files in an .eprj3 folder via official CLI",
    )
    val_cmd.add_argument("project_dir", type=Path, help="Path to .eprj3 directory")
    val_cmd.add_argument(
        "--lenient",
        action="store_true",
        help="Downgrade missing required fields to warnings",
    )

    live_cmd = sub.add_parser(
        "live-info", help="Fetch active project metadata from the running editor"
    )
    live_cmd.add_argument("--session", default=None, help="Optional session ID")

    locate_cmd = sub.add_parser(
        "locate", help="Highlight and zoom to primitive IDs in the running editor"
    )
    locate_cmd.add_argument("primitive_ids", nargs="+", help="One or more primitive IDs")
    locate_cmd.add_argument(
        "--domain",
        choices=("sch", "pcb"),
        default="sch",
        help="Target editor domain (default: sch)",
    )
    locate_cmd.add_argument("--session", default=None, help="Optional session ID")

    args = parser.parse_args(argv)

    try:
        if args.command == "mcp":
            return serve_stdio()

        if args.command == "ui":
            return serve_web_ui(
                host=args.host,
                port=args.port,
                open_browser=not args.no_browser,
            )

        if args.command == "inspect":
            result = inspect_eprj3_dir(args.project_dir)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0

        if args.command == "review":
            live_bom = None
            live_netlist = None
            if args.live_bom or args.live_netlist:
                bridge = JlcEdaBridge()
                if args.live_bom:
                    prelim = inspect_eprj3_dir(args.project_dir)
                    lcsc_ids = sorted(
                        {
                            c["lcsc_part"].upper()
                            for doc in prelim["documents"]
                            if doc["doc_type"] == "SCH_PAGE"
                            for c in doc["components"]
                            if c.get("add_into_bom") and c.get("lcsc_part")
                        }
                    )
                    live_bom = bridge.lookup_lcsc_parts(lcsc_ids, session_id=args.session)
                if args.live_netlist:
                    raw_nl = bridge.get_schematic_netlist(session_id=args.session, fmt="JLCEDA")
                    live_netlist = build_netlist_from_jlceda_json(raw_nl)
            report = review_eprj3_dir(
                args.project_dir,
                live_bom_info=live_bom,
                netlist=live_netlist,
                stackup_code=args.stackup,
            )
            if args.format == "json":
                output = json.dumps(report.to_dict(), ensure_ascii=False, indent=2)
            elif args.format == "html":
                output = render_html_report(report)
            else:
                output = format_markdown(report)
            if args.out:
                args.out.write_text(output, encoding="utf-8")
            print(output)
            return 0

        if args.command == "calc-stackup":
            info = build_stackup_recommendations({"USB_DP", "USB_DM", "ETH_TXP", "RF_ANT"}, stackup_code=args.stackup)
            info["requested_current_a"] = args.current_a
            info["min_trace_width_1oz_dt10c_mil"] = ipc2221_min_width_mil(args.current_a, copper_oz=1.0, delta_t_c=10.0)
            info["min_trace_width_1oz_dt20c_mil"] = ipc2221_min_width_mil(args.current_a, copper_oz=1.0, delta_t_c=20.0)
            print(json.dumps(info, ensure_ascii=False, indent=2))
            return 0

        if args.command == "ai-review":
            report = review_eprj3_dir(args.project_dir)
            ai_res = run_ai_review(report, vendor_key=args.vendor, model_override=args.model)
            if args.format == "html":
                output = render_html_report(
                    report,
                    ai_summary=f"[{ai_res['vendor']} / {ai_res['model']}]\n\n{ai_res['analysis']}",
                )
            else:
                output = (
                    format_markdown(report)
                    + f"\n---\n\n## 🤖 AI 深度审板建议（{ai_res['vendor']} · `{ai_res['model']}`）\n\n"
                    + ai_res["analysis"]
                    + "\n"
                )
            if args.out:
                args.out.write_text(output, encoding="utf-8")
            print(output)
            return 0

        if args.command == "diff":
            diff = diff_eprj3_dirs(args.old_dir, args.new_dir)
            output = (
                json.dumps(diff.to_dict(), ensure_ascii=False, indent=2)
                if args.format == "json"
                else format_diff_markdown(diff)
            )
            if args.out:
                args.out.write_text(output, encoding="utf-8")
            print(output)
            return 0

        if args.command == "signoff":
            pack = build_signoff_pack(args.project_dir)
            output = (
                json.dumps(pack.to_dict(), ensure_ascii=False, indent=2)
                if args.format == "json"
                else format_signoff_markdown(pack)
            )
            if args.out:
                args.out.write_text(output, encoding="utf-8")
            print(output)
            return 0

        if args.command == "fix":
            report = review_eprj3_dir(args.project_dir)
            only = set(args.rules) if args.rules else None
            plan = build_fix_plan(report, only_rules=only)
            if not args.apply:
                print(
                    json.dumps(
                        {
                            "mode": "dry-run",
                            "hint": "确认方案无误后追加 --apply 即在当前打开的原理图中自动补放器件",
                            "action_count": len(plan),
                            "actions": [a.to_dict() for a in plan],
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                return 0
            bridge = JlcEdaBridge()
            res = apply_fix_plan(bridge, plan, session_id=args.session)
            print(json.dumps({"mode": "applied", **res}, ensure_ascii=False, indent=2))
            return 0

        if args.command == "optimize-bom":
            plan = plan_bom_optimizations(args.project_dir)
            if not args.apply_eprj3:
                print(
                    json.dumps(
                        {
                            "mode": "dry-run",
                            "hint": "确认平替方案无误后追加 --apply-eprj3 写入 .esch2 并自动复检",
                            "replacement_count": len(plan),
                            "estimated_saving_cny": sum(r.estimated_saving_cny for r in plan),
                            "replacements": [r.to_dict() for r in plan],
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                return 0
            res = apply_bom_optimizations_to_eprj3(args.project_dir, plan)
            print(json.dumps({"mode": "applied-and-rechecked", **res}, ensure_ascii=False, indent=2))
            return 0

        bridge = JlcEdaBridge()

        if args.command == "doctor":
            print(json.dumps(bridge.doctor(), ensure_ascii=False, indent=2))
            return 0

        if args.command == "sessions":
            sessions = [asdict(s) for s in bridge.list_sessions()]
            print(json.dumps(sessions, ensure_ascii=False, indent=2))
            return 0

        if args.command == "validate":
            root = args.project_dir.resolve()
            files = [
                p
                for p in sorted(root.rglob("*"))
                if p.is_file() and p.suffix.lower() in (".esch2", ".epcb2", ".epan2")
            ]
            results = []
            all_ok = True
            for p in files:
                res = bridge.validate_eprj3_file(str(p), lenient=args.lenient)
                file_ok = bool(res.get("ok", False))
                if not file_ok:
                    all_ok = False
                results.append(
                    {
                        "file": p.relative_to(root).as_posix(),
                        "ok": file_ok,
                        "summary": res.get("summary", {}),
                    }
                )
            print(
                json.dumps(
                    {"ok": all_ok, "project_dir": str(root), "files": results},
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0 if all_ok else 1

        if args.command == "live-info":
            info = bridge.get_current_project_info(session_id=args.session)
            print(json.dumps(info, ensure_ascii=False, indent=2))
            return 0

        if args.command == "locate":
            res = bridge.locate_primitives(
                args.primitive_ids,
                domain=args.domain,
                session_id=args.session,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
    except BridgeError as exc:
        print(
            json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 2

    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
