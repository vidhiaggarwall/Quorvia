"""Exhaustive evaluation and exact optimum for tiny one-hot instances.

Exhaustive enumeration is the reference truth for Phase 2 and Phase 5: if a
QUBO energy or a QAOA sample decoder disagrees with this evaluator on any
bitstring, the formulation or the decoder is wrong.
"""

from __future__ import annotations

import math

from pydantic import BaseModel, ConfigDict

from app.domain.optimisation.bit_order import decode_canonical_bitstring
from app.domain.optimisation.qubo import (
    IsingModel,
    QuboProblem,
    ising_energy,
    ising_from_qubo,
    qubo_energy,
)
from app.domain.traffic.feasibility import (
    FeasibilityReport,
    Violation,
    ViolationCode,
    validate_plan,
)
from app.domain.traffic.models import (
    CandidatePlan,
    SignalControllerState,
    SignalNetwork,
    TrafficState,
)

_ENERGY_TOLERANCE = 1e-9
DEFAULT_MAX_ENUMERATION_VARIABLES = 16


class EnergyEvaluation(BaseModel):
    """One bitstring's objective, energies and independent feasibility status."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    bitstring: str
    selected_indices: tuple[int, ...]
    qubo_energy_veh_s: float
    ising_energy_veh_s: float
    direct_objective_veh_s: float | None
    feasibility: FeasibilityReport


class ExactResult(BaseModel):
    """Reference optimum and enumeration summary for a tiny instance."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    formulation_id: str
    num_variables: int
    evaluations: int
    feasible_count: int
    best_bitstring: str | None
    best_feasible_cost_veh_s: float | None
    optimum_bitstrings: tuple[str, ...]
    min_qubo_energy_veh_s: float
    min_ising_energy_veh_s: float
    min_qubo_energy_feasible_veh_s: float | None


