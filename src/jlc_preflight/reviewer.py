"""Dual-stage Pre-Flight Review Engine (Stage 1: Schematic + Stage 2: PCB/DFM/SMT)."""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .impedance import build_stackup_recommendations
from .netlist import (
    NetlistGraph,
    build_netlist_from_pcb_docs,
    is_gnd_net,
    is_power_net,
)
from .parser import PRIMARY_DOC_TYPES, ComponentRecord, LogDocument, parse_v3_log_file

# Curated subset of high-frequency JLCPCB SMT Basic Library LCSC part numbers.
# Used as offline fallback when `--live-bom` is not enabled.
JLC_BASIC_PARTS: dict[str, str] = {
    "C23186": "0603 5.1kΩ ±1%",
    "C21190": "0603 1kΩ ±1%",
    "C25804": "0603 10kΩ ±1%",
    "C22775": "0603 100Ω ±1%",
    "C22975": "0603 2.2kΩ ±1%",
    "C22837": "0603 4.7kΩ ±1%",
    "C25744": "0402 10kΩ ±1%",
    "C25905": "0402 5.1kΩ ±1%",
    "C14663": "0603 100nF X7R 50V",
    "C1525": "0402 100nF X7R 16V",
    "C19702": "0805 10uF X5R 10V",
    "C15850": "0603 10uF X5R 10V",
    "C15849": "0603 1uF X5R 16V",
    "C6186": "AMS1117-3.3 SOT-223",
    "C72043": "0603 Green LED",
    "C2286": "0603 Red LED",
    "C72041": "0603 Blue LED",
    "C318884": "TS-1187A Tactile Switch",
    "C2765186": "TYPE-C 16PIN 2MD(073)",
    "C81598": "SS34 Schottky Diode",
    "C2128": "1N4148WS Switching Diode",
    "C7519": "USBLC6-2SC6 USB ESD",
}

JLC_EXTENDED_FEEDER_FEE_CNY = 20


@dataclass
class Finding:
    """A single review finding with severity, target designators, and primitive IDs."""

    rule_id: str
    stage: str  # "schematic" | "pcb_dfm" | "sync"
    severity: str  # "CRITICAL" | "WARNING" | "OPTIMIZE"
    title: str
    detail: str
    suggestion: str
    designators: list[str] = field(default_factory=list)
    primitive_ids: list[str] = field(default_factory=list)
    domain: str = "sch"  # "sch" | "pcb"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ReviewReport:
    """Complete dual-stage Pre-Flight review report for an `.eprj3` project."""

    project_dir: str
    project_name: str
    schematic_files: list[str] = field(default_factory=list)
    pcb_files: list[str] = field(default_factory=list)
    schematic_component_count: int = 0
    pcb_component_count: int = 0
    findings: list[Finding] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    @property
    def summary_counts(self) -> dict[str, int]:
        counts = {"CRITICAL": 0, "WARNING": 0, "OPTIMIZE": 0}
        for f in self.findings:
            counts[f.severity] = counts.get(f.severity, 0) + 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_dir": self.project_dir,
            "project_name": self.project_name,
            "schematic_files": self.schematic_files,
            "pcb_files": self.pcb_files,
            "schematic_component_count": self.schematic_component_count,
            "pcb_component_count": self.pcb_component_count,
            "summary": self.summary_counts,
            "metrics": self.metrics,
            "findings": [f.to_dict() for f in self.findings],
        }


def _norm(text: str) -> str:
    return (text or "").strip().lower()


def _parse_resistor_kohm(comp: ComponentRecord) -> float | None:
    if not comp.designator.upper().startswith("R"):
        return None
    raw = _norm(comp.value or comp.manufacturer_part)
    m = re.search(r"(\d+(?:\.\d+)?)\s*k", raw)
    if m:
        return float(m.group(1))
    m_k = re.search(r"(\d+)k(\d+)", raw)
    if m_k:
        return float(f"{m_k.group(1)}.{m_k.group(2)}")
    return None


def _is_resistor_value(comp: ComponentRecord, target_kohm: float, tol: float = 0.05) -> bool:
    val = _parse_resistor_kohm(comp)
    if val is None:
        return False
    return abs(val - target_kohm) <= target_kohm * tol


def _is_decoupling_cap(comp: ComponentRecord) -> bool:
    if not comp.designator.upper().startswith("C"):
        return False
    raw = _norm(comp.value or comp.manufacturer_part)
    return any(tok in raw for tok in ("100nf", "0.1uf", "104"))


def _is_esd_tvs(comp: ComponentRecord) -> bool:
    blob = _norm(f"{comp.designator} {comp.value} {comp.manufacturer_part}")
    return any(
        kw in blob
        for kw in (
            "tvs",
            "esd",
            "usblc6",
            "srv05",
            "pesd",
            "prtr5v0",
            "smbj",
            "smaj",
            "smf",
            "tpd2e",
            "tpd4e",
            "lesd",
            "esd5",
        )
    )


