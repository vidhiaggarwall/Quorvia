"""Actuated baseline behaviour tests."""

from __future__ import annotations

import pytest
from tests.unit.solvers.scenarios import canonical_problem

from app.domain.traffic.models import ApproachId, PhaseId, SignalControllerState, TrafficState
from app.solvers.actuated import ActuatedConfig, ActuatedSolver


def _state(queues: dict[ApproachId, float]) -> TrafficState:
    return TrafficState(
        queues_vehicles=queues,
        saturation_flow_veh_per_s=dict.fromkeys(ApproachId, 0.5),
    )


def test_actuated_from_idle_serves_busiest_phase_with_extension() -> None:
    result = ActuatedSolver().solve(canonical_problem())

    assert result.selected_plan is not None
    assert result.selected_plan.plan_id == "ns_20s"
    assert result.total_cost_veh_s == pytest.approx(520.0)
    assert result.metadata["reason"] == "busiest_phase"
    assert result.metadata["phase_queues_vehicles"] == {
        "ns_through": 14.0,
        "ew_through": 7.0,
    }


def test_actuated_holds_current_phase_within_hysteresis_margin() -> None:
    problem = canonical_problem(
        controller_state=SignalControllerState(
            previous_phase=PhaseId.NS_THROUGH,
            clearance_completed=True,
            elapsed_green_s=10.0,
        )
    )
    result = ActuatedSolver().solve(problem)

    # Only 10 s more of NS green is legal, and EW (7 veh) does not beat NS
    # (14 veh) by the hysteresis margin, so the controller holds.
    assert result.selected_plan is not None
    assert result.selected_plan.plan_id == "ns_10s"
    assert result.total_cost_veh_s == pytest.approx(710.0)
    assert result.metadata["reason"] == "hold_within_hysteresis"
    assert result.feasible is True


def test_actuated_switches_when_rival_queue_clears_threshold_and_hysteresis() -> None:
    east_heavy = _state(
        {ApproachId.N: 2.0, ApproachId.E: 20.0, ApproachId.S: 1.0, ApproachId.W: 15.0}
    )
    problem = canonical_problem(
        controller_state=SignalControllerState(
            previous_phase=PhaseId.NS_THROUGH,
            clearance_completed=True,
            elapsed_green_s=10.0,
        ),
        traffic_state=east_heavy,
    )
    result = ActuatedSolver().solve(problem)

    assert result.selected_plan is not None
    assert result.selected_plan.plan_id == "ew_20s"
    assert result.metadata["reason"] == "switch_after_hysteresis"


def test_actuated_uses_short_green_when_queues_clear_quickly() -> None:
    light = _state({ApproachId.N: 1.0, ApproachId.E: 0.0, ApproachId.S: 1.0, ApproachId.W: 0.0})
    result = ActuatedSolver().solve(canonical_problem(traffic_state=light))

    assert result.selected_plan is not None
    assert result.selected_plan.plan_id == "ns_10s"


def test_actuated_threshold_can_force_a_hold_despite_busier_rival() -> None:
    solver = ActuatedSolver(ActuatedConfig(queue_threshold_vehicles=100.0))
    problem = canonical_problem(
        controller_state=SignalControllerState(
            previous_phase=PhaseId.EW_THROUGH,
            clearance_completed=True,
            elapsed_green_s=10.0,
        )
    )
    result = solver.solve(problem)

    assert result.selected_plan is not None
    assert result.selected_plan.phase_id == PhaseId.EW_THROUGH
    assert result.metadata["reason"] == "hold_within_hysteresis"


def test_actuated_config_rejects_negative_thresholds() -> None:
    with pytest.raises(ValueError):
        ActuatedConfig(queue_threshold_vehicles=-1.0)
    with pytest.raises(ValueError):
        ActuatedConfig(hysteresis_vehicles=-0.5)
