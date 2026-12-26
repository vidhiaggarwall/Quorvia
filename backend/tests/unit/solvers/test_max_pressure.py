"""Max-pressure-style baseline behaviour tests."""

from __future__ import annotations

import pytest
from tests.unit.solvers.scenarios import canonical_problem

from app.domain.traffic.models import ApproachId, TrafficState
from app.solvers.max_pressure import MaxPressureConfig, MaxPressureStyleSolver


def _state(queues: dict[ApproachId, float]) -> TrafficState:
    return TrafficState(
        queues_vehicles=queues,
        saturation_flow_veh_per_s=dict.fromkeys(ApproachId, 0.5),
    )


def test_max_pressure_style_picks_highest_flow_weighted_queue() -> None:
    result = MaxPressureStyleSolver().solve(canonical_problem())

    assert result.selected_plan is not None
    assert result.selected_plan.plan_id == "ns_20s"
    assert result.total_cost_veh_s == pytest.approx(520.0)
    assert result.metadata["pressure_by_phase"] == {
        "ns_through": 7.0,
        "ew_through": 3.5,
    }
    assert (
        result.metadata["downstream_assumption"] == "downstream_zero_single_junction_approximation"
    )


def test_max_pressure_style_switches_to_east_west_when_east_is_busier() -> None:
    east_heavy = _state(
        {ApproachId.N: 1.0, ApproachId.E: 12.0, ApproachId.S: 1.0, ApproachId.W: 6.0}
    )
    result = MaxPressureStyleSolver().solve(canonical_problem(traffic_state=east_heavy))

    assert result.selected_plan is not None
    assert result.selected_plan.plan_id == "ew_20s"
    assert result.metadata["chosen_phase"] == "ew_through"


def test_configured_downstream_queues_reduce_pressure() -> None:
    solver = MaxPressureStyleSolver(
        MaxPressureConfig(downstream_vehicles={ApproachId.N: 10.0, ApproachId.S: 10.0})
    )
    result = solver.solve(canonical_problem())

    # NS pressure becomes 0.5*(8-10) + 0.5*(6-10) = -3, so EW wins at 3.5.
    assert result.selected_plan is not None
    assert result.selected_plan.plan_id == "ew_20s"
    pressures = result.metadata["pressure_by_phase"]
    assert isinstance(pressures, dict)
    assert pressures["ns_through"] == pytest.approx(-3.0)
    assert result.metadata["downstream_assumption"] == "configured_downstream_queues"


def test_max_pressure_style_tie_breaks_to_network_phase_order() -> None:
    zero = _state(dict.fromkeys(ApproachId, 0.0))
    result = MaxPressureStyleSolver().solve(canonical_problem(traffic_state=zero))

    assert result.selected_plan is not None
    assert result.selected_plan.plan_id == "ns_20s"
    assert result.metadata["chosen_pressure"] == 0.0
