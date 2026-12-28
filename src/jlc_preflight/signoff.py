"""JLCPCB Tape-Out & SMT Sign-Off Checklist generator (`jlc-preflight signoff`)."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .html_report import compute_readiness_score
from .parser import PRIMARY_DOC_TYPES, ComponentRecord, parse_v3_log_file
from .reviewer import JLC_BASIC_PARTS, review_eprj3_dir


@dataclass
class PolarityItem:
    designator: str
    category: str
    mpn_or_value: str
    lcsc_part: str
    check_note: str


@dataclass
class SignoffPack:
    project_name: str
    project_dir: str
    readiness_score: int
    gate_decision: str  # "GO" | "CONDITIONAL_GO" | "NO_GO"
    total_bom_parts: int
    unique_lcsc_count: int
    missing_lcsc_designators: list[str] = field(default_factory=list)
    polarity_items: list[PolarityItem] = field(default_factory=list)
    blocking_issues: list[str] = field(default_factory=list)
    smt_checklist: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_name": self.project_name,
            "project_dir": self.project_dir,
            "readiness_score": self.readiness_score,
            "gate_decision": self.gate_decision,
            "total_bom_parts": self.total_bom_parts,
            "unique_lcsc_count": self.unique_lcsc_count,
            "missing_lcsc_designators": self.missing_lcsc_designators,
            "polarity_items": [asdict(p) for p in self.polarity_items],
            "blocking_issues": self.blocking_issues,
            "smt_checklist": self.smt_checklist,
        }


def _classify_polarity(comp: ComponentRecord) -> PolarityItem | None:
    desig = comp.designator.upper()
    blob = f"{comp.manufacturer_part} {comp.value}".lower()

    if desig.startswith("LED") or "led" in blob or "ws2812" in blob:
        return PolarityItem(
            comp.designator,
            "LED / RGB 灯珠",
            comp.manufacturer_part or comp.value,
            comp.lcsc_part,
            "核对阴极（K）绿点/缺口方向与嘉立创 SMT 3D 预览一致",
        )
    if desig.startswith("D") and not desig.startswith("DC"):
        return PolarityItem(
            comp.designator,
            "二极管 / TVS / 肖特基",
            comp.manufacturer_part or comp.value,
            comp.lcsc_part,
            "核对丝印阴极竖线与焊盘极性方向，防止反贴烧板",
        )
    if re.match(r"^U\d+", desig):
        return PolarityItem(
            comp.designator,
            "IC / 模组",
            comp.manufacturer_part or comp.value,
            comp.lcsc_part,
            "核对 1 脚圆点/斜边丝印与立创 SMT 坐标旋转角（0/90/180/270°）",
        )
    if desig.startswith("C") and any(k in blob for k in ("tant", "钽", "elec", "电解", "100uf", "220uf", "470uf")):
        return PolarityItem(
            comp.designator,
            "有极性电容（电解/钽电容）",
            comp.manufacturer_part or comp.value,
            comp.lcsc_part,
            "核对正负极丝印标识，禁止反接上电",
        )
    if desig.startswith(("Q", "MOS")):
        return PolarityItem(
            comp.designator,
            "三极管 / MOSFET",
            comp.manufacturer_part or comp.value,
            comp.lcsc_part,
            "核对 G/D/S 或 B/C/E 封装引脚顺序与原理图映射一致",
        )
    return None


def build_signoff_pack(project_dir: str | Path) -> SignoffPack:
    """Generate a JLCPCB PCB/SMT tape-out sign-off checklist for an `.eprj3` project."""
    root = Path(project_dir).resolve()
    report = review_eprj3_dir(root)
    score = compute_readiness_score(report)

    sch_comps: list[ComponentRecord] = []
    for path in sorted(root.rglob("*.esch2")):
        sections = parse_v3_log_file(path)
        primary = next((s for s in reversed(sections) if s.doc_type in PRIMARY_DOC_TYPES), None)
        if primary and primary.doc_type == "SCH_PAGE":
            sch_comps.extend(primary.extract_components())

    bom_comps = [c for c in sch_comps if c.add_into_bom]
    missing_lcsc = sorted(
        c.designator for c in bom_comps if not re.fullmatch(r"C\d+", c.lcsc_part.upper())
    )
    unique_lcsc = sorted(
        {c.lcsc_part.upper() for c in bom_comps if re.fullmatch(r"C\d+", c.lcsc_part.upper())}
    )

    polarity_items: list[PolarityItem] = []
    for c in bom_comps:
        p = _classify_polarity(c)
        if p:
            polarity_items.append(p)

    blocking = [f"[{f.rule_id}] {f.title}" for f in report.findings if f.severity == "CRITICAL"]
    if blocking:
        decision = "NO_GO"
    elif score >= 80 and not missing_lcsc:
        decision = "GO"
    else:
        decision = "CONDITIONAL_GO"

    basic_hits = sum(1 for code in unique_lcsc if code in JLC_BASIC_PARTS)
    smt_checklist = [
        f"BOM 共 {len(bom_comps)} 颗器件（{len(unique_lcsc)} 种立创料号，其中本地已知基础库 {basic_hits} 种）",
        "下单前在嘉立创 SMT 3D 预览页逐一核对全部极性器件（见下方极性核对表）",
        "确认板边工艺边（>=5mm）与对角 1mm Mark 点（若拼板或双面贴片）",
        "确认嘉立创下单页层叠编号（如 JLC04161H-3313 / 7628）与阻抗控制勾选一致",
        "导出 Gerber + 钻孔文件 + BOM + CPL 坐标文件后使用嘉立创下单助手二次预览",
    ]

    return SignoffPack(
        project_name=root.name,
        project_dir=str(root),
        readiness_score=score,
        gate_decision=decision,
        total_bom_parts=len(bom_comps),
        unique_lcsc_count=len(unique_lcsc),
        missing_lcsc_designators=missing_lcsc,
        polarity_items=polarity_items,
        blocking_issues=blocking,
        smt_checklist=smt_checklist,
    )


def format_signoff_markdown(pack: SignoffPack) -> str:
    """Render a SignoffPack into a concise Chinese JLCPCB tape-out sign-off document."""
    gate_badge = {
        "GO": "✅ GO（允许投板）",
        "CONDITIONAL_GO": "🟠 CONDITIONAL_GO（整改/确认后投板）",
        "NO_GO": "🔴 NO_GO（存在阻塞项，禁止投板）",
    }.get(pack.gate_decision, pack.gate_decision)

    lines = [
        f"# 嘉立创投板 / SMT 签核单：`{pack.project_name}`",
        "",
        f"- **投板放行结论**：**{gate_badge}**（就绪度评分 `{pack.readiness_score}/100`）",
        f"- **BOM 规模**：共 `{pack.total_bom_parts}` 颗器件 ｜ `{pack.unique_lcsc_count}` 种立创编号",
        f"- **缺失立创编号位号**：`{', '.join(pack.missing_lcsc_designators) or '无'}`",
        "",
    ]

    if pack.blocking_issues:
        lines.append("## 🔴 阻塞放行项（必须先解决）")
        for b in pack.blocking_issues:
            lines.append(f"- {b}")
        lines.append("")

    lines.append(f"## 🧭 极性器件 SMT 3D 方向核对表（共 {len(pack.polarity_items)} 颗）")
    lines.append("")
    if pack.polarity_items:
        lines.append("| 位号 | 类别 | 型号 / 参数 | 立创编号 | 核对要点 |")
        lines.append("| --- | --- | --- | --- | --- |")
        for p in pack.polarity_items:
            lines.append(
                f"| `{p.designator}` | {p.category} | `{p.mpn_or_value or '-'}` | `{p.lcsc_part or '缺失'}` | {p.check_note} |"
            )
    else:
        lines.append("- 未检测到有极性器件。")

    lines.append("")
    lines.append("## 📋 投板前最终核对项")
    for item in pack.smt_checklist:
        lines.append(f"- [ ] {item}")

    return "\n".join(lines) + "\n"
