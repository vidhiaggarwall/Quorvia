"""Deterministic micro-model and rolling-horizon tests."""

from __future__ import annotations

import pytest

from app.domain.optimisation.fixtures import one_junction_network, stage_a_candidate_plans
from app.domain.traffic.models import ApproachId, PhaseId
from app.simulation.assets import DemandScenario, get_scenario
from app.simulation.micro import MicroAdapter, MicroConfig
from app.simulation.runner import RollingHorizonResult, run_rolling_horizon
from app.solvers import build_default_solvers


def _zero_scenario() -> DemandScenario:
    return DemandScenario(
        "zero-v1",
        300,
        {"N": 0.0, "E": 0.0, "S": 0.0, "W": 0.0},
        "No arrivals; used to isolate discharge/clearance behaviour.",
    )


def test_micro_enforces_clearance_and_stops_discharge() -> None:
    adapter = MicroAdapter(
        MicroConfig(
            scenario=_zero_scenario(),
            seed=1,
            initial_queues_vehicles={ApproachId.N: 4.0, ApproachId.S: 4.0, ApproachId.E: 2.0},
        )
    )
    adapter.start()

    first = adapter.step(PhaseId.NS_THROUGH)
    assert first.current_phase == PhaseId.NS_THROUGH
    assert first.traffic_state.queues_vehicles[ApproachId.N] == pytest.approx(3.5)

    switching = adapter.step(PhaseId.EW_THROUGH)
    assert switching.clearance_active is True
    assert switching.current_phase is None
    ns_queue_during_clearance = switching.traffic_state.queues_vehicles[ApproachId.N]

    for _ in range(4):
        observation = adapter.step(PhaseId.EW_THROUGH)
        assert observation.traffic_state.queues_vehicles[ApproachId.N] == pytest.approx(
            ns_queue_during_clearance
        )

    after = adapter.step(PhaseId.EW_THROUGH)
    # Clearance (5 s) has completed into EW green by now.
    assert after.current_phase == PhaseId.EW_THROUGH
    assert after.metrics.phase_switches >= 1
    assert after.metrics.safety_violations == 0
    adapter.close()


def test_micro_rolling_horizon_is_deterministic() -> None:
    def run_once() -> RollingHorizonResult:
        adapter = MicroAdapter(MicroConfig(scenario=get_scenario("medium-v1"), seed=42))
        return run_rolling_horizon(
            adapter,
            build_default_solvers()["fixed_time"],
            one_junction_network(),
            stage_a_candidate_plans(),
            seed=42,
            duration_s=120.0,
        )

    first = run_once()
    second = run_once()

    assert first.metrics.arrived_vehicles > 0
    assert first.metrics.safety_violations == 0
    assert first.metrics == second.metrics
    assert len(first.epochs) >= 3
    assert all(epoch.feasible for epoch in first.epochs)


def test_micro_rolling_horizon_with_exact_solver() -> None:
    adapter = MicroAdapter(MicroConfig(scenario=get_scenario("low-v1"), seed=7))
    result = run_rolling_horizon(
        adapter,
        build_default_solvers()["exact_small"],
        one_junction_network(),
        stage_a_candidate_plans(),
        seed=7,
        duration_s=90.0,
    )

    assert result.solver_id == "exact_small"
    assert result.metrics.safety_violations == 0
    assert result.metrics.departed_vehicles >= 0
    assert all(epoch.selected_plan_id is not None for epoch in result.epochs)
