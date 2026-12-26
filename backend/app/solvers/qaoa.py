"""QAOA solver: hybrid quantum-classical search over one-hot signal plans.

The quantum circuit proposes bitstring samples; feasibility is decided by the
common validator, never by the QUBO penalty alone. Every run records the full
§6.7 metadata set from the blueprint. The standard X-mixer does not preserve
the one-hot constraint, so infeasible samples are expected, counted and
filtered — feasibility rate is reported, not hidden.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Sequence
from importlib import metadata
from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator

from app.domain.optimisation.qubo import build_one_hot_qubo, ising_from_qubo
from app.domain.traffic.costs import candidate_costs_veh_s
from app.domain.traffic.models import CandidatePlan
from app.solvers.base import Solver, SolverProblem
from app.solvers.quantum_adapter import (
    build_ansatz,
    decode_counts,
    parameter_assignment,
    score_counts,
)

OptimizerName = Literal["COBYLA", "SPSA"]


class QaoaConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reps: int = 1
    shots: int = 1024
    optimizer: OptimizerName = "COBYLA"
    max_evaluations: int = 80
    max_qubits: int = 16
    rhobeg: float = 0.5

    @field_validator("reps")
    @classmethod
    def _reps_in_range(cls, value: int) -> int:
        if not 1 <= value <= 5:
            raise ValueError("reps must be between 1 and 5")
        return value

    @field_validator("shots")
    @classmethod
    def _shots_in_range(cls, value: int) -> int:
        if not 1 <= value <= 100_000:
            raise ValueError("shots must be between 1 and 100000")
        return value

    @field_validator("max_evaluations", "max_qubits")
    @classmethod
    def _positive_budgets(cls, value: int) -> int:
        if value < 2:
            raise ValueError("budgets must be at least 2")
        return value

    @field_validator("rhobeg")
    @classmethod
    def _positive_rhobeg(cls, value: float) -> float:
        if not math.isfinite(value) or value <= 0.0:
            raise ValueError("rhobeg must be finite and positive")
        return value


def _package_version(name: str) -> str:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return "unavailable"


class QaoaSolver(Solver):
    solver_id = "qaoa"

    def __init__(self, config: QaoaConfig | None = None) -> None:
        self.config = config or QaoaConfig()

    def config_dict(self) -> dict[str, object]:
        return self.config.model_dump(mode="json")

    def _decide(
        self,
        problem: SolverProblem,
        feasible: Sequence[CandidatePlan],
    ) -> tuple[CandidatePlan | None, dict[str, object]]:
        if not feasible:
            return None, {"reason": "no_feasible_plan"}

        n = len(problem.plans)
        if n > self.config.max_qubits:
            raise ValueError(
                f"QAOA problem has {n} variables, above the configured "
                f"max_qubits={self.config.max_qubits}; refusing to truncate silently"
            )

        try:
            from qiskit import transpile
            from qiskit_aer import AerSimulator
        except ImportError as error:
            raise RuntimeError(
                'Qiskit/Aer not installed; run `pip install -e ".[quantum]"` in backend/.'
            ) from error

        costs = candidate_costs_veh_s(problem.plans, problem.traffic_state, problem.network)
        qubo = build_one_hot_qubo(
            variable_ids=tuple(plan.plan_id for plan in problem.plans),
            costs_veh_s=costs,
        )
        ising = ising_from_qubo(qubo)
        ansatz = build_ansatz(ising, self.config.reps)
        simulator = AerSimulator()

        feasible_indices = frozenset(problem.plans.index(plan) for plan in feasible)
        rng_seed = problem.seed
        import numpy as np

        rng = np.random.default_rng(rng_seed)
        num_params = 2 * self.config.reps
        initial_params = rng.uniform(0.0, 2.0 * math.pi, size=num_params)

        evaluations = 0
        total_samples = 0
        feasible_samples = 0
        best_feasible: tuple[str, int, float] | None = None
        last_expected: float | None = None
        last_feasibility_rate: float | None = None
        circuit_depth: int | None = None
        gate_counts: dict[str, int] | None = None

        def objective(vector: Sequence[float]) -> float:
            nonlocal evaluations, total_samples, feasible_samples
            nonlocal best_feasible, last_expected, last_feasibility_rate
            nonlocal circuit_depth, gate_counts

            values = [float(v) % (2.0 * math.pi) for v in vector]
            circuit = ansatz.assign_parameters(parameter_assignment(ansatz, values))
            circuit.measure_all()
            transpiled = transpile(circuit, simulator)
            circuit_depth = transpiled.depth()
            gate_counts = {k: int(v) for k, v in transpiled.count_ops().items()}

            evaluations += 1
            sim_seed = (rng_seed * 1_000_003 + evaluations) % (2**31)
            result = simulator.run(
                transpiled, shots=self.config.shots, seed_simulator=sim_seed
            ).result()
            canonical_counts = decode_counts(result.get_counts(), n)
            expected, feasible_count, total, best = score_counts(
                canonical_counts, qubo, costs, feasible_indices
            )
            total_samples += total
            feasible_samples += feasible_count
            last_expected = expected
            last_feasibility_rate = feasible_count / total if total else 0.0
            if best is not None and (best_feasible is None or best[2] < best_feasible[2] - 1e-9):
                best_feasible = best
            return expected

        started_at = time.perf_counter()
        final_params = self._optimise(objective, [float(v) for v in initial_params])
        # One final, fully-recorded evaluation at the chosen parameters.
        if evaluations < self.config.max_evaluations:
            objective(final_params)
        optimiser_seconds = time.perf_counter() - started_at
        best = best_feasible

        metadata_dict: dict[str, object] = {
            "reason": "qaoa_best_feasible_sample"
            if best is not None
            else "qaoa_no_feasible_sample",
            "formulation_id": qubo.formulation_id,
            "num_variables": n,
            "num_qubits": n,
            "reps": self.config.reps,
            "shots": self.config.shots,
            "optimizer": self.config.optimizer,
            "max_evaluations": self.config.max_evaluations,
            "seed": rng_seed,
            "initial_params": [float(v) for v in initial_params],
            "final_params": [float(v) % (2.0 * math.pi) for v in final_params],
            "objective_evaluations": evaluations,
            "expected_sampled_objective_final": last_expected,
            "feasibility_rate_final": last_feasibility_rate,
            "feasibility_rate_overall": (
                feasible_samples / total_samples if total_samples else 0.0
            ),
            "total_samples": total_samples,
            "feasible_samples": feasible_samples,
            "best_feasible_bitstring": best[0] if best else None,
            "best_feasible_objective_veh_s": best[2] if best else None,
            "penalty_veh_s": qubo.penalty_veh_s,
            "circuit_depth_transpiled": circuit_depth,
            "gate_counts_transpiled": gate_counts,
            "mixer": "standard_X_constraint_non_preserving",
            "bit_order": "canonical_index_0_left_qiskit_counts_reversed",
            "backend": "qiskit_aer.AerSimulator",
            "optimiser_seconds": optimiser_seconds,
            "package_versions": {
                "qiskit": _package_version("qiskit"),
                "qiskit-aer": _package_version("qiskit-aer"),
                "qiskit-algorithms": _package_version("qiskit-algorithms"),
                "scipy": _package_version("scipy"),
                "numpy": _package_version("numpy"),
            },
        }

        if best is None:
            return None, metadata_dict
        return problem.plans[best[1]], metadata_dict

    def _optimise(
        self,
        objective: Callable[[Sequence[float]], float],
        initial_params: Sequence[float],
    ) -> list[float]:
        import numpy as np

        budget = self.config.max_evaluations
        if self.config.optimizer == "COBYLA":
            from scipy.optimize import minimize

            def wrapped(values: np.ndarray) -> float:
                return objective([float(v) for v in values])

            result = minimize(
                wrapped,
                np.asarray(initial_params, dtype=float),
                method="COBYLA",
                options={"maxiter": budget, "rhobeg": self.config.rhobeg, "tol": 1e-4},
            )
            return [float(v) for v in result.x]

        # SPSA: two evaluations per iteration, Bernoulli perturbations.
        return self._optimise_spsa(objective, initial_params)

    def _optimise_spsa(
        self,
        objective: Callable[[Sequence[float]], float],
        initial_params: Sequence[float],
    ) -> list[float]:
        import numpy as np

        budget = self.config.max_evaluations
        params = np.asarray(initial_params, dtype=float).copy()
        rng = np.random.default_rng(987_654_321)
        alpha, gamma, big_a, small_c = 0.602, 0.101, max(1.0, budget // 10), 0.1
        evaluations = 0
        iteration = 0
        while evaluations + 2 <= budget:
            a_k = 0.1 / ((big_a + iteration + 1) ** alpha)
            c_k = small_c / ((iteration + 1) ** gamma)
            perturbation = rng.choice(np.array([-1.0, 1.0]), size=params.size)
            plus = objective([float(v) for v in params + c_k * perturbation])
            minus = objective([float(v) for v in params - c_k * perturbation])
            evaluations += 2
            gradient = (plus - minus) / (2.0 * c_k * perturbation)
            params = params - a_k * np.asarray(gradient, dtype=float)
            iteration += 1
        return [float(v) for v in params]
