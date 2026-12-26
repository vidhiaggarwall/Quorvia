"""Deterministic Stage A SUMO assets: network builder and seeded demand.

Stdlib only, so the builder can run as `simulation/build_network.py` before any
backend package is installed. The generated `.net.xml` is produced by
`netconvert` from checked-in node/edge sources, then patched to an explicit
six-phase signal program matching the domain model:

    NS green -> NS yellow (3 s) -> all-red (2 s)
             -> EW green -> EW yellow (3 s) -> all-red (2 s) -> NS green ...

Only straight-through connections are kept (Stage A scope). The all-red phases
reserve the pedestrian clearance interval from the domain model.
"""

from __future__ import annotations

import random
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from app.simulation.discovery import find_netconvert_binary, require_sumo_binary

ARM_LENGTH_M = 100.0
LANE_SPEED_MPS = 13.89  # ~50 km/h
NS_INCOMING = ("fromN", "fromS")
EW_INCOMING = ("fromE", "fromW")
APPROACH_EDGES = {
    "N": "fromN",
    "E": "fromE",
    "S": "fromS",
    "W": "fromW",
}
OPPOSITE_EDGE = {"N": "toS", "E": "toW", "S": "toN", "W": "toE"}


@dataclass(frozen=True)
class DemandScenario:
    """Seeded demand profile. Rates are vehicles/hour per approach."""

    scenario_id: str
    duration_s: int
    hourly_rate_by_approach: dict[str, float]
    description: str = ""

    def validate(self) -> None:
        if self.duration_s <= 0:
            raise ValueError("duration_s must be positive")
        if set(self.hourly_rate_by_approach) != {"N", "E", "S", "W"}:
            raise ValueError("hourly rates must cover N, E, S, W")
        for approach, rate in self.hourly_rate_by_approach.items():
            if rate < 0:
                raise ValueError(f"rate for {approach} must be non-negative")


SCENARIOS: dict[str, DemandScenario] = {}


def _register(scenario: DemandScenario) -> None:
    scenario.validate()
    SCENARIOS[scenario.scenario_id] = scenario


_register(
    DemandScenario(
        "low-v1",
        900,
        {"N": 150.0, "E": 150.0, "S": 150.0, "W": 150.0},
        "Low uniform demand (600 veh/h total entering).",
    )
)
_register(
    DemandScenario(
        "medium-v1",
        900,
        {"N": 400.0, "E": 400.0, "S": 400.0, "W": 400.0},
        "Medium uniform demand (1600 veh/h total entering).",
    )
)
_register(
    DemandScenario(
        "peak-v1",
        900,
        {"N": 750.0, "E": 750.0, "S": 750.0, "W": 750.0},
        "Peak uniform demand (3000 veh/h total entering).",
    )
)
_register(
    DemandScenario(
        "unbalanced-v1",
        900,
        {"N": 750.0, "E": 150.0, "S": 700.0, "W": 100.0},
        "Unbalanced directional demand, heavy north-south.",
    )
)


def get_scenario(scenario_id: str) -> DemandScenario:
    try:
        return SCENARIOS[scenario_id]
    except KeyError:
        available = ", ".join(sorted(SCENARIOS))
        raise ValueError(f"unknown scenario {scenario_id!r}; available: {available}") from None


def nodes_xml() -> str:
    return """<nodes>
    <node id="J" x="0.0" y="0.0" type="traffic_light"/>
    <node id="N" x="0.0" y="100.0" type="dead_end"/>
    <node id="S" x="0.0" y="-100.0" type="dead_end"/>
    <node id="E" x="100.0" y="0.0" type="dead_end"/>
    <node id="W" x="-100.0" y="0.0" type="dead_end"/>
</nodes>
"""


def edges_xml() -> str:
    edges = [
        ("fromN", "N", "J"),
        ("toS", "J", "S"),
        ("fromS", "S", "J"),
        ("toN", "J", "N"),
        ("fromE", "E", "J"),
        ("toW", "J", "W"),
        ("fromW", "W", "J"),
        ("toE", "J", "E"),
    ]
    lines = "\n".join(
        f'    <edge id="{edge_id}" from="{src}" to="{dst}" numLanes="1" speed="{LANE_SPEED_MPS}"/>'
        for edge_id, src, dst in edges
    )
    return f"<edges>\n{lines}\n</edges>\n"


