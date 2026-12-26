"""Real SUMO integration test (skipped with a reason when SUMO is absent)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from app.domain.optimisation.fixtures import one_junction_network, stage_a_candidate_plans
from app.simulation.assets import DemandScenario, build_network, generate_routes
from app.simulation.discovery import find_netconvert_binary, find_sumo_binary
from app.simulation.runner import RollingHorizonResult, run_rolling_horizon
from app.simulation.sumo_adapter import SumoAdapter, SumoConfig
from app.solvers import build_default_solvers

SUMO_AVAILABLE = (
    find_sumo_binary() is not None
    and find_netconvert_binary() is not None
    and importlib.util.find_spec("traci") is not None
)

pytestmark = pytest.mark.skipif(
    not SUMO_AVAILABLE,
    reason="SUMO/traci unavailable; install backend[sumo] to run the real simulation test",
)


def _short_scenario() -> DemandScenario:
    return DemandScenario(
        "medium-short",
        180,
        {"N": 400.0, "E": 400.0, "S": 400.0, "W": 400.0},
        "180 s slice of medium demand for integration tests.",
    )


def _run_once(base_dir: Path, seed: int = 42) -> RollingHorizonResult:
    built = build_network(base_dir / "net")
    routes = generate_routes(_short_scenario(), seed, base_dir / "routes.rou.xml")
    adapter = SumoAdapter(
        SumoConfig(net_path=built.net_path, route_path=routes, seed=seed, duration_s=300)
    )
    return run_rolling_horizon(
        adapter,
        build_default_solvers()["fixed_time"],
        one_junction_network(),
        stage_a_candidate_plans(),
        seed=seed,
        duration_s=120.0,
    )


def test_real_sumo_rolling_horizon_is_safe_and_reproducible(tmp_path: Path) -> None:
    first = _run_once(tmp_path / "run1")
    second = _run_once(tmp_path / "run2")

    assert first.metrics.arrived_vehicles > 0
    assert first.metrics.departed_vehicles > 0
    assert first.metrics.safety_violations == 0
    assert first.metrics.phase_switches >= 2
    assert len(first.epochs) >= 3
    assert all(epoch.feasible for epoch in first.epochs)

    # Same seed + assets must reproduce the simulator metrics exactly.
    assert first.metrics.arrived_vehicles == second.metrics.arrived_vehicles
    assert first.metrics.queue_vehicle_seconds == pytest.approx(
        second.metrics.queue_vehicle_seconds
    )
    assert first.metrics == second.metrics
