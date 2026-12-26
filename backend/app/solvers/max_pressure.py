"""Max-pressure-style baseline (single-junction approximation, labelled as such).

True max-pressure needs downstream link queues. The Stage A traffic state only
records approach queues at this junction, so downstream queues default to zero
and the score reduces to saturation-flow-weighted queue. Optional downstream
queues may be supplied in the configuration; when they are, the classic
`sum s_a (q_a - q_downstream_a)` form is used.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, field_validator

from app.domain.traffic.models import ApproachId, CandidatePlan, PhaseId
from app.solvers.base import Solver, SolverProblem, largest_green_plan


class MaxPressureConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    downstream_vehicles: dict[ApproachId, float] = {}

    @field_validator("downstream_vehicles")
    @classmethod
    def _non_negative_queues(cls, value: dict[ApproachId, float]) -> dict[ApproachId, float]:
        for approach, queue in value.items():
            if not math.isfinite(queue) or queue < 0.0:
                raise ValueError(f"downstream queue for {approach} must be finite and non-negative")
        return value


class MaxPressureStyleSolver(Solver):
    """Chooses the phase with the highest flow-weighted pressure.

    Pressure of a phase is

        P(k) = sum_{a in serves(k)} s_a * (q_a - q_down_a)

    with `q_down_a = 0` when no downstream observation is configured. Ties go
    to the larger raw served queue, then to network phase order (NS before EW
    on the Stage A fixture). The chosen phase receives its largest feasible
    green. This is a queue-priority approximation, not full network
    max-pressure; the metadata says so explicitly.
    """

    solver_id = "max_pressure_style"

    def __init__(self, config: MaxPressureConfig | None = None) -> None:
        self.config = config or MaxPressureConfig()

    def config_dict(self) -> dict[str, object]:
        return {
            "downstream_vehicles": {
                approach.value: queue for approach, queue in self.config.downstream_vehicles.items()
            },
            "downstream_source": (
                "configured"
                if self.config.downstream_vehicles
                else "assumed_zero_stage_a_has_no_downstream_links"
            ),
        }

    def _decide(
        self,
        problem: SolverProblem,
        feasible: Sequence[CandidatePlan],
    ) -> tuple[CandidatePlan | None, dict[str, object]]:
        if not feasible:
            return None, {"reason": "no_feasible_plan"}

        available_phases = {plan.phase_id for plan in feasible}
        scored: list[tuple[PhaseId, float, float]] = []

        for phase in problem.network.phases:
            if phase.phase_id not in available_phases:
                continue
            pressure = 0.0
            served_queue = 0.0
            for approach in phase.serves:
                queue = problem.traffic_state.queues_vehicles[approach]
                flow = problem.traffic_state.saturation_flow_veh_per_s[approach]
                downstream = self.config.downstream_vehicles.get(approach, 0.0)
                pressure += flow * (queue - downstream)
                served_queue += queue
            scored.append((phase.phase_id, pressure, served_queue))

        if not scored:
            return None, {"reason": "no_feasible_phase"}

        # `max` keeps the first maximal element, so network phase order is
        # the final deterministic tie-break.
        chosen_phase, chosen_pressure, chosen_queue = max(
            scored, key=lambda item: (item[1], item[2])
        )
        selected = largest_green_plan(feasible, chosen_phase)
        if selected is None:
            return None, {"reason": "chosen_phase_infeasible"}

        return selected, {
            "reason": "highest_pressure",
            "pressure_by_phase": {phase_id.value: pressure for phase_id, pressure, _ in scored},
            "served_queue_by_phase": {phase_id.value: queue for phase_id, _, queue in scored},
            "chosen_phase": chosen_phase.value,
            "chosen_pressure": chosen_pressure,
            "chosen_served_queue": chosen_queue,
            "downstream_assumption": (
                "configured_downstream_queues"
                if self.config.downstream_vehicles
                else "downstream_zero_single_junction_approximation"
            ),
        }