def _is_reverse_polarity_guard(comp: ComponentRecord) -> bool:
    blob = _norm(f"{comp.designator} {comp.value} {comp.manufacturer_part}")
    return any(
        kw in blob
        for kw in (
            "ss14",
            "ss24",
            "ss34",
            "ss54",
            "b5819",
            "1n5819",
            "mbr",
            "ao3401",
            "si2301",
            "pmos",
            "lm66100",
            "ideal diode",
            "schottky",
        )
    )


def _collect_schematic_nets(sch_docs: list[LogDocument]) -> set[str]:
    nets: set[str] = set()
    for doc in sch_docs:
        for rec in doc.by_type("WIRE") + doc.by_type("NETLABEL") + doc.by_type("PORT"):
            for key in ("net", "netName", "name", "value"):
                val = rec.get(key)
                if isinstance(val, str) and val.strip():
                    nets.add(val.strip().upper())
        for attr in doc.by_type("ATTR"):
            if str(attr.get("key") or "").lower() in ("net", "name"):
                val = attr.get("value")
                if isinstance(val, str) and val.strip():
                    nets.add(val.strip().upper())
    return nets


def _review_schematic(
    sch_docs: list[LogDocument],
    sch_comps: list[ComponentRecord],
    netlist: NetlistGraph | None = None,
) -> list[Finding]:
    findings: list[Finding] = []
    if not sch_docs:
        return findings

    has_topology = netlist is not None and not netlist.is_empty()
    comps_by_desig = {c.designator: c for c in sch_comps}

    # SCH-005: Unwired schematic check (skip if PCB/live netlist already proves electrical connectivity)
    wire_count = sum(
        len(d.by_type("WIRE")) + len(d.by_type("LINE"))
        for d in sch_docs
    )
    if len(sch_comps) >= 2 and wire_count == 0 and not has_topology:
        findings.append(
            Finding(
                rule_id="SCH-005",
                stage="schematic",
                severity="CRITICAL",
                title="原理图尚未检测到有效导线连接（WIRE=0）",
                detail=f"当前原理图已放置 {len(sch_comps)} 个器件，但未检测到 WIRE/LINE 电气连线记录。",
                suggestion="请确认原理图是否已完成连线并保存；若使用网络标签互联，也请确保引脚已通过导线引出。",
                domain="sch",
            )
        )

    # SCH-001: Type-C CC 5.1kΩ pull-down check (pin/net topology-aware when netlist available)
    typec_comps = [
        c
        for c in sch_comps
        if any(k in _norm(f"{c.designator} {c.manufacturer_part} {c.value}") for k in ("type-c", "typec", "usb-c", "usbc"))
    ]
    if typec_comps:
        if has_topology and netlist is not None:
            for usb in typec_comps:
                usb_nets = netlist.nets_of(usb.designator)
                cc_nets = sorted(n for n in usb_nets if "CC" in n.upper())
                if len(cc_nets) < 2:
                    findings.append(
                        Finding(
                            rule_id="SCH-001",
                            stage="schematic",
                            severity="CRITICAL",
                            title=f"Type-C（{usb.designator}）未检测到独立的 CC1 / CC2 网络（网表级）",
                            detail=(
                                f"在网表拓扑中，{usb.designator} 仅关联到 {len(cc_nets)} 个 CC 网络（{cc_nets or '无'}）。"
                                "若 CC1/CC2 悬空或短接共用同一网络，接入带 E-Marker 芯片的 C-to-C 线缆将无法诱骗 5V 供电。"
                            ),
                            suggestion="确保 CC1、CC2 各自独立引出，分别通过一颗独立 5.1kΩ 电阻（C23186 / C25905）下拉至 GND。",
                            designators=[usb.designator],
                            primitive_ids=[usb.primitive_id],
                            domain="sch",
                        )
                    )
                else:
                    bad_cc: list[str] = []
                    for cc_net in cc_nets:
                        r_to_gnd = [
                            r
                            for r in netlist.bridging_components(
                                cc_net, is_gnd_net, comps_by_desig, designator_prefix="R"
                            )
                            if _is_resistor_value(r, 5.1)
                        ]
                        if not r_to_gnd:
                            bad_cc.append(cc_net)
                    if bad_cc:
                        findings.append(
                            Finding(
                                rule_id="SCH-001",
                                stage="schematic",
                                severity="CRITICAL",
                                title=f"Type-C（{usb.designator}）CC 网络未通过 5.1kΩ 电阻下拉至 GND（网表级）",
                                detail=f"网表拓扑核验发现网络 {', '.join(bad_cc)} 未检测到 5.1kΩ 电阻直连 GND。",
                                suggestion="为上述每个 CC 网络分别串联一颗 5.1kΩ 下拉电阻到 GND（立创基础库 C23186）。",
                                designators=[usb.designator],
                                primitive_ids=[usb.primitive_id],
                                domain="sch",
                            )
                        )
        else:
            r_5k1 = [c for c in sch_comps if _is_resistor_value(c, 5.1)]
            if len(r_5k1) < 2 * len(typec_comps):
                findings.append(
                    Finding(
                        rule_id="SCH-001",
                        stage="schematic",
                        severity="CRITICAL",
                        title="Type-C 接口缺少独立的 5.1kΩ CC 下拉电阻",
                        detail=(
                            f"检测到 {len(typec_comps)} 个 Type-C 接口（{', '.join(c.designator for c in typec_comps)}），"
                            f"但原理图中仅找到 {len(r_5k1)} 颗 5.1kΩ 电阻。UFP 受电端要求 CC1 与 CC2 各自独立接 5.1kΩ 下拉至 GND。"
                        ),
                        suggestion="为每个 Type-C 接口的 CC1、CC2 分别增加一颗 5.1kΩ（立创基础库推荐 C23186 / C25905）下拉电阻，切勿共用单颗电阻。",
                        designators=[c.designator for c in typec_comps],
                        primitive_ids=[c.primitive_id for c in typec_comps],
                        domain="sch",
                    )
                )

    # SCH-002: I2C pull-up resistor check (net-level pull-up to power rail when netlist available)
    nets = _collect_schematic_nets(sch_docs)
    if has_topology and netlist is not None:
        nets |= set(netlist.net_members.keys())
    i2c_nets = sorted(n for n in nets if any(tok in n.upper() for tok in ("SDA", "SCL")))
    i2c_devices = [
        c
        for c in sch_comps
        if any(
            k in _norm(f"{c.manufacturer_part} {c.value}")
            for k in ("ssd1306", "oled", "bmp280", "bme280", "sht30", "sht40", "mpu6050", "at24c", "ina219", "pcf8574", "ads1115")
        )
    ]
    if has_topology and netlist is not None and i2c_nets:
        missing_pullup_nets: list[str] = []
        for net_name in i2c_nets:
            if net_name not in netlist.net_members:
                continue
            pullups = [
                r
                for r in netlist.bridging_components(
                    net_name, is_power_net, comps_by_desig, designator_prefix="R"
                )
                if (v := _parse_resistor_kohm(r)) is not None and 1.5 <= v <= 10.5
            ]
            if not pullups:
                missing_pullup_nets.append(net_name)
        if missing_pullup_nets:
            findings.append(
                Finding(
                    rule_id="SCH-002",
                    stage="schematic",
                    severity="WARNING",
                    title="I2C 网络未检测到上拉电阻直连电源轨（网表级）",
                    detail=f"网表拓扑核验发现 I2C 网络 {', '.join(missing_pullup_nets)} 未检测到 1.5kΩ~10kΩ 上拉电阻连接至电源网络（3V3/5V/VCC）。",
                    suggestion="请在上述每条 I2C 信号线上各加 1 颗 2.2kΩ~4.7kΩ 上拉电阻到逻辑电平电源（基础库 C22837 / C22975）。",
                    designators=[c.designator for c in i2c_devices],
                    primitive_ids=[c.primitive_id for c in i2c_devices],
                    domain="sch",
                )
            )
    elif i2c_nets or i2c_devices:
        pullup_candidates = [
            c
            for c in sch_comps
            if (v := _parse_resistor_kohm(c)) is not None and 1.5 <= v <= 10.5
        ]
        if len(pullup_candidates) < 2:
            findings.append(
                Finding(
                    rule_id="SCH-002",
                    stage="schematic",
                    severity="WARNING",
                    title="I2C 总线（SDA/SCL）疑似缺少上拉电阻",
                    detail=(
                        f"检测到 I2C 网络或外设（{', '.join(c.designator for c in i2c_devices) or 'SDA/SCL'}），"
                        f"但原理图中 1.5kΩ~10kΩ 电阻不足 2 颗（当前 {len(pullup_candidates)} 颗）。"
                    ),
                    suggestion="I2C 为开漏总线，请在 SDA 和 SCL 上各加 1 颗 2.2kΩ~4.7kΩ 上拉电阻（立创基础库推荐 C22837 / C22975）。",
                    designators=[c.designator for c in i2c_devices],
                    primitive_ids=[c.primitive_id for c in i2c_devices],
                    domain="sch",
                )
            )

    # SCH-003: IC / MCU decoupling capacitor check (power-rail topology-aware when netlist available)
    ics = [c for c in sch_comps if re.match(r"^U\d+", c.designator.upper())]
    if has_topology and netlist is not None and ics:
        ic_power_rails: dict[str, list[str]] = {}
        for ic in ics:
            for rail in sorted(n for n in netlist.nets_of(ic.designator) if is_power_net(n)):
                ic_power_rails.setdefault(rail, []).append(ic.designator)
        uncoupled_rails: list[str] = []
        affected_ics: list[str] = []
        for rail, rail_ics in ic_power_rails.items():
            caps = [
                c
                for c in netlist.bridging_components(
                    rail, is_gnd_net, comps_by_desig, designator_prefix="C"
                )
                if _is_decoupling_cap(c)
            ]
            if not caps:
                uncoupled_rails.append(f"{rail}({','.join(rail_ics)})")
                affected_ics.extend(rail_ics)
        if uncoupled_rails:
            uniq_ics = sorted(set(affected_ics))
            findings.append(
                Finding(
                    rule_id="SCH-003",
                    stage="schematic",
                    severity="WARNING",
                    title="芯片供电轨未检测到 100nF 去耦电容接地（网表级）",
                    detail=f"网表拓扑核验发现以下 IC 供电轨未挂接 100nF 电容至 GND：{'; '.join(uncoupled_rails)}。",
                    suggestion="在对应 IC 的电源引脚就近添加 100nF X7R 去耦电容（基础库 C14663 / C1525）直连 GND。",
                    designators=uniq_ics,
                    primitive_ids=[comps_by_desig[d].primitive_id for d in uniq_ics if d in comps_by_desig],
                    domain="sch",
                )
            )
    else:
        decoupling_caps = [c for c in sch_comps if _is_decoupling_cap(c)]
        if ics and len(decoupling_caps) < len(ics):
            findings.append(
                Finding(
                    rule_id="SCH-003",
                    stage="schematic",
                    severity="WARNING",
                    title="IC / MCU 100nF 去耦电容数量偏少",
                    detail=(
                        f"检测到 {len(ics)} 颗芯片（{', '.join(c.designator for c in ics)}），"
                        f"但仅找到 {len(decoupling_caps)} 颗 100nF 去耦电容。"
                    ),
                    suggestion="建议为每颗 IC 的每个电源引脚就近配置至少 1 颗 100nF X7R 去耦电容（立创基础库推荐 C14663 / C1525）。",
                    designators=[c.designator for c in ics],
                    primitive_ids=[c.primitive_id for c in ics],
                    domain="sch",
                )
            )

    # SCH-004: External interface ESD / TVS protection check
    ext_ifaces = [
        c
        for c in sch_comps
        if any(
            k in _norm(f"{c.designator} {c.manufacturer_part} {c.value}")
            for k in ("type-c", "typec", "usb", "can", "rs485", "rj45", "eth", "hdmi")
        )
    ]
    esd_parts = [c for c in sch_comps if _is_esd_tvs(c)]
    if ext_ifaces and not esd_parts:
        findings.append(
            Finding(
                rule_id="SCH-004",
                stage="schematic",
                severity="WARNING",
                title="对外接口缺少 ESD / TVS 静电保护器件",
                detail=(
                    f"检测到对外接口 {', '.join(c.designator for c in ext_ifaces)}，"
                    "但原理图中未发现 ESD/TVS 保护器件，热插拔或人体静电易击穿主控 IO。"
                ),
                suggestion="建议在 USB D+/D-/VBUS 或总线接口处就近增加 ESD 保护芯片（如 USBLC6-2SC6 / C7519）。",
                designators=[c.designator for c in ext_ifaces],
                primitive_ids=[c.primitive_id for c in ext_ifaces],
                domain="sch",
            )
        )

    # SCH-006: AMS1117 + High-peak-current Wi-Fi MCU / WS2812 thermal & dropout warning
    ldo_1117 = [c for c in sch_comps if "1117" in _norm(f"{c.manufacturer_part} {c.value}")]
    high_peak_loads = [
        c
        for c in sch_comps
        if any(k in _norm(f"{c.manufacturer_part} {c.value}") for k in ("esp32", "esp8266", "ws2812"))
    ]
    if ldo_1117 and high_peak_loads:
        findings.append(
            Finding(
                rule_id="SCH-006",
                stage="schematic",
                severity="WARNING",
                title="AMS1117 线性稳压器带高脉冲负载需关注压差与温升",
                detail=(
                    f"检测到 {', '.join(c.designator for c in ldo_1117)}（AMS1117）与高瞬态负载 "
                    f"{', '.join(c.designator for c in high_peak_loads)} 共存。Wi-Fi 发射瞬间电流可达 350mA~500mA，"
                    "若 5V 输入偏低或散热铜皮不足，易触发掉电重启或过热。"
                ),
                suggestion="确保 3.3V 输出端放置足够储能电容（>=22uF + 100nF）并为 SOT-223 Tab 充分铺铜；更高负载建议升级同步 Buck（如 SY8089 / TPS54302）。",
                designators=[c.designator for c in ldo_1117],
                primitive_ids=[c.primitive_id for c in ldo_1117],
                domain="sch",
            )
        )

    # SCH-007: External DC / Battery reverse-polarity protection check
    ext_power_conns = [
        c
        for c in sch_comps
        if any(
            k in _norm(f"{c.designator} {c.manufacturer_part} {c.value}")
            for k in ("dc-005", "dc_in", "barrel", "xt30", "xt60", "kf301", "bat", "battery")
        )
    ]
    if ext_power_conns and not any(_is_reverse_polarity_guard(c) for c in sch_comps):
        findings.append(
            Finding(
                rule_id="SCH-007",
                stage="schematic",
                severity="WARNING",
                title="外部直流/电池供电入口缺少防反接保护",
                detail=(
                    f"检测到外部供电接口 {', '.join(c.designator for c in ext_power_conns)}，"
                    "但未检测到串联肖特基二极管（如 SS34）或 PMOS（如 AO3401）防反接电路。"
                ),
                suggestion="大电流场景推荐使用 PMOS 防反接电路，中小电流可串联基础库肖特基二极管 SS34（C81598）。",
                designators=[c.designator for c in ext_power_conns],
                primitive_ids=[c.primitive_id for c in ext_power_conns],
                domain="sch",
            )
        )

    return findings


