"""Parser for JLCEDA Pro V3 log-document format (.eprj3 unpacked folders)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PRIMARY_DOC_TYPES = ("SCH_PAGE", "PCB", "PANEL", "SIM_SCH")


@dataclass
class ComponentRecord:
    """Normalized schematic or PCB component extracted from a V3 log document."""

    primitive_id: str
    designator: str
    value: str = ""
    manufacturer_part: str = ""
    supplier: str = ""
    lcsc_part: str = ""
    add_into_bom: bool = True
    x: float | None = None
    y: float | None = None
    rotation: float | None = None
    layer_id: int | None = None
    attrs: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "primitive_id": self.primitive_id,
            "designator": self.designator,
            "value": self.value,
            "manufacturer_part": self.manufacturer_part,
            "supplier": self.supplier,
            "lcsc_part": self.lcsc_part,
            "add_into_bom": self.add_into_bom,
            "x": self.x,
            "y": self.y,
            "rotation": self.rotation,
            "layer_id": self.layer_id,
        }


@dataclass
class LogDocument:
    """A resolved V3 log document section after ticket-based eventual consistency merge."""

    path: Path
    doc_type: str = "UNKNOWN"
    uuid: str = ""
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

    def extract_components(self, *, include_undesignated: bool = False) -> list[ComponentRecord]:
        """Extract placed components merged with their attached `ATTR` records."""
        attrs_by_parent: dict[str, dict[str, Any]] = {}
        for attr in self.by_type("ATTR"):
            pid = attr.get("parentId")
            key = attr.get("key")
            if pid and key:
                attrs_by_parent.setdefault(str(pid), {})[str(key)] = attr.get("value")

        results: list[ComponentRecord] = []
        for comp in self.by_type("COMPONENT"):
            cid = str(comp.get("_id", ""))
            merged_attrs = dict(attrs_by_parent.get(cid, {}))
            designator = str(merged_attrs.get("Designator") or "").strip()
            if not designator and not include_undesignated:
                continue

            value = str(merged_attrs.get("Value") or "").strip()
            mpn = str(merged_attrs.get("Manufacturer Part") or "").strip()
            supplier = str(merged_attrs.get("Supplier") or "").strip()
            lcsc = str(merged_attrs.get("Supplier Part") or "").strip()
            bom_raw = str(merged_attrs.get("Add into BOM", "yes")).strip().lower()
            add_into_bom = bom_raw not in ("no", "false", "0")

            results.append(
                ComponentRecord(
                    primitive_id=cid,
                    designator=designator,
                    value=value,
                    manufacturer_part=mpn,
                    supplier=supplier,
                    lcsc_part=lcsc,
                    add_into_bom=add_into_bom,
                    x=comp.get("x"),
                    y=comp.get("y"),
                    rotation=comp.get("rotation", comp.get("angle")),
                    layer_id=comp.get("layerId"),
                    attrs=merged_attrs,
                )
            )

        results.sort(key=lambda c: c.designator)
        return results


def parse_v3_log_stream(text: str, source_path: Path | None = None) -> list[LogDocument]:
    """Parse a multi-section `.esch2`/`.epcb2`/`.epan2` V3 log stream.

    Real `.eprj3` source files embed referenced `SYMBOL`/`FOOTPRINT`/`DEVICE`
    sub-documents before the primary `SCH_PAGE`/`PCB`/`PANEL` section, each
    delimited by a `DOCHEAD` (or legacy `DOCTYPE`) record.
    """
    path = source_path or Path("<memory>")
    sections: list[LogDocument] = []
    current: LogDocument | None = None
    latest_tickets: dict[tuple[str, str], int] = {}

    def _start_section(header: dict[str, Any]) -> LogDocument:
        nonlocal latest_tickets
        latest_tickets = {}
        doc = LogDocument(
            path=path,
            doc_type=str(header.get("docType") or header.get("type") or "UNKNOWN"),
            uuid=str(header.get("uuid") or ""),
            header=header,
        )
        sections.append(doc)
        return doc

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or "||" not in line:
            continue

        outer_raw, inner_raw = line.split("||", 1)
        if inner_raw.endswith("|"):
            inner_raw = inner_raw[:-1]

        try:
            outer = json.loads(outer_raw)
        except json.JSONDecodeError:
            continue

        inner_str = inner_raw.strip()
        if not inner_str:
            inner: Any = ""
        else:
            try:
                inner = json.loads(inner_str)
            except json.JSONDecodeError:
                continue

        rec_type = str(outer.get("type", ""))
        rec_id = str(outer.get("id", ""))
        ticket = int(outer.get("ticket", 0))

        if rec_type in ("DOCHEAD", "DOCTYPE") and isinstance(inner, dict):
            current = _start_section(inner)
            current.raw_line_count += 1
            continue

        if current is None:
            current = _start_section({})

        current.raw_line_count += 1
        key = (rec_type, rec_id)
        prev_ticket = latest_tickets.get(key)
        if prev_ticket is not None and ticket < prev_ticket:
            continue

        latest_tickets[key] = ticket
        if inner == "" or inner is None:
            current.records.pop(key, None)
        elif isinstance(inner, dict):
            merged = dict(inner)
            merged.setdefault("_id", rec_id)
            merged.setdefault("_type", rec_type)
            merged.setdefault("_ticket", ticket)
            current.records[key] = merged

    return sections


def parse_v3_log_text(text: str, source_path: Path | None = None) -> LogDocument:
    """Parse V3 log text and return its primary document section."""
    sections = parse_v3_log_stream(text, source_path=source_path)
    if not sections:
        return LogDocument(path=source_path or Path("<memory>"))
    for sec in reversed(sections):
        if sec.doc_type in PRIMARY_DOC_TYPES:
            return sec
    return sections[-1]


def parse_v3_log_file(path: str | Path) -> list[LogDocument]:
    """Read and parse all `DOCHEAD` sections in a V3 log file."""
    file_path = Path(path)
    content = file_path.read_text(encoding="utf-8", errors="replace")
    return parse_v3_log_stream(content, source_path=file_path)


def inspect_eprj3_dir(project_dir: str | Path) -> dict[str, Any]:
    """Scan an unpacked `.eprj3` project folder and summarize primary documents & BOM."""
    root = Path(project_dir)
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Project directory not found: {root}")

    doc_extensions = {".esch2", ".epcb2", ".epan2"}
    summary: dict[str, Any] = {
        "project_dir": str(root.resolve()),
        "documents": [],
    }

    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in doc_extensions:
            continue
        sections = parse_v3_log_file(path)
        primary = next(
            (s for s in reversed(sections) if s.doc_type in PRIMARY_DOC_TYPES),
            sections[-1] if sections else LogDocument(path=path),
        )
        type_counts: dict[str, int] = {}
        for rtype, _ in primary.records:
            type_counts[rtype] = type_counts.get(rtype, 0) + 1
        components = primary.extract_components()
        summary["documents"].append(
            {
                "file": str(path.relative_to(root).as_posix()),
                "doc_type": primary.doc_type,
                "uuid": primary.uuid,
                "embedded_sections": len(sections),
                "active_records": len(primary.records),
                "record_types": type_counts,
                "component_count": len(components),
                "components": [c.to_dict() for c in components],
            }
        )

    return summary
