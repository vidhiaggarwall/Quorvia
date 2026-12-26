"""Tests for the deterministic queueing cost proxy."""

from __future__ import annotations

import pytest

from app.domain.optimisation.fixtures import (
    build_stage_a_instance,
    one_junction_network,
    sample_traffic_state,
    stage_a_candidate_plans,
)
from app.domain.traffic.costs import (
    approach_queue_vehicle_seconds,
    candidate_costs_veh_s,
    plan_cost_veh_s,
)
from app.domain.traffic.models import (
    ApproachId,
    CandidatePlan,
    PhaseDefinition,
    PhaseId,
    SignalNetwork,
    TrafficState,
)


@pytest.mark.parametrize(
    ("queue", "green", "expected_delay", "expected_residual"),
    [
        (8.0, 10.0, 205.0, 3.0),
        (6.0, 20.0, 36.0, 0.0),
        (4.0, 10.0, 16.0, 0.0),
        (0.0, 20.0, 0.0, 0.0),
    ],
)
def test_approach_queue_integral_matches_hand_values(
    queue: float,
    green: float,
    expected_delay: float,
    expected_residual: float,
) -> None:
    delay, residual = approach_queue_vehicle_seconds(
        queue_vehicles=queue,
        green_s=green,
        saturation_flow_veh_per_s=0.5,
        window_s=60.0,
    )

    assert delay == pytest.approx(expected_delay)
    assert residual == pytest.approx(expected_residual)


def test_stage_a_cost_vector_matches_hand_calculation() -> None:
    network = one_junction_network()
    state = sample_traffic_state()
    plans = stage_a_candidate_plans()

    costs = candidate_costs_veh_s(plans, state, network)

    assert costs == pytest.approx((710.0, 520.0, 865.0, 865.0))
    assert plan_cost_veh_s(plans[1], state, network) == pytest.approx(520.0)


def test_zero_queues_produce_zero_cost_for_every_plan() -> None:
    state = TrafficState(
        queues_vehicles=dict.fromkeys(ApproachId, 0.0),
        saturation_flow_veh_per_s=dict.fromkeys(ApproachId, 0.5),
    )

    instance = build_stage_a_instance(state=state)

    assert instance.problem.costs_veh_s == (0.0, 0.0, 0.0, 0.0)
    assert instance.problem.penalty_veh_s == 1.0


def test_cost_evaluator_rejects_state_and_plan_mismatches() -> None:
    network = one_junction_network()
    wrong_state = TrafficState(
        queues_vehicles={ApproachId.N: 8.0, ApproachId.E: 4.0},
        saturation_flow_veh_per_s={ApproachId.N: 0.5, ApproachId.E: 0.5},
    )
    ew_plan = CandidatePlan(plan_id="ew_10s", phase_id=PhaseId.EW_THROUGH, green_s=10.0)
    ns_only_network = SignalNetwork(
        network_id="ns-only",
        approaches=frozenset({ApproachId.N, ApproachId.S}),
        phases=(
            PhaseDefinition(
                phase_id=PhaseId.NS_THROUGH,
                serves=frozenset({ApproachId.N, ApproachId.S}),
            ),
        ),
        conflicting_approach_pairs=(),
    )

    ns_only_state = TrafficState(
        queues_vehicles={ApproachId.N: 8.0, ApproachId.S: 6.0},
        saturation_flow_veh_per_s={ApproachId.N: 0.5, ApproachId.S: 0.5},
    )

    with pytest.raises(ValueError, match="do not match network"):
        plan_cost_veh_s(stage_a_candidate_plans()[0], wrong_state, network)
    with pytest.raises(ValueError, match="not defined"):
        plan_cost_veh_s(ew_plan, ns_only_state, ns_only_network)

    bad_plan = CandidatePlan(plan_id="ns_15s", phase_id=PhaseId.NS_THROUGH, green_s=15.0)
    with pytest.raises(ValueError, match="infeasible"):
        build_stage_a_instance(plans=(bad_plan,))
