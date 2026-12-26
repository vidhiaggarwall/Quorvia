"""Tests for Stage A domain models and their validation boundaries."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.domain.optimisation.fixtures import (
    idle_controller_state,
    one_junction_network,
    sample_traffic_state,
    stage_a_candidate_plans,
)
from app.domain.traffic.models import (
    ApproachId,
    CandidatePlan,
    PhaseDefinition,
    PhaseId,
    SignalControllerState,
    SignalNetwork,
    TrafficState,
)


def test_one_junction_network_has_documented_timing() -> None:
    network = one_junction_network()

    assert network.network_id == "one_junction_v1"
    assert network.approaches == frozenset(ApproachId)
    assert len(network.phases) == 2
    assert network.yellow_s + network.all_red_s == 5.0
    assert network.clearance_s == 5.0
    assert network.green_choices_s == (10.0, 20.0)
    assert network.window_s == 60.0


def test_network_rejects_a_phase_with_conflicting_movements() -> None:
    data = one_junction_network().model_dump()
    data["phases"] = (
        PhaseDefinition(
            phase_id=PhaseId.NS_THROUGH,
            serves=frozenset({ApproachId.N, ApproachId.E}),
        ).model_dump(),
        PhaseDefinition(
            phase_id=PhaseId.EW_THROUGH,
            serves=frozenset({ApproachId.S, ApproachId.W}),
        ).model_dump(),
    )

    with pytest.raises(ValidationError, match="conflicting"):
        SignalNetwork.model_validate(data)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("green_choices_s", (10.0, 25.0)),
        ("green_choices_s", ()),
        ("min_green_s", 25.0),
        ("window_s", 24.0),
        ("yellow_s", 0.0),
        ("all_red_s", -1.0),
    ],
)
def test_network_rejects_invalid_timing_values(field: str, value: object) -> None:
    data = one_junction_network().model_dump()
    data[field] = value

    with pytest.raises(ValidationError):
        SignalNetwork.model_validate(data)


def test_network_requires_every_approach_to_be_covered() -> None:
    data = one_junction_network().model_dump()
    data["phases"] = (
        PhaseDefinition(
            phase_id=PhaseId.NS_THROUGH,
            serves=frozenset({ApproachId.N, ApproachId.S}),
        ).model_dump(),
    )

    with pytest.raises(ValidationError, match="every approach"):
        SignalNetwork.model_validate(data)


def test_traffic_state_defaults_are_valid() -> None:
    state = sample_traffic_state()

    assert state.queues_vehicles[ApproachId.N] == 8.0
    assert state.saturation_flow_veh_per_s[ApproachId.E] == 0.5


@pytest.mark.parametrize(
    ("queues", "flows"),
    [
        ({ApproachId.N: -1.0}, {ApproachId.N: 0.5}),
        ({ApproachId.N: float("nan")}, {ApproachId.N: 0.5}),
        ({ApproachId.N: 5.0}, {ApproachId.N: 0.0}),
        ({ApproachId.N: 5.0}, {ApproachId.E: 0.5}),
    ],
)
def test_traffic_state_rejects_bad_inputs(
    queues: dict[ApproachId, float],
    flows: dict[ApproachId, float],
) -> None:
    with pytest.raises(ValidationError):
        TrafficState(queues_vehicles=queues, saturation_flow_veh_per_s=flows)


def test_candidate_plan_and_controller_state_validation() -> None:
    assert len(stage_a_candidate_plans()) == 4
    assert idle_controller_state().clearance_completed is True

    with pytest.raises(ValidationError):
        CandidatePlan(plan_id="bad", phase_id=PhaseId.NS_THROUGH, green_s=0.0)
    with pytest.raises(ValidationError):
        SignalControllerState(elapsed_green_s=-2.0)
