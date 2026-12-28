"""Hardware ECO revision diff & regression guard for JLCEDA Pro `.eprj3` projects."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .html_report import compute_readiness_score
from .netlist import build_netlist_from_pcb_docs
from .parser import PRIMARY_DOC_TYPES, ComponentRecord, LogDocument, parse_v3_log_file
from .reviewer import review_eprj3_dir


@dataclass
class BomChange:
    designator: str
    field: str
    old_value: str
    new_value: str


@dataclass
class PinNetChange:
    designator: str
    pin: str
    old_net: str
    new_net: str


@dataclass
class EcoDiffReport:
    old_project: str
    new_project: str
    old_score: int
    new_score: int
    score_delta: int
    bom_added: list[dict[str, str]] = field(default_factory=list)
    bom_removed: list[dict[str, str]] = field(default_factory=list)
    bom_changed: list[BomChange] = field(default_factory=list)
    nets_added: list[str] = field(default_factory=list)
    nets_removed: list[str] = field(default_factory=list)
    pin_changes: list[PinNetChange] = field(default_factory=list)
    resolved_findings: list[str] = field(default_factory=list)
    new_regressions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "old_project": self.old_project,
            "new_project": self.new_project,
            "old_score": self.old_score,
            "new_score": self.new_score,
            "score_delta": self.score_delta,
            "bom_added": self.bom_added,
            "bom_removed": self.bom_removed,
            "bom_changed": [asdict(c) for c in self.bom_changed],
            "nets_added": self.nets_added,
            "nets_removed": self.nets_removed,
            "pin_changes": [asdict(p) for p in self.pin_changes],
            "resolved_findings": self.resolved_findings,
            "new_regressions": self.new_regressions,
        }


def _load_docs(project_dir: Path) -> tuple[list[ComponentRecord], list[LogDocument]]:
    sch_comps: list[ComponentRecord] = []
    pcb_docs: list[LogDocument] = []
    for path in sorted(project_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in (".esch2", ".epcb2"):
            continue
        sections = parse_v3_log_file(path)
        if not sections:
            continue
        primary = next((s for s in reversed(sections) if s.doc_type in PRIMARY_DOC_TYPES), sections[-1])
        if primary.doc_type == "SCH_PAGE":
            sch_comps.extend(primary.extract_components())
        elif primary.doc_type == "PCB":
            pcb_docs.append(primary)
    return sch_comps, pcb_docs


def diff_eprj3_dirs(old_dir: str | Path, new_dir: str | Path) -> EcoDiffReport:
    """Compare two `.eprj3` project revisions across BOM, netlist topology, and pre-flight risks."""
    old_root = Path(old_dir).resolve()
    new_root = Path(new_dir).resolve()

    old_comps_list, old_pcbs = _load_docs(old_root)
    new_comps_list, new_pcbs = _load_docs(new_root)

    old_comps = {c.designator: c for c in old_comps_list}
    new_comps = {c.designator: c for c in new_comps_list}

    bom_added = [
        {
            "designator": d,
            "mpn": new_comps[d].manufacturer_part or new_comps[d].value,
            "lcsc": new_comps[d].lcsc_part,
        }
        for d in sorted(set(new_comps) - set(old_comps))
    ]
    bom_removed = [
        {
            "designator": d,
            "mpn": old_comps[d].manufacturer_part or old_comps[d].value,
            "lcsc": old_comps[d].lcsc_part,
        }
        for d in sorted(set(old_comps) - set(new_comps))
    ]

    bom_changed: list[BomChange] = []
    for d in sorted(set(old_comps) & set(new_comps)):
        oc, nc = old_comps[d], new_comps[d]
        for field_name, ov, nv in (
            ("Value", oc.value, nc.value),
            ("Manufacturer Part", oc.manufacturer_part, nc.manufacturer_part),
            ("Supplier Part", oc.lcsc_part, nc.lcsc_part),
        ):
            if ov != nv:
                bom_changed.append(BomChange(d, field_name, ov, nv))

    # Netlist topology diff
    old_nl = build_netlist_from_pcb_docs(old_pcbs)
    new_nl = build_netlist_from_pcb_docs(new_pcbs)

    old_net_names = set(old_nl.net_members.keys())
    new_net_names = set(new_nl.net_members.keys())
    nets_added = sorted(new_net_names - old_net_names)
    nets_removed = sorted(old_net_names - new_net_names)

    pin_changes: list[PinNetChange] = []
    all_desigs = sorted(set(old_nl.component_pins) | set(new_nl.component_pins))
    for d in all_desigs:
        opins = old_nl.component_pins.get(d, {})
        npins = new_nl.component_pins.get(d, {})
        for pin in sorted(set(opins) | set(npins)):
            onet = opins.get(pin, "")
            nnet = npins.get(pin, "")
            if onet != nnet:
                pin_changes.append(PinNetChange(d, pin, onet, nnet))

    # Pre-flight risk regression diff
    old_review = review_eprj3_dir(old_root)
    new_review = review_eprj3_dir(new_root)
    old_score = compute_readiness_score(old_review)
    new_score = compute_readiness_score(new_review)

    old_keys = {f"{f.rule_id}: {f.title}" for f in old_review.findings}
    new_keys = {f"{f.rule_id}: {f.title}" for f in new_review.findings}

    return EcoDiffReport(
        old_project=old_root.name,
        new_project=new_root.name,
        old_score=old_score,
        new_score=new_score,
        score_delta=new_score - old_score,
        bom_added=bom_added,
        bom_removed=bom_removed,
        bom_changed=bom_changed,
        nets_added=nets_added,
        nets_removed=nets_removed,
        pin_changes=pin_changes,
        resolved_findings=sorted(old_keys - new_keys),
        new_regressions=sorted(new_keys - old_keys),
    )


def format_diff_markdown(diff: EcoDiffReport) -> str:
    """Render an EcoDiffReport into an actionable Chinese ECO revision sign-off report."""
    sign = "+" if diff.score_delta >= 0 else ""
    lines = [
        f"# JLC-PreFlight 工程改版 ECO 差异报告：`{diff.old_project}` → `{diff.new_project}`",
        "",
        f"- **打板就绪度评分变化**：`{diff.old_score}` → **`{diff.new_score}`**（`{sign}{diff.score_delta}` 分）",
        f"- **BOM 变更**：新增 `{len(diff.bom_added)}` ｜ 删除 `{len(diff.bom_removed)}` ｜ 属性变更 `{len(diff.bom_changed)}`",
        f"- **网表拓扑变更**：新增网络 `{len(diff.nets_added)}` ｜ 删除网络 `{len(diff.nets_removed)}` ｜ 引脚改接 `{len(diff.pin_changes)}`",
        "",
        "## 一、审板风险回归核验",
        "",
    ]
    if diff.resolved_findings:
        lines.append("### ✅ 已消除风险")
        for item in diff.resolved_findings:
            lines.append(f"- {item}")
        lines.append("")
    if diff.new_regressions:
        lines.append("### 🔴 改版新引入风险（重点关注）")
        for item in diff.new_regressions:
            lines.append(f"- {item}")
        lines.append("")
    if not diff.resolved_findings and not diff.new_regressions:
        lines.append("- 审板风险项无增减。")
        lines.append("")

    lines.append("## 二、BOM 差异明细")
    lines.append("")
    if diff.bom_added:
        lines.append("- **新增器件**：" + ", ".join(f"`{x['designator']}`({x['mpn']}/{x['lcsc'] or '无C号'})" for x in diff.bom_added))
    if diff.bom_removed:
        lines.append("- **删除器件**：" + ", ".join(f"`{x['designator']}`({x['mpn']})" for x in diff.bom_removed))
    if diff.bom_changed:
        lines.append("")
        lines.append("| 位号 | 变更字段 | 旧值 | 新值 |")
        lines.append("| --- | --- | --- | --- |")
        for c in diff.bom_changed:
            lines.append(f"| `{c.designator}` | {c.field} | `{c.old_value or '-'}` | `{c.new_value or '-'}` |")
    if not (diff.bom_added or diff.bom_removed or diff.bom_changed):
        lines.append("- BOM 无变化。")

    lines.append("")
    lines.append("## 三、网表拓扑差异")
    lines.append("")
    if diff.nets_added:
        lines.append(f"- **新增网络（{len(diff.nets_added)}）**：`{', '.join(diff.nets_added[:20])}`")
    if diff.nets_removed:
        lines.append(f"- **删除网络（{len(diff.nets_removed)}）**：`{', '.join(diff.nets_removed[:20])}`")
    if diff.pin_changes:
        lines.append(f"- **引脚连接变更（共 {len(diff.pin_changes)} 处，展示前 15 条）**：")
        for p in diff.pin_changes[:15]:
            lines.append(f"  - `{p.designator}.{p.pin}`：`{p.old_net or 'NC'}` → `{p.new_net or 'NC'}`")
    if not (diff.nets_added or diff.nets_removed or diff.pin_changes):
        lines.append("- 网表拓扑无变化。")

    return "\n".join(lines) + "\n"