def generate_routes(scenario: DemandScenario, seed: int, path: Path) -> Path:
    """Write a reproducible through-movement route file (Poisson arrivals)."""
    scenario.validate()
    rng = random.Random(seed)
    vehicles: list[tuple[float, str, str]] = []

    for approach, rate_per_hour in scenario.hourly_rate_by_approach.items():
        if rate_per_hour <= 0:
            continue
        mean_gap_s = 3600.0 / rate_per_hour
        depart = rng.expovariate(1.0 / mean_gap_s)
        counter = 0
        while depart < scenario.duration_s:
            vehicles.append((depart, f"{scenario.scenario_id}.{approach}.{counter}", approach))
            counter += 1
            depart += rng.expovariate(1.0 / mean_gap_s)

    vehicles.sort(key=lambda item: (item[0], item[1]))
    lines = [
        "<routes>",
        '    <vType id="car" length="4.5" maxSpeed="13.89"/>',
    ]
    for approach in ("N", "E", "S", "W"):
        if approach in scenario.hourly_rate_by_approach:
            route_line = (
                f'    <route id="r_{approach}" '
                f'edges="{APPROACH_EDGES[approach]} {OPPOSITE_EDGE[approach]}"/>'
            )
            lines.append(route_line)
    for serial, (depart, vehicle_id, approach) in enumerate(vehicles):
        lines.append(
            f'    <vehicle id="{vehicle_id}_{serial}" depart="{depart:.2f}" '
            f'departPos="free" departLane="best" route="r_{approach}"/>'
        )
    lines.append("</routes>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _phase_state(
    connections: list[ET.Element], green_incoming: tuple[str, ...], yellow_incoming: tuple[str, ...]
) -> str:
    chars = ["r"] * (max(int(c.get("linkIndex", "0")) for c in connections) + 1)
    for connection in connections:
        # Stage A serves straight-through movements only; every other
        # connection stays red in all phases.
        if connection.get("dir") != "s":
            continue
        index = int(connection.get("linkIndex", "0"))
        incoming = connection.get("from", "")
        if incoming in green_incoming:
            chars[index] = "G"
        elif incoming in yellow_incoming:
            chars[index] = "y"
    return "".join(chars)


def patch_signal_program(net_path: Path) -> None:
    """Replace the guessed tlLogic with the explicit Stage A program.

    Every connection netconvert created is kept (junction request indices
    reference them), but only straight-through movements ever receive green
    or yellow; turning movements stay red in all phases, matching the
    Stage A through-only scope.
    """
    tree = ET.parse(net_path)
    root = tree.getroot()

    kept = [element for element in root if elem_is_connection(element) and element.get("tl") == "J"]
    if not kept:
        raise RuntimeError("netconvert produced no J connections to patch")

    tl_logic = root.find("./tlLogic[@id='J']")
    if tl_logic is None:
        raise RuntimeError("generated network has no tlLogic for junction J")
    for child in list(tl_logic):
        tl_logic.remove(child)
    tl_logic.set("type", "static")
    tl_logic.set("programID", "0")
    tl_logic.set("offset", "0")

    phase_specs = [
        ("NS", 20.0, NS_INCOMING, ()),
        ("NS_yellow", 3.0, (), NS_INCOMING),
        ("all_red_to_EW", 2.0, (), ()),
        ("EW", 20.0, EW_INCOMING, ()),
        ("EW_yellow", 3.0, (), EW_INCOMING),
        ("all_red_to_NS", 2.0, (), ()),
    ]
    for name, duration, green, yellow in phase_specs:
        phase = ET.SubElement(tl_logic, "phase")
        phase.set("duration", str(duration))
        phase.set("state", _phase_state(kept, green, yellow))
        phase.set("name", name)

    tree.write(net_path, encoding="utf-8", xml_declaration=True)


def elem_is_connection(element: ET.Element) -> bool:
    return element.tag == "connection"


@dataclass(frozen=True)
class BuiltNetwork:
    net_path: Path
    nodes_path: Path
    edges_path: Path


def build_network(output_dir: Path) -> BuiltNetwork:
    """Run netconvert from the checked-in node/edge sources and patch tlLogic."""
    netconvert = find_netconvert_binary()
    if netconvert is None:
        raise RuntimeError(
            "netconvert not found; install backend[sumo] or set SUMO_HOME "
            "(see app.simulation.discovery)"
        )
    require_sumo_binary()

    output_dir.mkdir(parents=True, exist_ok=True)
    nodes_path = output_dir / "nodes.xml"
    edges_path = output_dir / "edges.xml"
    net_path = output_dir / "one_junction.net.xml"
    nodes_path.write_text(nodes_xml(), encoding="utf-8")
    edges_path.write_text(edges_xml(), encoding="utf-8")

    command = [
        str(netconvert),
        "--node-files",
        str(nodes_path),
        "--edge-files",
        str(edges_path),
        "--output-file",
        str(net_path),
        "--junctions.corner-detail",
        "2",
        "--tls.guess",
        "true",
    ]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=120)
    if completed.returncode != 0:
        raise RuntimeError(
            f"netconvert failed: {completed.stderr.strip() or completed.stdout.strip()}"
        )
    patch_signal_program(net_path)
    return BuiltNetwork(net_path=net_path, nodes_path=nodes_path, edges_path=edges_path)
