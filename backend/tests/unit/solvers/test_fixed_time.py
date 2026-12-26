"""Fixed-time baseline behaviour tests."""

from __future__ import annotations

import pytest
from tests.unit.solvers.scenarios import canonical_problem

from app.domain.traffic.models import PhaseId, SignalControllerState
from app.solvers.fixed_time import FixedTimeConfig, FixedTimeSolver


def test_fixed_time_starts_with_first_cycle_phase_at_programmed_green() -> None:
    result = FixedTimeSolver().solve(canonical_problem())

    assert result.selected_plan is not None
    assert result.selected_plan.plan_id == "ns_20s"
    assert result.total_cost_veh_s == pytest.approx(520.0)
    assert result.metadata["reason"] == "fixed_cycle"


def test_fixed_time_advances_to_next_cycle_phase_after_previous_green() -> None:
    problem = canonical_problem(
        controller_state=SignalControllerState(
            previous_phase=PhaseId.NS_THROUGH,
            clearance_completed=True,
            elapsed_green_s=20.0,
        )
    )
    result = FixedTimeSolver().solve(problem)

    assert result.selected_plan is not None
    assert result.selected_plan.plan_id == "ew_20s"
    assert result.feasible is True


def test_fixed_time_wraps_around_the_cycle() -> None:
    problem = canonical_problem(
        controller_state=SignalControllerState(
            previous_phase=PhaseId.EW_THROUGH,
            clearance_completed=True,
            elapsed_green_s=20.0,
        )
    )
    result = FixedTimeSolver().solve(problem)

    assert result.selected_plan is not None
    assert result.selected_plan.phase_id == PhaseId.NS_THROUGH


def test_fixed_time_ignores_queues() -> None:
    from app.domain.traffic.models import ApproachId, TrafficState

    east_heavy = TrafficState(
        queues_vehicles={
            ApproachId.N: 0.0,
            ApproachId.E: 30.0,
            ApproachId.S: 0.0,
            ApproachId.W: 25.0,
        },
        saturation_flow_veh_per_s=dict.fromkeys(ApproachId, 0.5),
    )
    problem = canonical_problem(
        controller_state=SignalControllerState(previous_phase=PhaseId.EW_THROUGH),
        traffic_state=east_heavy,
    )
    result = FixedTimeSolver().solve(problem)

    # EW was previous, so the cycle advances to NS even though EW is busier.
    assert result.selected_plan is not None
    assert result.selected_plan.phase_id == PhaseId.NS_THROUGH


def test_fixed_time_respects_configured_green_durations() -> None:
    solver = FixedTimeSolver(
        FixedTimeConfig(green_s_by_phase={PhaseId.NS_THROUGH: 10.0, PhaseId.EW_THROUGH: 10.0})
    )
    result = solver.solve(canonical_problem())

    assert result.selected_plan is not None
    assert result.selected_plan.plan_id == "ns_10s"
    assert result.total_cost_veh_s == pytest.approx(710.0)


def test_fixed_time_from_idle_ignores_elapsed_green() -> None:
    problem = canonical_problem(
        controller_state=SignalControllerState(
            previous_phase=None,
            clearance_completed=True,
            elapsed_green_s=0.0,
        )
    )
    assert FixedTimeSolver().solve(problem).selected_plan is not None
