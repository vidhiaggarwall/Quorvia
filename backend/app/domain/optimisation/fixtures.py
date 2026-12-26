"""Canonical Stage A test instance: one junction, two legal phases, four plans.

These fixtures are research inputs, not results. They give tests and future
solvers a shared, documented problem whose exact optimum can be checked by
hand as well as by exhaustive enumeration.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.optimisation.exact import ExactEvaluator
from app.domain.optimisation.qubo import QuboProblem, build_one_hot_qubo
from app.domain.traffic.costs import candidate_costs_veh_s
from app.domain.traffic.feasibility import validate_plan
from app.domain.traffic.models import (
    ApproachId,
    CandidatePlan,
    PhaseDefinition,
    PhaseId,
    SignalControllerState,
    SignalNetwork,
    TrafficState,
)

NETWORK_ID = "one_junction_v1"


def one_junction_network() -> SignalNetwork:
    """Four-arm junction with NS/EW through phases and 5 s clearance."""
    return SignalNetwork(
        network_id=NETWORK_ID,
        approaches=frozenset(ApproachId),
        phases=(
            PhaseDefinition(
                phase_id=PhaseId.NS_THROUGH,
                serves=frozenset({ApproachId.N, ApproachId.S}),
                description=(
                    "North-south through traffic with parallel pedestrian crossings; "
                    "conflicts with east-west movements."
                ),
            ),
            PhaseDefinition(
                phase_id=PhaseId.EW_THROUGH,
                serves=frozenset({ApproachId.E, ApproachId.W}),
                description=(
                    "East-west through traffic with parallel pedestrian crossings; "
                    "conflicts with north-south movements."
                ),
            ),
        ),
        conflicting_approach_pairs=(
            (ApproachId.N, ApproachId.E),
            (ApproachId.N, ApproachId.W),
            (ApproachId.S, ApproachId.E),
            (ApproachId.S, ApproachId.W),
        ),
        yellow_s=3.0,
        all_red_s=2.0,
        pedestrian_clearance_s=5.0,
        min_green_s=10.0,
        max_green_s=20.0,
        green_choices_s=(10.0, 20.0),
        window_s=60.0,
    )


def sample_traffic_state() -> TrafficState:
    """Deterministic approach queues (vehicles) and saturation flows (veh/s)."""
    return TrafficState(
        queues_vehicles={
            ApproachId.N: 8.0,
            ApproachId.E: 4.0,
            ApproachId.S: 6.0,
            ApproachId.W: 3.0,
        },
        saturation_flow_veh_per_s={
            ApproachId.N: 0.5,
            ApproachId.E: 0.5,
            ApproachId.S: 0.5,
            ApproachId.W: 0.5,
        },
    )


def idle_controller_state() -> SignalControllerState:
    return SignalControllerState(previous_phase=None, clearance_completed=True, elapsed_green_s=0.0)


def stage_a_candidate_plans() -> tuple[CandidatePlan, ...]:
    """Canonical variable order: ns_10s, ns_20s, ew_10s, ew_20s."""
    return (
        CandidatePlan(plan_id="ns_10s", phase_id=PhaseId.NS_THROUGH, green_s=10.0),
        CandidatePlan(plan_id="ns_20s", phase_id=PhaseId.NS_THROUGH, green_s=20.0),
        CandidatePlan(plan_id="ew_10s", phase_id=PhaseId.EW_THROUGH, green_s=10.0),
        CandidatePlan(plan_id="ew_20s", phase_id=PhaseId.EW_THROUGH, green_s=20.0),
    )


@dataclass(frozen=True)
class StageAInstance:
    """Everything needed to evaluate and enumerate the Stage A QUBO."""

    network: SignalNetwork
    state: TrafficState
    controller_state: SignalControllerState
    plans: tuple[CandidatePlan, ...]
    problem: QuboProblem
    evaluator: ExactEvaluator


def build_stage_a_instance(
    state: TrafficState | None = None,
    plans: tuple[CandidatePlan, ...] | None = None,
    controller_state: SignalControllerState | None = None,
) -> StageAInstance:
    """Assemble and validate the canonical tiny instance."""
    network = one_junction_network()
    resolved_state = state or sample_traffic_state()
    resolved_plans = plans or stage_a_candidate_plans()
    resolved_controller_state = controller_state or idle_controller_state()

    for plan in resolved_plans:
        report = validate_plan(plan, network, resolved_controller_state)
        if not report.valid:
            details = "; ".join(violation.detail for violation in report.violations)
            raise ValueError(f"candidate plan {plan.plan_id} is infeasible: {details}")

    costs = candidate_costs_veh_s(resolved_plans, resolved_state, network)
    problem = build_one_hot_qubo(
        variable_ids=tuple(plan.plan_id for plan in resolved_plans),
        costs_veh_s=costs,
    )
    evaluator = ExactEvaluator(
        problem=problem,
        plans=resolved_plans,
        network=network,
        state=resolved_state,
        controller_state=resolved_controller_state,
    )
    return StageAInstance(
        network=network,
        state=resolved_state,
        controller_state=resolved_controller_state,
        plans=resolved_plans,
        problem=problem,
        evaluator=evaluator,
    )