class ExactEvaluator:
    """Bind a QUBO to its candidate plans, traffic state and safety validator."""

    def __init__(
        self,
        problem: QuboProblem,
        plans: tuple[CandidatePlan, ...],
        network: SignalNetwork,
        state: TrafficState,
        controller_state: SignalControllerState | None = None,
    ) -> None:
        if len(problem.variable_ids) != len(plans):
            raise ValueError("problem and candidate plans must have the same number of variables")
        if tuple(plan.plan_id for plan in plans) != problem.variable_ids:
            raise ValueError("problem.variable_ids must match candidate plan identifiers in order")

        self.problem = problem
        self.plans = plans
        self.network = network
        self.state = state
        self.controller_state = controller_state or SignalControllerState()
        self.ising_model: IsingModel = ising_from_qubo(problem)

    @property
    def num_variables(self) -> int:
        return self.problem.num_variables

    def evaluate_bitstring(self, bitstring: str) -> EnergyEvaluation:
        indices = decode_canonical_bitstring(bitstring, self.num_variables)
        energy_qubo = qubo_energy(bitstring, self.problem)
        energy_ising = ising_energy(bitstring, self.ising_model)

        issues: list[Violation] = []
        if len(indices) == 0:
            issues.append(
                Violation(
                    code=ViolationCode.NO_PLAN_SELECTED,
                    detail="exactly one candidate plan must be selected",
                )
            )
            report = FeasibilityReport(plan_id=None, valid=False, violations=tuple(issues))
            direct_objective: float | None = None
        elif len(indices) > 1:
            issues.append(
                Violation(
                    code=ViolationCode.MULTIPLE_PLANS_SELECTED,
                    detail=f"{len(indices)} candidate plans selected: {indices}",
                )
            )
            for index in indices:
                plan_report = validate_plan(self.plans[index], self.network, self.controller_state)
                for violation in plan_report.violations:
                    issues.append(
                        Violation(
                            code=violation.code,
                            detail=(
                                f"variable {index} ({self.plans[index].plan_id}): "
                                f"{violation.detail}"
                            ),
                        )
                    )
            report = FeasibilityReport(plan_id=None, valid=False, violations=tuple(issues))
            direct_objective = None
        else:
            selected_index = indices[0]
            plan_report = validate_plan(
                self.plans[selected_index], self.network, self.controller_state
            )
            report = FeasibilityReport(
                plan_id=plan_report.plan_id,
                valid=plan_report.valid,
                violations=plan_report.violations,
            )
            direct_objective = (
                self.problem.costs_veh_s[selected_index] if plan_report.valid else None
            )

        return EnergyEvaluation(
            bitstring=bitstring,
            selected_indices=indices,
            qubo_energy_veh_s=energy_qubo,
            ising_energy_veh_s=energy_ising,
            direct_objective_veh_s=direct_objective,
            feasibility=report,
        )

    def solve(self, max_variables: int = DEFAULT_MAX_ENUMERATION_VARIABLES) -> ExactResult:
        """Enumerate all ``2^n`` canonical bitstrings in lexicographic order.

        Ties at the optimum are recorded in order; the first is returned as
        ``best_bitstring`` so downstream reporting is deterministic.
        """
        n = self.num_variables
        if max_variables < 1:
            raise ValueError("max_variables must be positive")
        if n > max_variables:
            raise ValueError(
                f"exhaustive enumeration is limited to {max_variables} variables; got {n}"
            )

        total = 1 << n
        feasible_count = 0
        best_cost: float | None = None
        optimum_bitstrings: list[str] = []
        min_qubo_all = math.inf
        min_ising_all = math.inf
        min_qubo_feasible = math.inf

        for value in range(total):
            bitstring = format(value, f"0{n}b")
            evaluation = self.evaluate_bitstring(bitstring)

            min_qubo_all = min(min_qubo_all, evaluation.qubo_energy_veh_s)
            min_ising_all = min(min_ising_all, evaluation.ising_energy_veh_s)

            if evaluation.feasibility.valid and evaluation.direct_objective_veh_s is not None:
                feasible_count += 1
                cost = evaluation.direct_objective_veh_s
                min_qubo_feasible = min(min_qubo_feasible, evaluation.qubo_energy_veh_s)
                if best_cost is None or cost < best_cost - _ENERGY_TOLERANCE:
                    best_cost = cost
                    optimum_bitstrings = [bitstring]
                elif math.isclose(cost, best_cost, abs_tol=_ENERGY_TOLERANCE):
                    optimum_bitstrings.append(bitstring)

        return ExactResult(
            formulation_id=self.problem.formulation_id,
            num_variables=n,
            evaluations=total,
            feasible_count=feasible_count,
            best_bitstring=optimum_bitstrings[0] if optimum_bitstrings else None,
            best_feasible_cost_veh_s=best_cost,
            optimum_bitstrings=tuple(optimum_bitstrings),
            min_qubo_energy_veh_s=min_qubo_all,
            min_ising_energy_veh_s=min_ising_all,
            min_qubo_energy_feasible_veh_s=(min_qubo_feasible if feasible_count > 0 else None),
        )


def relative_gap_percent(
    candidate_cost_veh_s: float,
    optimum_cost_veh_s: float,
    abs_tol: float = _ENERGY_TOLERANCE,
) -> float | None:
    """Relative optimality gap for minimisation, in percent.

    Returns ``None`` when the true optimum is zero and the candidate is
    positive, because the relative gap is undefined there. A zero candidate at
    a zero optimum has gap ``0.0``.
    """
    if not math.isfinite(candidate_cost_veh_s) or not math.isfinite(optimum_cost_veh_s):
        raise ValueError("costs must be finite")
    if candidate_cost_veh_s < 0.0 or optimum_cost_veh_s < 0.0:
        raise ValueError("traffic planning costs must be non-negative")

    if math.isclose(optimum_cost_veh_s, 0.0, abs_tol=abs_tol):
        return 0.0 if math.isclose(candidate_cost_veh_s, 0.0, abs_tol=abs_tol) else None
    return 100.0 * (candidate_cost_veh_s - optimum_cost_veh_s) / optimum_cost_veh_s
