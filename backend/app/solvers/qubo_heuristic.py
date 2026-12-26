"""Simulated-annealing baseline over the same one-hot QUBO.

A classical metaheuristic reference point: it explores bitstrings with a
seeded random walk and Metropolis acceptance, tracking the best *feasible*
plan seen (validator-approved one-hot selections only).
"""

from __future__ import annotations

import math
import random
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, field_validator

from app.domain.optimisation.bit_order import canonical_bitstring_from_indices
from app.domain.optimisation.qubo import build_one_hot_qubo, qubo_energy
from app.domain.traffic.costs import candidate_costs_veh_s
from app.domain.traffic.models import CandidatePlan
from app.solvers.base import Solver, SolverProblem


class SimulatedAnnealingConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    iterations: int = 2000
    temperature_start_veh_s: float = 100.0
    temperature_end_veh_s: float = 0.1

    @field_validator("iterations")
    @classmethod
    def _positive_iterations(cls, value: int) -> int:
        if value < 1:
            raise ValueError("iterations must be positive")
        return value

    @field_validator("temperature_start_veh_s", "temperature_end_veh_s")
    @classmethod
    def _positive_temperatures(cls, value: float) -> float:
        if not math.isfinite(value) or value <= 0.0:
            raise ValueError("temperatures must be finite and positive")
        return value


class SimulatedAnnealingSolver(Solver):
    solver_id = "simulated_annealing"

    def __init__(self, config: SimulatedAnnealingConfig | None = None) -> None:
        self.config = config or SimulatedAnnealingConfig()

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
        costs = candidate_costs_veh_s(problem.plans, problem.traffic_state, problem.network)
        qubo = build_one_hot_qubo(
            variable_ids=tuple(plan.plan_id for plan in problem.plans),
            costs_veh_s=costs,
        )
        feasible_indices = [problem.plans.index(plan) for plan in feasible]
        rng = random.Random(problem.seed)

        current_index = rng.choice(feasible_indices)
        current_bits = canonical_bitstring_from_indices([current_index], n)
        current_energy = qubo_energy(current_bits, qubo)
        best_index = current_index
        best_cost = costs[current_index]

        start_temp = self.config.temperature_start_veh_s
        end_temp = self.config.temperature_end_veh_s
        total_iters = self.config.iterations
        accepted_moves = 0

        for iteration in range(total_iters):
            fraction = iteration / max(1, total_iters - 1)
            temperature = start_temp * ((end_temp / start_temp) ** fraction)

            flip = rng.randrange(n)
            candidate_bits = (
                current_bits[:flip]
                + ("1" if current_bits[flip] == "0" else "0")
                + current_bits[flip + 1 :]
            )
            candidate_energy = qubo_energy(candidate_bits, qubo)
            delta = candidate_energy - current_energy
            if delta <= 0.0 or rng.random() < math.exp(-delta / temperature):
                current_bits = candidate_bits
                current_energy = candidate_energy
                accepted_moves += 1

            selected = [i for i, bit in enumerate(current_bits) if bit == "1"]
            if (
                len(selected) == 1
                and selected[0] in feasible_indices
                and costs[selected[0]] < best_cost - 1e-9
            ):
                best_index = selected[0]
                best_cost = costs[selected[0]]

        return problem.plans[best_index], {
            "reason": "simulated_annealing_best_feasible",
            "formulation_id": qubo.formulation_id,
            "iterations": total_iters,
            "evaluations": total_iters + 1,
            "accepted_moves": accepted_moves,
            "temperature_start_veh_s": start_temp,
            "temperature_end_veh_s": end_temp,
            "seed": problem.seed,
        }
