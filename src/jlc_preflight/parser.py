"""Parser for JLCEDA Pro V3 log-document format (.eprj3 unpacked folders)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class LogDocument:
    """A resolved V3 log document after ticket-based eventual consistency merge."""

    path: Path
    doc_type: str = "UNKNOWN"
    header: dict[str, Any] = field(default_factory=dict)
    records: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    raw_line_count: int = 0

    def by_type(self, record_type: str) -> list[dict[str, Any]]:
        """Return all active records matching the given outer record type."""
        return [
            rec
            for (rtype, _rid), rec in self.records.items()
            if rtype == record_type
        ]


def parse_v3_log_text(text: str, source_path: Path | None = None) -> LogDocument:
    """Parse JLCEDA Pro V3 log-document text into a resolved LogDocument.

    Format per line:
        { "type": "TYPE", "id": "UUID", "ticket": 1 }||{ "key": "value" }|
    Deletions use empty inner payload (`||""` or `||""|`).
    Eventual consistency keeps the record with the largest `ticket` for each `(type, id)`.
    """
    doc = LogDocument(path=source_path or Path("<memory>"))
    latest_tickets: dict[tuple[str, str], int] = {}

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        doc.raw_line_count += 1

        if "||" not in line:
            continue

        outer_raw, inner_raw = line.split("||", 1)
        if inner_raw.endswith("|"):
            inner_raw = inner_raw[:-1]

        try:
            outer = json.loads(outer_raw)
            inner = json.loads(inner_raw)
        except json.JSONDecodeError:
            continue

        rec_type = str(outer.get("type", ""))
        rec_id = str(outer.get("id", ""))
        ticket = int(outer.get("ticket", 0))

        if rec_type == "DOCTYPE" and isinstance(inner, dict):
            doc.header = inner
            doc.doc_type = str(inner.get("docType") or inner.get("type") or "UNKNOWN")
            continue

        key = (rec_type, rec_id)
        prev_ticket = latest_tickets.get(key)
        if prev_ticket is not None and ticket < prev_ticket:
            continue

        latest_tickets[key] = ticket
        if inner == "" or inner is None:
            doc.records.pop(key, None)
        elif isinstance(inner, dict):
            merged = dict(inner)
            merged.setdefault("_id", rec_id)
            merged.setdefault("_type", rec_type)
            merged.setdefault("_ticket", ticket)
            doc.records[key] = merged

    return doc


def parse_v3_log_file(path: str | Path) -> LogDocument:
    """Read and parse a single V3 log document file."""
    file_path = Path(path)
    content = file_path.read_text(encoding="utf-8", errors="replace")
    return parse_v3_log_text(content, source_path=file_path)


def inspect_eprj3_dir(project_dir: str | Path) -> dict[str, Any]:
    """Scan an unpacked .eprj3 project folder and summarize its documents."""
    root = Path(project_dir)
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Project directory not found: {root}")

    doc_extensions = {".esch2", ".epcb2", ".epan2", ".esym", ".efoo", ".edev", ".eprj"}
    summary: dict[str, Any] = {
        "project_dir": str(root.resolve()),
        "documents": [],
    }

    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() not in doc_extensions:
            continue
        doc = parse_v3_log_file(path)
        type_counts: dict[str, int] = {}
        for rtype, _ in doc.records:
            type_counts[rtype] = type_counts.get(rtype, 0) + 1
        summary["documents"].append(
            {
                "file": str(path.relative_to(root).as_posix()),
                "doc_type": doc.doc_type,
                "active_records": len(doc.records),
                "record_types": type_counts,
            }
        )

    return summary
