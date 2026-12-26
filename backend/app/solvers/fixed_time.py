"""Fixed-time baseline: a predetermined legal phase cycle, queues ignored."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Self

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from app.domain.traffic.models import CandidatePlan, PhaseId
from app.solvers.base import Solver, SolverProblem, plan_for_phase_green


class FixedTimeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    cycle_phases: tuple[PhaseId, ...] = (PhaseId.NS_THROUGH, PhaseId.EW_THROUGH)
    # Fixed-time plans normally spend the full programmed green each phase.
    green_s_by_phase: dict[PhaseId, float] = {
        PhaseId.NS_THROUGH: 20.0,
        PhaseId.EW_THROUGH: 20.0,
    }

    @field_validator("cycle_phases")
    @classmethod
    def _cycle_is_nonempty_and_unique(cls, value: tuple[PhaseId, ...]) -> tuple[PhaseId, ...]:
        if not value:
            raise ValueError("cycle_phases must not be empty")
        if len(set(value)) != len(value):
            raise ValueError("cycle_phases must be unique")
        return value

    @field_validator("green_s_by_phase")
    @classmethod
    def _positive_greens(cls, value: dict[PhaseId, float]) -> dict[PhaseId, float]:
        for phase_id, green in value.items():
            if not math.isfinite(green) or green <= 0.0:
                raise ValueError(f"green for {phase_id} must be finite and positive")
        return value

    @model_validator(mode="after")
    def _greens_cover_cycle(self) -> Self:
        unknown = set(self.green_s_by_phase) - set(self.cycle_phases)
        if unknown:
            raise ValueError(f"green configuration for phases outside the cycle: {sorted(unknown)}")
        return self


class FixedTimeSolver(Solver):
    """Advances a fixed cycle and never looks at queues.

    The desired phase is the cycle entry after `previous_phase` (the first
    entry when there is no previous phase). If that phase has no feasible
    plan, later cycle entries are tried in order. Green is the configured
    duration for the phase when available, otherwise the first feasible
    duration in canonical plan order.
    """

    solver_id = "fixed_time"

    def __init__(self, config: FixedTimeConfig | None = None) -> None:
        self.config = config or FixedTimeConfig()

    def config_dict(self) -> dict[str, object]:
        return {
            "cycle_phases": [phase.value for phase in self.config.cycle_phases],
            "green_s_by_phase": {
                phase.value: green for phase, green in self.config.green_s_by_phase.items()
            },
        }

    def _decide(
        self,
        problem: SolverProblem,
        feasible: Sequence[CandidatePlan],
    ) -> tuple[CandidatePlan | None, dict[str, object]]:
        if not feasible:
            return None, {"reason": "no_feasible_plan"}

        cycle = list(self.config.cycle_phases)
        previous = problem.controller_state.previous_phase
        if previous in cycle:
            start = (cycle.index(previous) + 1) % len(cycle)
            ordered = cycle[start:] + cycle[:start]
        else:
            ordered = cycle

        for phase_id in ordered:
            selected = plan_for_phase_green(
                feasible, phase_id, self.config.green_s_by_phase.get(phase_id)
            )
            if selected is not None:
                return selected, {
                    "reason": "fixed_cycle",
                    "cycle_position_phase": phase_id.value,
                    "previous_phase": previous.value if previous is not None else None,
                }
        return None, {"reason": "no_cycle_phase_feasible"}
