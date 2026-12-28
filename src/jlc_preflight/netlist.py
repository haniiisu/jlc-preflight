"""Pin-to-net electrical topology graph builder for JLCEDA Pro projects."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from .parser import ComponentRecord, LogDocument

GND_NET_PATTERNS = ("GND", "PGND", "AGND", "DGND", "VSS", "GNDA", "GNDD", "0V")
POWER_NET_REGEX = re.compile(
    r"^(VCC|VDD|VBUS|VIN|VSYS|VBAT|VOUT|AVCC|DVCC|AVDD|DVDD|\+?3V3|\+?3\.3V|\+?5V|\+?1V8|\+?1\.8V|\+?1V2|\+?1V1|\+?12V|\+?24V)",
    re.IGNORECASE,
)


def is_gnd_net(net_name: str) -> bool:
    up = (net_name or "").strip().upper()
    if not up:
        return False
    return up in GND_NET_PATTERNS or up.startswith("GND_") or up.endswith("_GND")


def is_power_net(net_name: str) -> bool:
    up = (net_name or "").strip().upper()
    if not up or is_gnd_net(up):
        return False
    return bool(POWER_NET_REGEX.match(up)) or any(
        tok in up for tok in ("_3V3", "_5V", "_VCC", "_VDD", "3V3_", "5V_")
    )


@dataclass
class NetlistGraph:
    """Bidirectional pin-level electrical connectivity graph."""

    source: str = "none"  # "pcb_pad_net" | "jlceda_netlist_json" | "none"
    component_pins: dict[str, dict[str, str]] = field(default_factory=dict)
    net_members: dict[str, list[tuple[str, str]]] = field(default_factory=dict)

    def add_pin(self, designator: str, pin: str, net_name: str) -> None:
        desig = (designator or "").strip()
        net = (net_name or "").strip()
        pin_s = str(pin or "").strip()
        if not desig or not net:
            return
        self.component_pins.setdefault(desig, {})[pin_s] = net
        members = self.net_members.setdefault(net, [])
        pair = (desig, pin_s)
        if pair not in members:
            members.append(pair)

    def is_empty(self) -> bool:
        return len(self.net_members) == 0

    def nets_of(self, designator: str) -> set[str]:
        return set(self.component_pins.get(designator, {}).values())

    def components_on_net(self, net_name: str) -> set[str]:
        return {desig for desig, _pin in self.net_members.get(net_name, [])}

    def bridging_components(
        self,
        net_a: str,
        predicate_b: Any,
        components_by_desig: dict[str, ComponentRecord],
        *,
        designator_prefix: str | None = None,
    ) -> list[ComponentRecord]:
        """Return components connected to `net_a` on one pin and a net matching `predicate_b` on another."""
        matched: list[ComponentRecord] = []
        for desig in sorted(self.components_on_net(net_a)):
            if designator_prefix and not desig.upper().startswith(designator_prefix.upper()):
                continue
            comp = components_by_desig.get(desig)
            if not comp:
                continue
            other_nets = self.nets_of(desig) - {net_a}
            if any(predicate_b(n) for n in other_nets):
                matched.append(comp)
        return matched


def build_netlist_from_pcb_docs(pcb_docs: list[LogDocument]) -> NetlistGraph:
    """Extract exact pin-to-net connectivity from `.epcb2` `PAD_NET` records."""
    graph = NetlistGraph(source="pcb_pad_net")
    for pcb in pcb_docs:
        id_to_desig = {c.primitive_id: c.designator for c in pcb.extract_components()}
        for rec in pcb.by_type("PAD_NET"):
            net = str(rec.get("padNet") or "").strip()
            if not net:
                continue
            raw_id = str(rec.get("_id") or "")
            # Format: ["PAD_NET", "<comp_primitive_id>", "<pin_num>", "<pad_id>"]
            try:
                parts = json.loads(raw_id)
            except json.JSONDecodeError:
                continue
            if not isinstance(parts, list) or len(parts) < 3:
                continue
            comp_id = str(parts[1])
            pin_num = str(parts[2])
            desig = id_to_desig.get(comp_id)
            if desig:
                graph.add_pin(desig, pin_num, net)
    if graph.is_empty():
        graph.source = "none"
    return graph


def build_netlist_from_jlceda_json(netlist_text: str) -> NetlistGraph:
    """Parse `eda.sch_Netlist.getNetlist('JLCEDA')` JSON string into a NetlistGraph."""
    graph = NetlistGraph(source="jlceda_netlist_json")
    if not netlist_text or not netlist_text.strip():
        graph.source = "none"
        return graph
    try:
        data = json.loads(netlist_text)
    except json.JSONDecodeError:
        graph.source = "none"
        return graph

    components = data.get("components") if isinstance(data, dict) else None
    if isinstance(components, list):
        for comp in components:
            if not isinstance(comp, dict):
                continue
            desig = str(comp.get("designator") or comp.get("props", {}).get("Designator") or "").strip()
            pins = comp.get("pins")
            if isinstance(pins, dict):
                for pin_num, net_val in pins.items():
                    if isinstance(net_val, str):
                        graph.add_pin(desig, str(pin_num), net_val)
                    elif isinstance(net_val, dict):
                        graph.add_pin(desig, str(pin_num), str(net_val.get("net") or net_val.get("name") or ""))
            elif isinstance(pins, list):
                for p in pins:
                    if isinstance(p, dict):
                        graph.add_pin(
                            desig,
                            str(p.get("number") or p.get("pin") or ""),
                            str(p.get("net") or p.get("netName") or ""),
                        )

    if graph.is_empty():
        graph.source = "none"
    return graph
