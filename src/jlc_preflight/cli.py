"""CLI entry point for JLC-PreFlight."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from .bridge import BridgeError, JlcEdaBridge
from .fixer import apply_fix_plan, build_fix_plan
from .parser import inspect_eprj3_dir
from .reviewer import format_markdown, review_eprj3_dir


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
        choices=("md", "json"),
        default="md",
        help="Output format (default: md)",
    )
    review_cmd.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Optional file path to write the report",
    )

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

    sub.add_parser("doctor", help="Check local JLCEDA Pro CLI bridge status")
    sub.add_parser("sessions", help="List active JLCEDA Pro editor sessions")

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
        if args.command == "inspect":
            result = inspect_eprj3_dir(args.project_dir)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0

        if args.command == "review":
            report = review_eprj3_dir(args.project_dir)
            output = (
                json.dumps(report.to_dict(), ensure_ascii=False, indent=2)
                if args.format == "json"
                else format_markdown(report)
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

        bridge = JlcEdaBridge()

        if args.command == "doctor":
            print(json.dumps(bridge.doctor(), ensure_ascii=False, indent=2))
            return 0

        if args.command == "sessions":
            sessions = [asdict(s) for s in bridge.list_sessions()]
            print(json.dumps(sessions, ensure_ascii=False, indent=2))
            return 0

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
