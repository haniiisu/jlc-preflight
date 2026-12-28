"""JLCPCB official stackup impedance & IPC-2221 trace ampacity calculator."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

MM_TO_MIL = 39.3700787


@dataclass(frozen=True)
class JlcStackup:
    """Official JLCPCB 4-layer / 6-layer standard stackup parameters (1oz outer copper)."""

    code: str
    layers: int
    board_thickness_mm: float
    prepreg_mm: float  # H: L1-L2 dielectric height (mm)
    er: float  # Effective dielectric constant
    outer_copper_oz: float = 1.0
    notes: str = ""

    @property
    def prepreg_mil(self) -> float:
        return self.prepreg_mm * MM_TO_MIL

    @property
    def copper_thickness_mil(self) -> float:
        return self.outer_copper_oz * 1.378


JLC_STACKUPS: dict[str, JlcStackup] = {
    "JLC04161H-7628": JlcStackup(
        code="JLC04161H-7628",
        layers=4,
        board_thickness_mm=1.6,
        prepreg_mm=0.2104,
        er=4.40,
        notes="嘉立创免费 4 层默认叠层（7628 PP），50Ω 线宽较宽适合常规板",
    ),
    "JLC04161H-3313": JlcStackup(
        code="JLC04161H-3313",
        layers=4,
        board_thickness_mm=1.6,
        prepreg_mm=0.0994,
        er=4.05,
        notes="嘉立创免费 4 层高密/高速推荐叠层（3313 PP），90Ω/100Ω 差分线更细更易扇出",
    ),
    "JLC04161H-2116": JlcStackup(
        code="JLC04161H-2116",
        layers=4,
        board_thickness_mm=1.6,
        prepreg_mm=0.1165,
        er=4.16,
        notes="嘉立创 4 层均衡叠层（2116 PP）",
    ),
    "JLC06161H-3313": JlcStackup(
        code="JLC06161H-3313",
        layers=6,
        board_thickness_mm=1.6,
        prepreg_mm=0.0994,
        er=4.05,
        notes="嘉立创免费 6 层标准叠层（3313 PP），适合 MCU+高速总线/电源分离设计",
    ),
}


def microstrip_z0(width_mil: float, height_mil: float, thickness_mil: float, er: float) -> float:
    """IPC-2141 single-ended surface microstrip characteristic impedance (Ohms)."""
    denom = 0.8 * width_mil + thickness_mil
    ratio = (5.98 * height_mil) / max(denom, 1e-6)
    if ratio <= 1.01:
        return 10.0
    return (87.0 / math.sqrt(er + 1.41)) * math.log(ratio)


def diff_microstrip_z(
    width_mil: float,
    spacing_mil: float,
    height_mil: float,
    thickness_mil: float,
    er: float,
) -> float:
    """Edge-coupled surface microstrip differential impedance (Ohms)."""
    z0 = microstrip_z0(width_mil, height_mil, thickness_mil, er)
    return 2.0 * z0 * (1.0 - 0.48 * math.exp(-0.96 * (spacing_mil / max(height_mil, 1e-6))))


def solve_single_ended_width_mil(stackup: JlcStackup, target_ohm: float = 50.0) -> float:
    """Binary-search outer-layer trace width (mil) for target single-ended impedance."""
    lo, hi = 2.0, 60.0
    for _ in range(40):
        mid = (lo + hi) / 2.0
        z = microstrip_z0(mid, stackup.prepreg_mil, stackup.copper_thickness_mil, stackup.er)
        if z > target_ohm:
            lo = mid
        else:
            hi = mid
    return round((lo + hi) / 2.0, 2)


def solve_diff_width_mil(
    stackup: JlcStackup,
    target_ohm: float = 90.0,
    spacing_mil: float = 6.0,
) -> float:
    """Binary-search outer-layer differential trace width (mil) for fixed spacing."""
    lo, hi = 2.0, 40.0
    for _ in range(40):
        mid = (lo + hi) / 2.0
        z = diff_microstrip_z(
            mid, spacing_mil, stackup.prepreg_mil, stackup.copper_thickness_mil, stackup.er
        )
        if z > target_ohm:
            lo = mid
        else:
            hi = mid
    return round((lo + hi) / 2.0, 2)


def ipc2221_ampacity_a(
    width_mil: float,
    copper_oz: float = 1.0,
    delta_t_c: float = 10.0,
    internal: bool = False,
) -> float:
    """IPC-2221 maximum safe DC current (Amps) for a PCB trace."""
    k = 0.024 if internal else 0.048
    area_mil2 = max(width_mil, 0.1) * (copper_oz * 1.378)
    return round(k * (delta_t_c ** 0.44) * (area_mil2 ** 0.725), 2)


def ipc2221_min_width_mil(
    current_a: float,
    copper_oz: float = 1.0,
    delta_t_c: float = 10.0,
    internal: bool = False,
) -> float:
    """Inverse IPC-2221: minimum trace width (mil) for a required DC current."""
    k = 0.024 if internal else 0.048
    area_mil2 = (max(current_a, 0.01) / (k * (delta_t_c ** 0.44))) ** (1.0 / 0.725)
    return round(area_mil2 / (copper_oz * 1.378), 2)


def build_stackup_recommendations(
    net_names: set[str],
    stackup_code: str = "JLC04161H-3313",
) -> dict[str, Any]:
    """Auto-detect high-speed nets in a project and compute JLC stackup trace geometry."""
    stackup = JLC_STACKUPS.get(stackup_code, JLC_STACKUPS["JLC04161H-3313"])
    upper_nets = sorted({n.upper() for n in net_names if n})

    usb_nets = [n for n in upper_nets if any(k in n for k in ("USB_D", "USB_P", "USB_N", "D+", "D-", "USBDM", "USBDP"))]
    eth_nets = [n for n in upper_nets if any(k in n for k in ("ETH_", "MDI_", "TXP", "TXN", "RXP", "RXN", "RMII", "RGMII"))]
    rf_nets = [n for n in upper_nets if any(k in n for k in ("RF_", "ANT", "WIFI_ANT", "BLE_ANT", "50OHM"))]
    can_nets = [n for n in upper_nets if any(k in n for k in ("CAN_H", "CAN_L", "CANH", "CANL"))]

    w50 = solve_single_ended_width_mil(stackup, 50.0)
    w90 = solve_diff_width_mil(stackup, 90.0, spacing_mil=6.0)
    w100 = solve_diff_width_mil(stackup, 100.0, spacing_mil=6.0)
    w120 = solve_diff_width_mil(stackup, 120.0, spacing_mil=6.0)

    detected_rules: list[dict[str, Any]] = []
    if usb_nets:
        detected_rules.append(
            {
                "bus": "USB 2.0 差分",
                "target_ohm": "90Ω 差分",
                "nets": usb_nets[:6],
                "width_mil": w90,
                "width_mm": round(w90 / MM_TO_MIL, 3),
                "spacing_mil": 6.0,
            }
        )
    if eth_nets:
        detected_rules.append(
            {
                "bus": "以太网 / 高速差分",
                "target_ohm": "100Ω 差分",
                "nets": eth_nets[:6],
                "width_mil": w100,
                "width_mm": round(w100 / MM_TO_MIL, 3),
                "spacing_mil": 6.0,
            }
        )
    if can_nets:
        detected_rules.append(
            {
                "bus": "CAN 总线差分",
                "target_ohm": "120Ω 差分",
                "nets": can_nets[:4],
                "width_mil": w120,
                "width_mm": round(w120 / MM_TO_MIL, 3),
                "spacing_mil": 6.0,
            }
        )
    if rf_nets:
        detected_rules.append(
            {
                "bus": "射频 / 天线单端",
                "target_ohm": "50Ω 单端",
                "nets": rf_nets[:4],
                "width_mil": w50,
                "width_mm": round(w50 / MM_TO_MIL, 3),
                "spacing_mil": None,
            }
        )

    return {
        "stackup": asdict(stackup),
        "reference_geometries": {
            "single_50ohm_mil": w50,
            "diff_90ohm_s6_mil": w90,
            "diff_100ohm_s6_mil": w100,
            "diff_120ohm_s6_mil": w120,
        },
        "ampacity_reference_1oz_dt10c": {
            "10mil_A": ipc2221_ampacity_a(10.0),
            "20mil_A": ipc2221_ampacity_a(20.0),
            "40mil_A": ipc2221_ampacity_a(40.0),
            "min_width_for_2A_mil": ipc2221_min_width_mil(2.0),
            "min_width_for_3A_mil": ipc2221_min_width_mil(3.0),
        },
        "detected_high_speed_rules": detected_rules,
    }
