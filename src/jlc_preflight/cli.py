"""CLI entry point for JLC-PreFlight."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .parser import inspect_eprj3_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="jlc-preflight",
        description="JLCEDA Pro Pre-Flight Schematic & PCB Review CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    inspect_cmd = sub.add_parser("inspect", help="Inspect an unpacked .eprj3 folder")
    inspect_cmd.add_argument("project_dir", type=Path, help="Path to .eprj3 directory")

    args = parser.parse_args(argv)

    if args.command == "inspect":
        result = inspect_eprj3_dir(args.project_dir)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
