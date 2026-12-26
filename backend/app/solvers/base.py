"""Shared solver contract for every controller that may propose a signal plan.

All solvers, classical now and QAOA later, make decisions through this layer:
they receive one immutable `SolverProblem`, may only return plans from that
problem's candidate list, and every returned plan is re-checked with the same
independent validator used by the exact evaluator. If no candidate is legal
(for example while clearance is still running) the solver reports no selection
instead of emitting an illegal green plan.
"""

from __future__ import annotations

import math
import time
from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import Self

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from app.domain.optimisation.bit_order import canonical_bitstring_from_indices
from app.domain.traffic.costs import approach_queue_vehicle_seconds
from app.domain.traffic.feasibility import FeasibilityReport, validate_plan
from app.domain.traffic.models import (
    ApproachId,
    CandidatePlan,
    SignalControllerState,
    SignalNetwork,
    TrafficState,
)


class SolverProblem(BaseModel):
    """One decision epoch: network, candidate actions, observations and seed."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    network: SignalNetwork
    plans: tuple[CandidatePlan, ...]
    traffic_state: TrafficState
    controller_state: SignalControllerState
    seed: int = 42

    @field_validator("seed")
    @classmethod
    def _non_negative_seed(cls, value: int) -> int:
        if value < 0:
            raise ValueError("seed must be non-negative")
        return value

    @model_validator(mode="after")
    def _consistent_inputs(self) -> Self:
        if not self.plans:
            raise ValueError("a solver problem needs at least one candidate plan")
        plan_ids = [plan.plan_id for plan in self.plans]
        if len(set(plan_ids)) != len(plan_ids):
            raise ValueError("candidate plan identifiers must be unique")
        if set(self.traffic_state.queues_vehicles) != set(self.network.approaches):
            raise ValueError("traffic state approaches must match the network approaches")
        return self


class ObjectiveBreakdown(BaseModel):
    """Unit-labelled cost terms for a selected plan (planning proxy, veh*s)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    total_veh_s: float
    served_veh_s: float
    unserved_veh_s: float
    per_approach_veh_s: dict[ApproachId, float]
    residual_vehicles: dict[ApproachId, float]

    @field_validator("total_veh_s", "served_veh_s", "unserved_veh_s")
    @classmethod
    def _non_negative_terms(cls, value: float) -> float:
        if not math.isfinite(value) or value < 0.0:
            raise ValueError("objective terms must be finite and non-negative")
        return value

    @model_validator(mode="after")
    def _parts_sum_to_total(self) -> Self:
        approach_total = sum(self.per_approach_veh_s.values())
        if not math.isclose(approach_total, self.total_veh_s, abs_tol=1e-9):
            raise ValueError("per_approach_veh_s must sum to total_veh_s")
        if not math.isclose(
            self.served_veh_s + self.unserved_veh_s, self.total_veh_s, abs_tol=1e-9
        ):
            raise ValueError("served + unserved vehicle-seconds must equal total_veh_s")
        return self


