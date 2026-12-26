"""Network/demand asset generation tests."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from app.simulation.assets import (
    SCENARIOS,
    DemandScenario,
    build_network,
    generate_routes,
    get_scenario,
)
from app.simulation.discovery import find_netconvert_binary


def test_scenario_registry_covers_required_profiles() -> None:
    assert {"low-v1", "medium-v1", "peak-v1", "unbalanced-v1"}.issubset(SCENARIOS)
    for scenario in SCENARIOS.values():
        scenario.validate()
        assert set(scenario.hourly_rate_by_approach) == {"N", "E", "S", "W"}


def test_unknown_scenario_lists_available_options() -> None:
    with pytest.raises(ValueError, match="unknown scenario"):
        get_scenario("rush-hour")


def test_route_generation_is_deterministic_for_a_seed(tmp_path: Path) -> None:
    scenario = get_scenario("medium-v1")
    first = generate_routes(scenario, 42, tmp_path / "a.rou.xml")
    second = generate_routes(scenario, 42, tmp_path / "b.rou.xml")
    other_seed = generate_routes(scenario, 43, tmp_path / "c.rou.xml")

    assert first.read_bytes() == second.read_bytes()
    assert first.read_bytes() != other_seed.read_bytes()

    root = ET.parse(first).getroot()
    vehicles = root.findall("vehicle")
    assert len(vehicles) > 100
    assert {vehicle.get("route") for vehicle in vehicles} == {"r_N", "r_E", "r_S", "r_W"}


def test_route_generation_rejects_invalid_scenario(tmp_path: Path) -> None:
    bad = DemandScenario("bad", 60, {"N": 100.0})
    with pytest.raises(ValueError, match="N, E, S, W"):
        generate_routes(bad, 1, tmp_path / "bad.rou.xml")


@pytest.mark.skipif(
    find_netconvert_binary() is None, reason="netconvert unavailable (install backend[sumo])"
)
def test_build_network_patches_explicit_signal_program(tmp_path: Path) -> None:
    built = build_network(tmp_path / "net")
    root = ET.parse(built.net_path).getroot()

    tl_logic = root.find("./tlLogic[@id='J']")
    assert tl_logic is not None
    phases = list(tl_logic.findall("phase"))
    assert [phase.get("name") for phase in phases] == [
        "NS",
        "NS_yellow",
        "all_red_to_EW",
        "EW",
        "EW_yellow",
        "all_red_to_NS",
    ]
    assert [phase.get("duration") for phase in phases] == [
        "20.0",
        "3.0",
        "2.0",
        "20.0",
        "3.0",
        "2.0",
    ]

    connections = [c for c in root.iter("connection") if c.get("tl") == "J"]
    assert len(connections) > 4  # netconvert keeps turning links; they stay red
    for phase in phases:
        assert len(phase.get("state") or "") == len(connections)

    straight = {
        int(index_str): c
        for c in connections
        if c.get("dir") == "s"
        for index_str in [c.get("linkIndex")]
        if index_str is not None
    }
    ns_state = phases[0].get("state") or ""
    ew_state = phases[3].get("state") or ""
    for index, connection in straight.items():
        incoming = connection.get("from")
        expected_ns = "G" if incoming in {"fromN", "fromS"} else "r"
        expected_ew = "G" if incoming in {"fromE", "fromW"} else "r"
        assert ns_state[index] == expected_ns
        assert ew_state[index] == expected_ew
