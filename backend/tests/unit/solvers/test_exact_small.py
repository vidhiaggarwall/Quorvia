"""Exact tiny-instance solver behaviour tests."""

from __future__ import annotations

import pytest
from tests.unit.solvers.scenarios import canonical_problem

from app.domain.traffic.models import ApproachId, PhaseId, SignalControllerState, TrafficState
from app.solvers.exact_small import ExactSmallConfig, ExactSmallSolver


def test_exact_small_returns_canonical_optimum() -> None:
    result = ExactSmallSolver().solve(canonical_problem())

    assert result.selected_plan is not None
    assert result.selected_plan.plan_id == "ns_20s"
    assert result.bitstring == "0100"
    assert result.total_cost_veh_s == pytest.approx(520.0)
    assert result.metadata["evaluations"] == 16
    assert result.metadata["feasible_count"] == 4
    assert result.metadata["optimum_bitstrings"] == ["0100"]
    assert result.metadata["optimality_gap_percent"] == 0.0


def test_exact_small_respects_continuous_green_cap() -> None:
    problem = canonical_problem(
        controller_state=SignalControllerState(
            previous_phase=PhaseId.NS_THROUGH,
            clearance_completed=True,
            elapsed_green_s=15.0,
        )
    )
    result = ExactSmallSolver().solve(problem)

    # Both NS plans would exceed the 20 s continuous cap now, so the optimum
    # among the feasible EW plans is ew_10s/ew_20s tied at 865 veh*s; the
    # exhaustive solver reports the first lexicographically.
    assert result.feasible is True
    assert result.selected_plan is not None
    assert result.selected_plan.phase_id == PhaseId.EW_THROUGH
    assert result.total_cost_veh_s == pytest.approx(865.0)


def test_exact_small_matches_greedy_choice_on_east_heavy_state() -> None:
    east_heavy = TrafficState(
        queues_vehicles={
            ApproachId.N: 1.0,
            ApproachId.E: 12.0,
            ApproachId.S: 1.0,
            ApproachId.W: 6.0,
        },
        saturation_flow_veh_per_s=dict.fromkeys(ApproachId, 0.5),
    )
    result = ExactSmallSolver().solve(canonical_problem(traffic_state=east_heavy))

    assert result.selected_plan is not None
    assert result.selected_plan.phase_id == PhaseId.EW_THROUGH
    assert result.metadata["optimality_gap_percent"] == 0.0


def test_exact_small_rejects_oversized_problems() -> None:
    with pytest.raises(ValueError, match="at most"):
        ExactSmallSolver(ExactSmallConfig(max_variables=2)).solve(canonical_problem())