class SolverResult(BaseModel):
    """Uniform result returned by every solver.

    `selected_plan` is None when no candidate was legal or no feasible optimum
    existed. In that case `feasible` is False, `feasibility` explains why, and
    `objective`/`bitstring` are None rather than fabricated values.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    solver_id: str
    solver_config: dict[str, object]
    seed: int
    selected_plan: CandidatePlan | None
    bitstring: str | None
    objective: ObjectiveBreakdown | None
    feasibility: FeasibilityReport
    runtime_seconds: float
    metadata: dict[str, object]

    @field_validator("solver_id")
    @classmethod
    def _non_empty_solver_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("solver_id must not be empty")
        return value

    @field_validator("runtime_seconds")
    @classmethod
    def _valid_runtime(cls, value: float) -> float:
        if not math.isfinite(value) or value < 0.0:
            raise ValueError("runtime_seconds must be finite and non-negative")
        return value

    @field_validator("seed")
    @classmethod
    def _non_negative_seed(cls, value: int) -> int:
        if value < 0:
            raise ValueError("seed must be non-negative")
        return value

    @model_validator(mode="after")
    def _selection_consistency(self) -> Self:
        if self.selected_plan is None:
            if self.bitstring is not None or self.objective is not None:
                raise ValueError("an unselected result must have no bitstring or objective")
            if self.feasibility.valid:
                raise ValueError("an unselected result cannot report a valid feasibility report")
        else:
            if self.bitstring is None or self.objective is None:
                raise ValueError("a selected result must include bitstring and objective")
            if self.feasibility.plan_id != self.selected_plan.plan_id:
                raise ValueError("feasibility report must describe the selected plan")
        return self

    @property
    def feasible(self) -> bool:
        return self.selected_plan is not None and self.feasibility.valid

    @property
    def total_cost_veh_s(self) -> float | None:
        return self.objective.total_veh_s if self.objective is not None else None


def feasible_plans(problem: SolverProblem) -> tuple[CandidatePlan, ...]:
    """Candidate plans passing the common validator, in canonical order."""
    feasible: list[CandidatePlan] = []
    for plan in problem.plans:
        report = validate_plan(plan, problem.network, problem.controller_state)
        if report.valid:
            feasible.append(plan)
    return tuple(feasible)


def objective_breakdown(
    plan: CandidatePlan,
    problem: SolverProblem,
) -> ObjectiveBreakdown:
    """Per-approach planning-proxy terms for `plan` under `problem`."""
    phase_definition = next(
        (phase for phase in problem.network.phases if phase.phase_id == plan.phase_id),
        None,
    )
    if phase_definition is None:
        raise ValueError(
            f"phase {plan.phase_id.value} is not defined in {problem.network.network_id}"
        )

    per_approach: dict[ApproachId, float] = {}
    residuals: dict[ApproachId, float] = {}
    served_total = 0.0
    unserved_total = 0.0

    for approach in sorted(problem.network.approaches, key=lambda item: item.value):
        queue = problem.traffic_state.queues_vehicles[approach]
        flow = problem.traffic_state.saturation_flow_veh_per_s[approach]
        if approach in phase_definition.serves:
            cost, residual = approach_queue_vehicle_seconds(
                queue_vehicles=queue,
                green_s=plan.green_s,
                saturation_flow_veh_per_s=flow,
                window_s=problem.network.window_s,
            )
            served_total += cost
        else:
            cost = queue * problem.network.window_s
            residual = queue
            unserved_total += cost
        per_approach[approach] = cost
        residuals[approach] = residual

    return ObjectiveBreakdown(
        total_veh_s=served_total + unserved_total,
        served_veh_s=served_total,
        unserved_veh_s=unserved_total,
        per_approach_veh_s=per_approach,
        residual_vehicles=residuals,
    )


class Solver(ABC):
    """Template solver: subclasses decide among feasible plans only."""

    solver_id: str

    @abstractmethod
    def _decide(
        self,
        problem: SolverProblem,
        feasible: Sequence[CandidatePlan],
    ) -> tuple[CandidatePlan | None, dict[str, object]]:
        """Pick at most one feasible plan and return human-readable details."""

    @abstractmethod
    def config_dict(self) -> dict[str, object]:
        """JSON-like configuration that makes this run reproducible."""

    def solve(self, problem: SolverProblem) -> SolverResult:
        started_at = time.perf_counter()
        feasible = feasible_plans(problem)
        selected, details = self._decide(problem, feasible)
        runtime_seconds = time.perf_counter() - started_at

        if selected is None:
            # Re-use the first candidate's violations as the explanation. The
            # report keeps plan_id=None because no plan was selected.
            representative = validate_plan(
                problem.plans[0], problem.network, problem.controller_state
            )
            report = FeasibilityReport(
                plan_id=None,
                valid=False,
                violations=representative.violations,
            )
            return SolverResult(
                solver_id=self.solver_id,
                solver_config=self.config_dict(),
                seed=problem.seed,
                selected_plan=None,
                bitstring=None,
                objective=None,
                feasibility=report,
                runtime_seconds=runtime_seconds,
                metadata={"feasible_candidate_count": len(feasible), **details},
            )

        if selected not in feasible:
            raise AssertionError(
                f"{self.solver_id} returned {selected.plan_id}, which is not feasible"
            )

        selected_index = problem.plans.index(selected)
        report = validate_plan(selected, problem.network, problem.controller_state)
        return SolverResult(
            solver_id=self.solver_id,
            solver_config=self.config_dict(),
            seed=problem.seed,
            selected_plan=selected,
            bitstring=canonical_bitstring_from_indices([selected_index], len(problem.plans)),
            objective=objective_breakdown(selected, problem),
            feasibility=report,
            runtime_seconds=runtime_seconds,
            metadata={"feasible_candidate_count": len(feasible), **details},
        )


def plan_for_phase_green(
    feasible: Sequence[CandidatePlan],
    phase_id: object,
    green_s: float | None = None,
) -> CandidatePlan | None:
    """Smallest/largest helper: exact green when given, else first feasible."""
    matching = [plan for plan in feasible if plan.phase_id == phase_id]
    if not matching:
        return None
    if green_s is not None:
        for plan in matching:
            if math.isclose(plan.green_s, green_s, abs_tol=1e-9):
                return plan
    return matching[0]


def largest_green_plan(
    feasible: Sequence[CandidatePlan],
    phase_id: object,
) -> CandidatePlan | None:
    matching = [plan for plan in feasible if plan.phase_id == phase_id]
    if not matching:
        return None
    return max(matching, key=lambda plan: plan.green_s)
