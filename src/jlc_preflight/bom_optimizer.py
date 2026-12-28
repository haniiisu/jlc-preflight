"""JLCPCB SMT Extended-to-Basic BOM optimizer with safe V3 append-only apply & auto-recheck."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .parser import PRIMARY_DOC_TYPES, ComponentRecord, parse_v3_log_file
from .reviewer import JLC_BASIC_PARTS, JLC_EXTENDED_FEEDER_FEE_CNY, review_eprj3_dir

# Verified JLCPCB SMT Basic Library canonical replacements keyed by (category, package, normalized_value)
BASIC_REPLACEMENT_CATALOG: dict[tuple[str, str, str], tuple[str, str]] = {
    ("R", "0603", "5.1k"): ("C23186", "0603 5.1kΩ ±1% (Basic)"),
    ("R", "0603", "1k"): ("C21190", "0603 1kΩ ±1% (Basic)"),
    ("R", "0603", "10k"): ("C25804", "0603 10kΩ ±1% (Basic)"),
    ("R", "0603", "4.7k"): ("C22837", "0603 4.7kΩ ±1% (Basic)"),
    ("R", "0603", "2.2k"): ("C22975", "0603 2.2kΩ ±1% (Basic)"),
    ("R", "0603", "100r"): ("C22775", "0603 100Ω ±1% (Basic)"),
    ("R", "0402", "10k"): ("C25744", "0402 10kΩ ±1% (Basic)"),
    ("R", "0402", "5.1k"): ("C25905", "0402 5.1kΩ ±1% (Basic)"),
    ("C", "0603", "100nf"): ("C14663", "0603 100nF X7R 50V (Basic)"),
    ("C", "0402", "100nf"): ("C1525", "0402 100nF X7R 16V (Basic)"),
    ("C", "0603", "10uf"): ("C15850", "0603 10uF X5R 10V (Basic)"),
    ("C", "0805", "10uf"): ("C19702", "0805 10uF X5R 10V (Basic)"),
    ("C", "0603", "1uf"): ("C15849", "0603 1uF X5R 16V (Basic)"),
    ("D", "SMA", "ss34"): ("C81598", "SS34 40V 3A SMA Schottky (Basic)"),
    ("U", "SOT-223", "ams1117-3.3"): ("C6186", "AMS1117-3.3 SOT-223 (Basic)"),
}


@dataclass
class BomReplacement:
    """A single confirmable Extended -> Basic Library LCSC replacement."""

    designator: str
    primitive_id: str
    source_file: str
    old_lcsc: str
    new_lcsc: str
    reason: str
    new_label: str
    estimated_saving_cny: int = JLC_EXTENDED_FEEDER_FEE_CNY

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _detect_package(comp: ComponentRecord) -> str:
    blob = f"{comp.manufacturer_part} {comp.value} {comp.attrs.get('Footprint', '')}".upper()
    for pkg in ("0402", "0603", "0805", "1206", "SOT-223", "SMA"):
        if pkg in blob:
            return pkg
    if comp.designator.upper().startswith(("R", "C")):
        return "0603"
    return ""


def _normalize_value_key(comp: ComponentRecord) -> tuple[str, str]:
    desig = comp.designator.upper()
    blob = f"{comp.value} {comp.manufacturer_part}".lower().replace("ω", "").replace("ohm", "")
    if desig.startswith("R"):
        m = re.search(r"(\d+(?:\.\d+)?)\s*k", blob)
        if m:
            num = m.group(1)
            if "." in num:
                num = num.rstrip("0").rstrip(".")
            return ("R", f"{num}k")
        if re.search(r"\b100\b", blob):
            return ("R", "100r")
        return ("R", "")
    if desig.startswith("C"):
        if any(tok in blob for tok in ("100nf", "0.1uf", "104")):
            return ("C", "100nf")
        if "10uf" in blob:
            return ("C", "10uf")
        if "1uf" in blob:
            return ("C", "1uf")
        return ("C", "")
    if "ss34" in blob:
        return ("D", "ss34")
    if "ams1117-3.3" in blob or "ams1117 3.3" in blob:
        return ("U", "ams1117-3.3")
    return ("", "")


def plan_bom_optimizations(project_dir: str | Path) -> list[BomReplacement]:
    """Scan `.esch2` sheets and propose safe Extended/missing -> Basic Library replacements."""
    root = Path(project_dir).resolve()
    replacements: list[BomReplacement] = []
    seen_old_codes: set[str] = set()

    for path in sorted(root.rglob("*.esch2")):
        sections = parse_v3_log_file(path)
        primary = next((s for s in reversed(sections) if s.doc_type in PRIMARY_DOC_TYPES), None)
        if not primary or primary.doc_type != "SCH_PAGE":
            continue

        rel = path.relative_to(root).as_posix()
        for comp in primary.extract_components():
            if not comp.add_into_bom:
                continue
            cur_lcsc = comp.lcsc_part.upper()
            if cur_lcsc in JLC_BASIC_PARTS:
                continue

            cat, val_key = _normalize_value_key(comp)
            pkg = _detect_package(comp)
            match = BASIC_REPLACEMENT_CATALOG.get((cat, pkg, val_key))
            if not match:
                continue

            new_lcsc, new_label = match
            if new_lcsc == cur_lcsc:
                continue

            # Feeder fee is charged once per unique extended part number
            saving = JLC_EXTENDED_FEEDER_FEE_CNY if (cur_lcsc and cur_lcsc not in seen_old_codes) else 0
            if cur_lcsc:
                seen_old_codes.add(cur_lcsc)

            reason = (
                f"缺失立创编号，自动匹配基础库 {new_lcsc}"
                if not cur_lcsc
                else f"非基础库料号 {cur_lcsc} 可替换为同规格基础库 {new_lcsc}"
            )
            replacements.append(
                BomReplacement(
                    designator=comp.designator,
                    primitive_id=comp.primitive_id,
                    source_file=rel,
                    old_lcsc=cur_lcsc,
                    new_lcsc=new_lcsc,
                    reason=reason,
                    new_label=new_label,
                    estimated_saving_cny=saving,
                )
            )

    return replacements


def apply_bom_optimizations_to_eprj3(
    project_dir: str | Path,
    replacements: list[BomReplacement],
) -> dict[str, Any]:
    """Apply confirmed BOM replacements via V3 append-only `ticket + 1` ATTR records and recheck.

    Preserves all existing lines in `.esch2` (eventual-consistency log semantics):
    only appends higher-ticket `ATTR` records updating `Supplier Part`, then runs
    an immediate Before -> After `review_eprj3_dir()` verification.
    """
    root = Path(project_dir).resolve()
    before_report = review_eprj3_dir(root)

    by_file: dict[str, list[BomReplacement]] = {}
    for rep in replacements:
        by_file.setdefault(rep.source_file, []).append(rep)

    updated_records = 0
    for rel_file, items in by_file.items():
        file_path = root / rel_file
        raw_text = file_path.read_text(encoding="utf-8", errors="replace")
        sections = parse_v3_log_file(file_path)
        primary = next((s for s in reversed(sections) if s.doc_type in PRIMARY_DOC_TYPES), None)
        if not primary:
            continue

        # Find current max ticket and existing Supplier Part ATTR record per parentId
        max_ticket = 0
        supplier_attr_by_parent: dict[str, dict[str, Any]] = {}
        for (_rtype, _rid), rec in primary.records.items():
            t = int(rec.get("_ticket", 0))
            if t > max_ticket:
                max_ticket = t
            if _rtype == "ATTR" and rec.get("key") == "Supplier Part" and rec.get("parentId"):
                supplier_attr_by_parent[str(rec["parentId"])] = rec

        appended_lines: list[str] = []
        for rep in items:
            max_ticket += 1
            existing = supplier_attr_by_parent.get(rep.primitive_id)
            if existing:
                attr_id = str(existing["_id"])
                inner = {k: v for k, v in existing.items() if not k.startswith("_")}
                inner["value"] = rep.new_lcsc
            else:
                attr_id = f"jlc_pf_sp_{rep.primitive_id}"
                inner = {
                    "parentId": rep.primitive_id,
                    "key": "Supplier Part",
                    "value": rep.new_lcsc,
                    "keyVisible": False,
                    "valueVisible": False,
                }
            outer = {"type": "ATTR", "id": attr_id, "ticket": max_ticket}
            line = f"{json.dumps(outer, ensure_ascii=False)}||{json.dumps(inner, ensure_ascii=False)}|"
            appended_lines.append(line)
            updated_records += 1

        if appended_lines:
            sep = "" if raw_text.endswith("\n") else "\n"
            file_path.write_text(
                raw_text + sep + "\n".join(appended_lines) + "\n",
                encoding="utf-8",
            )

    after_report = review_eprj3_dir(root)
    return {
        "updated_records": updated_records,
        "estimated_saving_cny": sum(r.estimated_saving_cny for r in replacements),
        "before": {
            "summary": before_report.summary_counts,
            "metrics": before_report.metrics,
            "rules": sorted({f.rule_id for f in before_report.findings}),
        },
        "after": {
            "summary": after_report.summary_counts,
            "metrics": after_report.metrics,
            "rules": sorted({f.rule_id for f in after_report.findings}),
        },
    }
