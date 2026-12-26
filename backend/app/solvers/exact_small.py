"""Exact tiny-instance solver: Phase 2 exhaustive evaluator behind the contract."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, field_validator

from app.domain.optimisation.exact import DEFAULT_MAX_ENUMERATION_VARIABLES, ExactEvaluator
from app.domain.optimisation.qubo import build_one_hot_qubo
from app.domain.traffic.costs import candidate_costs_veh_s
from app.domain.traffic.models import CandidatePlan
from app.solvers.base import Solver, SolverProblem


class ExactSmallConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    max_variables: int = DEFAULT_MAX_ENUMERATION_VARIABLES

    @field_validator("max_variables")
    @classmethod
    def _positive_limit(cls, value: int) -> int:
        if value < 1:
            raise ValueError("max_variables must be positive")
        return value


class ExactSmallSolver(Solver):
    """Enumerates every bitstring and returns the true feasible optimum.

    The QUBO is rebuilt from the same `SolverProblem` inputs the other solvers
    receive, so comparisons stay on identical scenarios. The returned
    optimality gap is 0 by construction; other solvers are measured against
    this reference in later phases.
    """

    solver_id = "exact_small"

    def __init__(self, config: ExactSmallConfig | None = None) -> None:
        self.config = config or ExactSmallConfig()

    def config_dict(self) -> dict[str, object]:
        return {"max_variables": self.config.max_variables}

    def _decide(
        self,
        problem: SolverProblem,
        feasible: Sequence[CandidatePlan],
    ) -> tuple[CandidatePlan | None, dict[str, object]]:
        if len(problem.plans) > self.config.max_variables:
            raise ValueError(
                f"exact_small supports at most {self.config.max_variables} variables; "
                f"got {len(problem.plans)}"
            )
        if not feasible:
            return None, {"reason": "no_feasible_plan"}

        costs = candidate_costs_veh_s(problem.plans, problem.traffic_state, problem.network)
        qubo = build_one_hot_qubo(
            variable_ids=tuple(plan.plan_id for plan in problem.plans),
            costs_veh_s=costs,
        )
        evaluator = ExactEvaluator(
            problem=qubo,
            plans=problem.plans,
            network=problem.network,
            state=problem.traffic_state,
            controller_state=problem.controller_state,
        )
        result = evaluator.solve(max_variables=self.config.max_variables)

        if result.best_bitstring is None:
            return None, {
                "reason": "no_feasible_optimum",
                "evaluations": result.evaluations,
                "feasible_count": result.feasible_count,
            }

        selected_index = result.best_bitstring.index("1")
        selected = problem.plans[selected_index]
        if selected not in feasible:
            return None, {
                "reason": "optimum_not_in_feasible_set",
                "evaluations": result.evaluations,
                "feasible_count": result.feasible_count,
            }

        return selected, {
            "reason": "exact_enumeration_optimum",
            "formulation_id": result.formulation_id,
            "evaluations": result.evaluations,
            "feasible_count": result.feasible_count,
            "num_variables": result.num_variables,
            "penalty_veh_s": qubo.penalty_veh_s,
            "optimum_bitstrings": list(result.optimum_bitstrings),
            "min_qubo_energy_veh_s": result.min_qubo_energy_veh_s,
            "min_ising_energy_veh_s": result.min_ising_energy_veh_s,
            "optimality_gap_percent": 0.0,
        }