def _review_pcb_and_smt(
    sch_comps: list[ComponentRecord],
    pcb_docs: list[LogDocument],
    pcb_comps: list[ComponentRecord],
    live_bom_info: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[Finding], dict[str, Any]]:
    findings: list[Finding] = []
    metrics: dict[str, Any] = {}

    # SYNC-001: Schematic <-> PCB designator consistency
    sch_bom_designators = {c.designator for c in sch_comps if c.add_into_bom}
    pcb_designators = {c.designator for c in pcb_comps}
    if sch_bom_designators and pcb_docs:
        missing_on_pcb = sorted(sch_bom_designators - pcb_designators)
        extra_on_pcb = sorted(pcb_designators - sch_bom_designators)
        if missing_on_pcb:
            findings.append(
                Finding(
                    rule_id="SYNC-001",
                    stage="sync",
                    severity="CRITICAL",
                    title="原理图器件未同步至 PCB",
                    detail=f"以下 {len(missing_on_pcb)} 个原理图 BOM 器件在 PCB 中缺失：{', '.join(missing_on_pcb)}。",
                    suggestion="请在嘉立创 EDA 中执行「设计 -> 更新/转换原理图到 PCB」，确保所有器件已导入并完成布局。",
                    designators=missing_on_pcb,
                    domain="pcb",
                )
            )
        if extra_on_pcb:
            findings.append(
                Finding(
                    rule_id="SYNC-001",
                    stage="sync",
                    severity="WARNING",
                    title="PCB 存在原理图未登记的多余位号",
                    detail=f"以下位号仅出现在 PCB 中：{', '.join(extra_on_pcb)}。",
                    suggestion="确认是否为机械定位孔/测试点，若是电气器件请补回原理图保持网表一致。",
                    designators=extra_on_pcb,
                    domain="pcb",
                )
            )

    # PCB-001, PCB-002, PCB-003, PCB-004
    active_pcbs = [d for d in pcb_docs if len(d.extract_components()) > 0]
    for pcb in active_pcbs:
        tracks = pcb.by_type("LINE") + pcb.by_type("TRACK") + pcb.by_type("ARC")
        vias = pcb.by_type("VIA")
        pads = pcb.by_type("PAD")
        texts = pcb.by_type("TEXT") + pcb.by_type("STRING")
        pad_nets = pcb.by_type("PAD_NET")
        layer_phys = pcb.by_type("LAYER_PHYS")

        metrics["pcb_tracks"] = len(tracks)
        metrics["pcb_vias"] = len(vias)
        metrics["pcb_pad_nets"] = len(pad_nets)
        metrics["pcb_layer_phys_count"] = len(layer_phys)

        if len(tracks) == 0 and len(pad_nets) > 0:
            findings.append(
                Finding(
                    rule_id="PCB-001",
                    stage="pcb_dfm",
                    severity="CRITICAL",
                    title=f"PCB（{pcb.path.name}）尚未完成布线（走线数=0）",
                    detail=f"检测到 {len(pcb.extract_components())} 个已放置封装与 {len(pad_nets)} 个焊盘网络，但铜皮走线（LINE/TRACK）数量为 0。",
                    suggestion="投板前请完成全部飞线连接，并运行嘉立创 EDA 内置 DRC 与敷铜重建。",
                    domain="pcb",
                )
            )
        else:
            narrow_tracks = [
                t for t in tracks if isinstance(t.get("lineWidth"), (int, float)) and 0 < t["lineWidth"] < 5.0
            ]
            if narrow_tracks:
                findings.append(
                    Finding(
                        rule_id="PCB-001",
                        stage="pcb_dfm",
                        severity="WARNING",
                        title="存在超细走线（< 5 mil），可能触发工艺加价或良率风险",
                        detail=f"在 {pcb.path.name} 中检测到 {len(narrow_tracks)} 段线宽小于 5 mil（0.127mm）的走线。",
                        suggestion="普通信号线建议 >= 6 mil，电源线按电流 >= 15~25 mil，避免落入嘉立创 3.5mil 高精度加价区间。",
                        primitive_ids=[str(t.get("_id", "")) for t in narrow_tracks[:10] if t.get("_id")],
                        domain="pcb",
                    )
                )

        # PCB-002: Via drill / annular ring process check (0.3mm ≈ 11.81 mil)
        small_vias = []
        for v in vias:
            hole = v.get("holeDiameter", v.get("holeSize"))
            outer = v.get("diameter", v.get("viaDiameter"))
            if isinstance(hole, (int, float)) and 0 < hole < 11.8:
                small_vias.append(v)
            elif (
                isinstance(hole, (int, float))
                and isinstance(outer, (int, float))
                and (outer - hole) / 2.0 < 3.5
            ):
                small_vias.append(v)
        if small_vias:
            findings.append(
                Finding(
                    rule_id="PCB-002",
                    stage="pcb_dfm",
                    severity="WARNING",
                    title="存在小孔径或窄焊环过孔，可能触发工艺加价或钻偏风险",
                    detail=f"在 {pcb.path.name} 中检测到 {len(small_vias)} 颗过孔孔径 < 0.3mm（11.8 mil）或单边焊环 < 3.5 mil。",
                    suggestion="嘉立创常规免费工艺推荐 0.3mm/0.6mm（12/24 mil）过孔；大电流电源换层请使用多过孔阵列分流。",
                    primitive_ids=[str(v.get("_id", "")) for v in small_vias[:10] if v.get("_id")],
                    domain="pcb",
                )
            )

        # PCB-003: Stackup physical parameters check for multi-layer boards
        if len(layer_phys) >= 4:
            unset_phys = [
                lp
                for lp in layer_phys
                if not lp.get("material") or not lp.get("thickness")
            ]
            if unset_phys:
                findings.append(
                    Finding(
                        rule_id="PCB-003",
                        stage="pcb_dfm",
                        severity="WARNING",
                        title="多层板物理叠层参数（材质/厚度/介电常数）未配置完整",
                        detail=(
                            f"在 {pcb.path.name} 中检测到 {len(layer_phys)} 条物理层定义，"
                            f"其中 {len(unset_phys)} 条的 material 或 thickness 为空/0，无法准确核验阻抗线宽。"
                        ),
                        suggestion="建议在「层叠管理器」中套用嘉立创免费标准 4 层/6 层叠层（如 JLC04161H-7628），再校验 USB 90Ω / 射频 50Ω 线宽。",
                        domain="pcb",
                    )
                )

        # PCB-004: Silkscreen-on-pad proximity check (layer 3=TopSilk, 4=BotSilk vs 1=Top, 2=Bot, 11=Multi)
        silk_collisions: list[str] = []
        silk_side_map = {3: {1, 11}, 4: {2, 11}}
        for txt in texts:
            t_layer = txt.get("layerId")
            tx, ty = txt.get("x"), txt.get("y")
            if t_layer not in silk_side_map or not isinstance(tx, (int, float)) or not isinstance(ty, (int, float)):
                continue
            target_pad_layers = silk_side_map[t_layer]
            for pad in pads:
                px, py = pad.get("x"), pad.get("y")
                if pad.get("layerId") not in target_pad_layers:
                    continue
                if isinstance(px, (int, float)) and isinstance(py, (int, float)):
                    if math.hypot(tx - px, ty - py) < 15.0:
                        if txt.get("_id"):
                            silk_collisions.append(str(txt["_id"]))
                        break
        if silk_collisions:
            findings.append(
                Finding(
                    rule_id="PCB-004",
                    stage="pcb_dfm",
                    severity="WARNING",
                    title="检测到丝印文字与同侧焊盘过近（疑似丝印压焊盘）",
                    detail=f"在 {pcb.path.name} 中发现 {len(silk_collisions)} 处丝印文字锚点距同侧焊盘中心 < 15 mil，制板时丝印将被阻焊削切导致位号残缺。",
                    suggestion="调整丝印位置避开焊盘与过孔开窗，确保位号与极性标识清晰可读。",
                    primitive_ids=silk_collisions[:10],
                    domain="pcb",
                )
            )

    # SMT-001 & SMT-002: BOM LCSC completeness & JLC Basic Library cost optimization
    bom_comps = [c for c in sch_comps if c.add_into_bom]
    if bom_comps:
        missing_lcsc = [
            c for c in bom_comps if not re.fullmatch(r"C\d+", c.lcsc_part.upper())
        ]
        if missing_lcsc:
            findings.append(
                Finding(
                    rule_id="SMT-001",
                    stage="pcb_dfm",
                    severity="WARNING",
                    title="部分 BOM 器件缺少有效的立创商城编号（Cxxxx）",
                    detail=f"共 {len(missing_lcsc)} 个器件未填写标准 C 编号：{', '.join(c.designator for c in missing_lcsc)}。",
                    suggestion="在嘉立创 EDA 器件属性中补齐立创编号，确保 SMT 下单时自动匹配物料与封装坐标。",
                    designators=[c.designator for c in missing_lcsc],
                    primitive_ids=[c.primitive_id for c in missing_lcsc],
                    domain="sch",
                )
            )

        unique_lcsc = sorted(
            {c.lcsc_part.upper() for c in bom_comps if re.fullmatch(r"C\d+", c.lcsc_part.upper())}
        )

        if live_bom_info:
            basic_codes = [
                code
                for code in unique_lcsc
                if "basic" in _norm(str(live_bom_info.get(code, {}).get("partClass", "")))
            ]
            extended_codes = [
                code
                for code in unique_lcsc
                if "extended" in _norm(str(live_bom_info.get(code, {}).get("partClass", "")))
            ]
            unknown_codes = [
                code for code in unique_lcsc if code not in basic_codes and code not in extended_codes
            ]
            est_fee = len(extended_codes) * JLC_EXTENDED_FEEDER_FEE_CNY
            metrics["bom_source"] = "live_lcsc_api"
            metrics["bom_unique_lcsc"] = len(unique_lcsc)
            metrics["bom_basic_count"] = len(basic_codes)
            metrics["bom_extended_count"] = len(extended_codes)
            metrics["bom_unknown_count"] = len(unknown_codes)
            metrics["estimated_extended_fee_cny"] = est_fee

            if extended_codes:
                ext_comps = [c for c in bom_comps if c.lcsc_part.upper() in extended_codes]
                items_desc = ", ".join(
                    f"{c.designator}({c.lcsc_part}/{c.manufacturer_part or c.value})"
                    for c in ext_comps[:10]
                )
                findings.append(
                    Finding(
                        rule_id="SMT-002",
                        stage="pcb_dfm",
                        severity="OPTIMIZE",
                        title=f"嘉立创 SMT 在线精准核算：{len(extended_codes)} 种扩展库料号（预估换料费约 ¥{est_fee}）",
                        detail=(
                            f"已通过嘉立创官方器件库实时核验 {len(unique_lcsc)} 种 BOM 料号："
                            f"基础库 {len(basic_codes)} 种，扩展库 {len(extended_codes)} 种，未识别 {len(unknown_codes)} 种。"
                            f"扩展库明细：{items_desc}。"
                        ),
                        suggestion="对非核心器件（常规阻容、二极管、通用接插件/LDO）优先替换为嘉立创 Basic Part，可直接省去对应 ¥20/种 换料费。",
                        designators=[c.designator for c in ext_comps],
                        primitive_ids=[c.primitive_id for c in ext_comps],
                        domain="sch",
                    )
                )
        else:
            known_basic = [code for code in unique_lcsc if code in JLC_BASIC_PARTS]
            non_basic_codes = [code for code in unique_lcsc if code not in JLC_BASIC_PARTS]
            metrics["bom_source"] = "offline_curated"
            metrics["bom_unique_lcsc"] = len(unique_lcsc)
            metrics["bom_known_basic_count"] = len(known_basic)
            metrics["bom_review_extended_count"] = len(non_basic_codes)

            if non_basic_codes:
                non_basic_comps = [
                    c for c in bom_comps if c.lcsc_part.upper() in non_basic_codes
                ]
                items_desc = ", ".join(
                    f"{c.designator}({c.lcsc_part}/{c.manufacturer_part or c.value})"
                    for c in non_basic_comps[:8]
                )
                findings.append(
                    Finding(
                        rule_id="SMT-002",
                        stage="pcb_dfm",
                        severity="OPTIMIZE",
                        title="嘉立创 SMT 扩展库核验与降本提示",
                        detail=(
                            f"BOM 共 {len(unique_lcsc)} 种立创料号，其中 {len(known_basic)} 种已命中本地高频基础库，"
                            f"其余 {len(non_basic_codes)} 种待确认是否为扩展库（可追加 `--live-bom` 联网精确核算换料费）：{items_desc}。"
                        ),
                        suggestion="常规阻容、二极管、通用 LDO 优先选用嘉立创 SMT 基础库料号，可将小批量贴片换料费降至最低。",
                        designators=[c.designator for c in non_basic_comps],
                        primitive_ids=[c.primitive_id for c in non_basic_comps],
                        domain="sch",
                    )
                )

    return findings, metrics


