"""Queue-aware actuated baseline with threshold and switching hysteresis."""

from __future__ import annotations

import math
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, field_validator

from app.domain.traffic.models import CandidatePlan, PhaseId
from app.solvers.base import Solver, SolverProblem


class ActuatedConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    queue_threshold_vehicles: float = 4.0
    hysteresis_vehicles: float = 2.0

    @field_validator("queue_threshold_vehicles", "hysteresis_vehicles")
    @classmethod
    def _non_negative_finite(cls, value: float) -> float:
        if not math.isfinite(value) or value < 0.0:
            raise ValueError("thresholds must be finite and non-negative")
        return value


class ActuatedSolver(Solver):
    """Serves the busier phase, but only switches on a clear queue advantage.

    Phase queue is the sum of approach queues served by that phase. Staying in
    the previous phase wins unless a rival phase has at least
    `queue_threshold_vehicles` queued vehicles and beats the current phase by
    more than `hysteresis_vehicles`. Green extends to the largest feasible
    duration when any served approach would still leave a residual queue after
    the shortest feasible green; otherwise the shortest feasible green is used.
    """

    solver_id = "actuated"

    def __init__(self, config: ActuatedConfig | None = None) -> None:
        self.config = config or ActuatedConfig()

    def config_dict(self) -> dict[str, object]:
        return {
            "queue_threshold_vehicles": self.config.queue_threshold_vehicles,
            "hysteresis_vehicles": self.config.hysteresis_vehicles,
        }

    def _phase_queues(self, problem: SolverProblem) -> dict[PhaseId, float]:
        queues: dict[PhaseId, float] = {}
        for phase in problem.network.phases:
            queues[phase.phase_id] = sum(
                problem.traffic_state.queues_vehicles[approach] for approach in phase.serves
            )
        return queues

    def _choose_green(
        self,
        problem: SolverProblem,
        phase_id: PhaseId,
        feasible: Sequence[CandidatePlan],
    ) -> CandidatePlan | None:
        matching = sorted(
            (plan for plan in feasible if plan.phase_id == phase_id),
            key=lambda plan: plan.green_s,
        )
        if not matching:
            return None

        phase_definition = next(
            phase for phase in problem.network.phases if phase.phase_id == phase_id
        )
        shortest = matching[0]
        needs_extension = any(
            problem.traffic_state.queues_vehicles[approach]
            > problem.traffic_state.saturation_flow_veh_per_s[approach] * shortest.green_s
            for approach in phase_definition.serves
        )
        return matching[-1] if needs_extension else shortest

    def _decide(
        self,
        problem: SolverProblem,
        feasible: Sequence[CandidatePlan],
    ) -> tuple[CandidatePlan | None, dict[str, object]]:
        if not feasible:
            return None, {"reason": "no_feasible_plan"}

        phase_queues = self._phase_queues(problem)
        available_phases = {plan.phase_id for plan in feasible}
        previous = problem.controller_state.previous_phase

        # Deterministic ordering: network phase order, which is NS then EW in
        # the Stage A fixture. Sorting only breaks ties, never reorders queues.
        ordered_phases = [
            phase.phase_id for phase in problem.network.phases if phase.phase_id in available_phases
        ]
        busiest = max(ordered_phases, key=lambda phase_id: phase_queues[phase_id])

        chosen_phase: PhaseId
        reason: str
        if previous is not None and previous in available_phases:
            current_queue = phase_queues[previous]
            rival_queue = phase_queues[busiest]
            should_switch = (
                busiest != previous
                and rival_queue >= self.config.queue_threshold_vehicles
                and rival_queue >= current_queue + self.config.hysteresis_vehicles
            )
            chosen_phase = busiest if should_switch else previous
            reason = "switch_after_hysteresis" if should_switch else "hold_within_hysteresis"
        else:
            chosen_phase = busiest
            reason = "busiest_phase"

        selected = self._choose_green(problem, chosen_phase, feasible)
        if selected is None:
            return None, {"reason": "chosen_phase_infeasible"}

        return selected, {
            "reason": reason,
            "phase_queues_vehicles": {
                phase_id.value: queue for phase_id, queue in phase_queues.items()
            },
            "chosen_phase": chosen_phase.value,
            "previous_phase": previous.value if previous is not None else None,
        }
