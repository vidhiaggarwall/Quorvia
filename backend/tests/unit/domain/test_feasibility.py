"""Tests for the independent signal-plan feasibility validator."""

from __future__ import annotations

from app.domain.optimisation.fixtures import (
    idle_controller_state,
    one_junction_network,
    stage_a_candidate_plans,
)
from app.domain.traffic.feasibility import ViolationCode, validate_plan
from app.domain.traffic.models import (
    ApproachId,
    CandidatePlan,
    PhaseDefinition,
    PhaseId,
    SignalControllerState,
    SignalNetwork,
)


def test_all_stage_a_plans_are_feasible_from_idle() -> None:
    network = one_junction_network()
    state = idle_controller_state()

    for plan in stage_a_candidate_plans():
        report = validate_plan(plan, network, state)
        assert report.valid
        assert report.plan_id == plan.plan_id
        assert report.violations == ()


def test_green_below_minimum_and_not_in_choices_is_rejected() -> None:
    network = one_junction_network()
    plan = CandidatePlan(plan_id="ns_05s", phase_id=PhaseId.NS_THROUGH, green_s=5.0)

    report = validate_plan(plan, network, idle_controller_state())

    assert not report.valid
    codes = {violation.code for violation in report.violations}
    assert ViolationCode.GREEN_BELOW_MINIMUM in codes
    assert ViolationCode.GREEN_NOT_IN_CHOICES in codes


def test_green_above_maximum_is_rejected() -> None:
    network = one_junction_network()
    plan = CandidatePlan(plan_id="ns_25s", phase_id=PhaseId.NS_THROUGH, green_s=25.0)

    report = validate_plan(plan, network, idle_controller_state())

    assert not report.valid
    codes = {violation.code for violation in report.violations}
    assert ViolationCode.GREEN_ABOVE_MAXIMUM in codes
    assert ViolationCode.GREEN_NOT_IN_CHOICES in codes


def test_midpoint_green_is_rejected_when_not_in_discrete_choices() -> None:
    network = one_junction_network()
    plan = CandidatePlan(plan_id="ns_15s", phase_id=PhaseId.NS_THROUGH, green_s=15.0)

    report = validate_plan(plan, network, idle_controller_state())

    assert not report.valid
    assert [violation.code for violation in report.violations] == [
        ViolationCode.GREEN_NOT_IN_CHOICES
    ]


def test_green_plus_clearance_must_fit_the_window() -> None:
    network = SignalNetwork(
        network_id="tight-window",
        approaches=frozenset({ApproachId.N, ApproachId.S}),
        phases=(
            PhaseDefinition(
                phase_id=PhaseId.NS_THROUGH,
                serves=frozenset({ApproachId.N, ApproachId.S}),
            ),
        ),
        conflicting_approach_pairs=(),
        min_green_s=10.0,
        max_green_s=20.0,
        green_choices_s=(10.0, 20.0),
        window_s=25.0,
    )
    plan = CandidatePlan(plan_id="ns_21s", phase_id=PhaseId.NS_THROUGH, green_s=21.0)

    report = validate_plan(plan, network, idle_controller_state())

    assert not report.valid
    assert ViolationCode.WINDOW_TOO_SHORT_FOR_CLEARANCE in {
        violation.code for violation in report.violations
    }


def test_no_green_is_allowed_while_clearance_is_active() -> None:
    network = one_junction_network()
    state = SignalControllerState(
        previous_phase=PhaseId.NS_THROUGH,
        clearance_completed=False,
        elapsed_green_s=10.0,
    )
    plan = CandidatePlan(plan_id="ew_10s", phase_id=PhaseId.EW_THROUGH, green_s=10.0)

    report = validate_plan(plan, network, state)

    assert not report.valid
    assert [violation.code for violation in report.violations] == [
        ViolationCode.CLEARANCE_IN_PROGRESS
    ]


def test_phase_switch_is_legal_after_clearance_completes() -> None:
    network = one_junction_network()
    state = SignalControllerState(
        previous_phase=PhaseId.NS_THROUGH,
        clearance_completed=True,
        elapsed_green_s=10.0,
    )
    plan = CandidatePlan(plan_id="ew_20s", phase_id=PhaseId.EW_THROUGH, green_s=20.0)

    report = validate_plan(plan, network, state)

    assert report.valid


def test_continuing_same_phase_cannot_exceed_maximum_green() -> None:
    network = one_junction_network()
    state = SignalControllerState(
        previous_phase=PhaseId.NS_THROUGH,
        clearance_completed=True,
        elapsed_green_s=15.0,
    )
    plan = CandidatePlan(plan_id="ns_10s", phase_id=PhaseId.NS_THROUGH, green_s=10.0)

    report = validate_plan(plan, network, state)

    assert not report.valid
    assert [violation.code for violation in report.violations] == [
        ViolationCode.CONTINUOUS_GREEN_EXCEEDS_MAXIMUM
    ]


def test_unknown_phase_and_unknown_previous_phase_are_rejected() -> None:
    network = SignalNetwork(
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
    ew_plan = CandidatePlan(plan_id="ew_10s", phase_id=PhaseId.EW_THROUGH, green_s=10.0)
    ns_plan = CandidatePlan(plan_id="ns_10s", phase_id=PhaseId.NS_THROUGH, green_s=10.0)
    bad_previous = SignalControllerState(previous_phase=PhaseId.EW_THROUGH)

    assert not validate_plan(ew_plan, network, idle_controller_state()).valid
    assert ViolationCode.UNKNOWN_PHASE in {
        v.code for v in validate_plan(ew_plan, network, idle_controller_state()).violations
    }

    report = validate_plan(ns_plan, network, bad_previous)
    assert not report.valid
    assert ViolationCode.UNKNOWN_PREVIOUS_PHASE in {v.code for v in report.violations}