def review_eprj3_dir(
    project_dir: str | Path,
    *,
    live_bom_info: dict[str, dict[str, Any]] | None = None,
    netlist: NetlistGraph | None = None,
    stackup_code: str = "JLC04161H-3313",
) -> ReviewReport:
    """Run Stage 1 (Schematic) + Stage 2 (PCB/DFM/SMT) review on an `.eprj3` folder."""
    root = Path(project_dir).resolve()
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Project directory not found: {root}")

    sch_docs: list[LogDocument] = []
    pcb_docs: list[LogDocument] = []
    sch_files: list[str] = []
    pcb_files: list[str] = []

    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        ext = path.suffix.lower()
        if ext not in (".esch2", ".epcb2"):
            continue
        sections = parse_v3_log_file(path)
        if not sections:
            continue
        primary = next(
            (s for s in reversed(sections) if s.doc_type in PRIMARY_DOC_TYPES),
            sections[-1],
        )
        rel = path.relative_to(root).as_posix()
        if primary.doc_type == "SCH_PAGE":
            sch_docs.append(primary)
            sch_files.append(rel)
        elif primary.doc_type == "PCB":
            pcb_docs.append(primary)
            pcb_files.append(rel)

    sch_comps = [c for d in sch_docs for c in d.extract_components()]
    pcb_comps = [c for d in pcb_docs for c in d.extract_components()]

    resolved_netlist = netlist if (netlist and not netlist.is_empty()) else build_netlist_from_pcb_docs(pcb_docs)
    sch_findings = _review_schematic(sch_docs, sch_comps, netlist=resolved_netlist)
    pcb_findings, metrics = _review_pcb_and_smt(
        sch_comps, pcb_docs, pcb_comps, live_bom_info=live_bom_info
    )
    metrics["netlist_source"] = resolved_netlist.source
    metrics["netlist_net_count"] = len(resolved_netlist.net_members)
    all_nets = _collect_schematic_nets(sch_docs) | set(resolved_netlist.net_members.keys())
    metrics["stackup_impedance"] = build_stackup_recommendations(all_nets, stackup_code=stackup_code)

    severity_order = {"CRITICAL": 0, "WARNING": 1, "OPTIMIZE": 2}
    all_findings = sorted(
        [*sch_findings, *pcb_findings],
        key=lambda f: (severity_order.get(f.severity, 9), f.rule_id),
    )

    return ReviewReport(
        project_dir=str(root),
        project_name=root.name,
        schematic_files=sch_files,
        pcb_files=pcb_files,
        schematic_component_count=len(sch_comps),
        pcb_component_count=len(pcb_comps),
        findings=all_findings,
        metrics=metrics,
    )


