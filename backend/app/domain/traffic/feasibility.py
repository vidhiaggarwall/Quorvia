"""Independent safety and feasibility checks for signal plans.

This module is deliberately separate from the objective and from QUBO penalty
terms. A QUBO penalty can discourage invalid bitstrings, but only this
validator decides whether a plan may be handed to a simulator or controller.
"""

from __future__ import annotations

import math
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, model_validator

from app.domain.traffic.models import (
    ApproachId,
    CandidatePlan,
    SignalControllerState,
    SignalNetwork,
)

_TOLERANCE_S = 1e-9


class ViolationCode(StrEnum):
    UNKNOWN_PHASE = "unknown_phase"
    UNKNOWN_PREVIOUS_PHASE = "unknown_previous_phase"
    CONFLICTING_MOVEMENTS = "conflicting_movements"
    GREEN_BELOW_MINIMUM = "green_below_minimum"
    GREEN_ABOVE_MAXIMUM = "green_above_maximum"
    GREEN_NOT_IN_CHOICES = "green_not_in_choices"
    WINDOW_TOO_SHORT_FOR_CLEARANCE = "window_too_short_for_clearance"
    CLEARANCE_IN_PROGRESS = "clearance_in_progress"
    CONTINUOUS_GREEN_EXCEEDS_MAXIMUM = "continuous_green_exceeds_maximum"
    NO_PLAN_SELECTED = "no_plan_selected"
    MULTIPLE_PLANS_SELECTED = "multiple_plans_selected"


class Violation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: ViolationCode
    detail: str


class FeasibilityReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    plan_id: str | None
    valid: bool
    violations: tuple[Violation, ...] = ()

    @model_validator(mode="after")
    def _consistent_valid_flag(self) -> FeasibilityReport:
        expected = len(self.violations) == 0
        if self.valid != expected:
            raise ValueError("valid must be true exactly when there are no violations")
        return self


def validate_plan(
    plan: CandidatePlan,
    network: SignalNetwork,
    state: SignalControllerState,
) -> FeasibilityReport:
    """Check hard operational rules for one candidate plan.

    A phase switch is legal only once the state reports that yellow, all-red and
    pedestrian clearance have completed. The simulator adapter is responsible
    for making that true before it calls a controller with such a state.
    """
    issues: list[Violation] = []
    legal_phases = {phase.phase_id: phase for phase in network.phases}

    phase_definition = legal_phases.get(plan.phase_id)
    if phase_definition is None:
        issues.append(
            Violation(
                code=ViolationCode.UNKNOWN_PHASE,
                detail=f"phase {plan.phase_id.value} is not permitted in {network.network_id}",
            )
        )
    else:
        for first, second in network.conflicting_approach_pairs:
            if {first, second}.issubset(phase_definition.serves):
                issues.append(
                    Violation(
                        code=ViolationCode.CONFLICTING_MOVEMENTS,
                        detail=(
                            f"phase {plan.phase_id.value} serves conflicting "
                            f"approaches {first}/{second}"
                        ),
                    )
                )

    if plan.green_s < network.min_green_s - _TOLERANCE_S:
        issues.append(
            Violation(
                code=ViolationCode.GREEN_BELOW_MINIMUM,
                detail=f"green {plan.green_s:g}s is below minimum {network.min_green_s:g}s",
            )
        )
    if plan.green_s > network.max_green_s + _TOLERANCE_S:
        issues.append(
            Violation(
                code=ViolationCode.GREEN_ABOVE_MAXIMUM,
                detail=f"green {plan.green_s:g}s exceeds maximum {network.max_green_s:g}s",
            )
        )
    if not any(
        math.isclose(plan.green_s, choice, abs_tol=_TOLERANCE_S)
        for choice in network.green_choices_s
    ):
        issues.append(
            Violation(
                code=ViolationCode.GREEN_NOT_IN_CHOICES,
                detail=f"green {plan.green_s:g}s is not an allowed discrete choice",
            )
        )
    if plan.green_s + network.clearance_s > network.window_s + _TOLERANCE_S:
        issues.append(
            Violation(
                code=ViolationCode.WINDOW_TOO_SHORT_FOR_CLEARANCE,
                detail=(
                    f"green {plan.green_s:g}s plus clearance {network.clearance_s:g}s "
                    f"does not fit in the {network.window_s:g}s window"
                ),
            )
        )

    if state.previous_phase is not None and state.previous_phase not in legal_phases:
        issues.append(
            Violation(
                code=ViolationCode.UNKNOWN_PREVIOUS_PHASE,
                detail=(
                    f"previous phase {state.previous_phase.value} is not "
                    f"permitted in {network.network_id}"
                ),
            )
        )

    if not state.clearance_completed:
        issues.append(
            Violation(
                code=ViolationCode.CLEARANCE_IN_PROGRESS,
                detail="yellow/all-red/pedestrian clearance is still active",
            )
        )
    elif state.previous_phase == plan.phase_id:
        cumulative_green = state.elapsed_green_s + plan.green_s
        if cumulative_green > network.max_green_s + _TOLERANCE_S:
            issues.append(
                Violation(
                    code=ViolationCode.CONTINUOUS_GREEN_EXCEEDS_MAXIMUM,
                    detail=(
                        f"continuing {plan.phase_id.value} would reach {cumulative_green:g}s "
                        f"of green, above maximum {network.max_green_s:g}s"
                    ),
                )
            )

    return FeasibilityReport(plan_id=plan.plan_id, valid=not issues, violations=tuple(issues))


def conflicting_served_approaches(
    network: SignalNetwork,
    serves: frozenset[ApproachId],
) -> tuple[tuple[ApproachId, ApproachId], ...]:
    """Return conflict pairs that would be violated by serving ``serves`` together."""
    violations: list[tuple[ApproachId, ApproachId]] = []
    for first, second in network.conflicting_approach_pairs:
        if {first, second}.issubset(serves):
            violations.append((first, second))
    return tuple(violations)
