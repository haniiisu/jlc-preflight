"""Confirmation-gated semi-automatic schematic repair engine (Stage 3)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .bridge import JlcEdaBridge
from .reviewer import ReviewReport


@dataclass
class FixAction:
    """A single confirmable repair action targeting a review finding."""

    rule_id: str
    title: str
    lcsc_part: str
    part_label: str
    quantity: int = 1
    target_designators: list[str] = field(default_factory=list)
    base_x: float = 300.0
    base_y: float = 300.0
    step_x: float = 120.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_fix_plan(
    report: ReviewReport,
    *,
    only_rules: set[str] | None = None,
) -> list[FixAction]:
    """Generate a deterministic, safe repair plan from a ReviewReport.

    Default fixes map directly to JLCPCB Basic Library parts so every
    auto-placed protection/pull-down component is zero-feeder-fee friendly.
    """
    actions: list[FixAction] = []
    row_y = 320.0

    for finding in report.findings:
        if only_rules and finding.rule_id not in only_rules:
            continue

        if finding.rule_id == "SCH-001":
            qty = max(2, 2 * max(1, len(finding.designators)))
            actions.append(
                FixAction(
                    rule_id="SCH-001",
                    title="补放 Type-C CC1/CC2 独立 5.1kΩ 下拉电阻（立创基础库）",
                    lcsc_part="C23186",
                    part_label="0603 5.1kΩ ±1% (C23186)",
                    quantity=qty,
                    target_designators=list(finding.designators),
                    base_x=280.0,
                    base_y=row_y,
                )
            )
            row_y += 140.0

        elif finding.rule_id == "SCH-002":
            actions.append(
                FixAction(
                    rule_id="SCH-002",
                    title="补放 I2C（SDA/SCL）4.7kΩ 上拉电阻（立创基础库）",
                    lcsc_part="C22837",
                    part_label="0603 4.7kΩ ±1% (C22837)",
                    quantity=2,
                    target_designators=list(finding.designators),
                    base_x=280.0,
                    base_y=row_y,
                )
            )
            row_y += 140.0

        elif finding.rule_id == "SCH-003":
            qty = max(1, len(finding.designators))
            actions.append(
                FixAction(
                    rule_id="SCH-003",
                    title="补放 IC/MCU 100nF 电源去耦电容（立创基础库）",
                    lcsc_part="C14663",
                    part_label="0603 100nF X7R 50V (C14663)",
                    quantity=qty,
                    target_designators=list(finding.designators),
                    base_x=280.0,
                    base_y=row_y,
                )
            )
            row_y += 140.0

        elif finding.rule_id == "SCH-004":
            actions.append(
                FixAction(
                    rule_id="SCH-004",
                    title="补放对外接口 USB ESD 静电保护芯片（立创基础库）",
                    lcsc_part="C7519",
                    part_label="USBLC6-2SC6 SOT-23-6 (C7519)",
                    quantity=max(1, len(finding.designators)),
                    target_designators=list(finding.designators),
                    base_x=280.0,
                    base_y=row_y,
                )
            )
            row_y += 140.0

    return actions


def apply_fix_plan(
    bridge: JlcEdaBridge,
    actions: list[FixAction],
    *,
    session_id: str | None = None,
    select_placed: bool = True,
) -> dict[str, Any]:
    """Execute a confirmed fix plan inside the currently open JLCEDA Pro schematic."""
    placed: list[dict[str, Any]] = []
    placed_ids: list[str] = []

    for action in actions:
        for i in range(action.quantity):
            x = action.base_x + i * action.step_x
            y = action.base_y
            res = bridge.place_schematic_part_by_lcsc(
                action.lcsc_part,
                x,
                y,
                session_id=session_id,
            )
            res["rule_id"] = action.rule_id
            res["part_label"] = action.part_label
            placed.append(res)
            pid = res.get("primitiveId")
            if pid:
                placed_ids.append(str(pid))

    locate_result: dict[str, Any] | None = None
    if select_placed and placed_ids:
        locate_result = bridge.locate_primitives(
            placed_ids, domain="sch", session_id=session_id
        )

    if placed:
        bridge.toast(
            f"JLC-PreFlight 已补放 {len(placed)} 颗基础库防呆器件，请连线后复检！",
            session_id=session_id,
            level="info",
            duration=4,
        )

    return {
        "applied_count": len(placed),
        "placed": placed,
        "locate": locate_result,
    }