def format_markdown(report: ReviewReport) -> str:
    """Render a ReviewReport into a concise, actionable Chinese Markdown report."""
    counts = report.summary_counts
    lines = [
        f"# JLC-PreFlight 打板前终审报告：`{report.project_name}`",
        "",
        f"- **工程路径**：`{report.project_dir}`",
        f"- **原理图文件**：{', '.join(f'`{f}`' for f in report.schematic_files) or '无'}（共 {report.schematic_component_count} 个器件）",
        f"- **PCB 文件**：{', '.join(f'`{f}`' for f in report.pcb_files) or '无'}（共 {report.pcb_component_count} 个封装）",
        f"- **审查结论**：🔴 CRITICAL `{counts['CRITICAL']}` ｜ 🟠 WARNING `{counts['WARNING']}` ｜ 🟢 OPTIMIZE `{counts['OPTIMIZE']}`",
    ]
    if report.metrics.get("netlist_net_count", 0) > 0:
        lines.append(
            f"- **电气网表拓扑**：已启用网表级引脚校验（来源 `{report.metrics.get('netlist_source')}`，共 `{report.metrics.get('netlist_net_count')}` 个网络）"
        )
    if report.metrics.get("bom_source") == "live_lcsc_api":
        lines.append(
            f"- **嘉立创 SMT 在线核算**：基础库 `{report.metrics.get('bom_basic_count', 0)}` 种 ｜ "
            f"扩展库 `{report.metrics.get('bom_extended_count', 0)}` 种 ｜ "
            f"预估换料费 `¥{report.metrics.get('estimated_extended_fee_cny', 0)}`"
        )
    lines.append("")

    if not report.findings:
        lines.append("✅ 未发现阻塞性防呆或 DFM 风险项，建议配合嘉立创 EDA 内置 DRC 完成最终投板核验。")
        return "\n".join(lines)

    badge = {"CRITICAL": "🔴 CRITICAL", "WARNING": "🟠 WARNING", "OPTIMIZE": "🟢 OPTIMIZE"}
    lines.append("## 审查明细")
    lines.append("")
    for idx, f in enumerate(report.findings, 1):
        lines.append(f"### {idx}. [{badge.get(f.severity, f.severity)}] `{f.rule_id}` {f.title}")
        if f.designators:
            lines.append(f"- **涉及位号**：`{', '.join(f.designators)}`")
        if f.primitive_ids:
            sample_ids = " ".join(f.primitive_ids[:5])
            lines.append(f"- **编辑器定位命令**：`python -m jlc_preflight.cli locate --domain {f.domain} {sample_ids}`")
        lines.append(f"- **问题描述**：{f.detail}")
        lines.append(f"- **整改建议**：{f.suggestion}")
        lines.append("")

    return "\n".join(lines)
