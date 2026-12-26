"""One-hot QUBO construction and QUBO-to-Ising conversion.

All energy values are in queue vehicle-seconds (veh*s). The constant offset is
kept explicit everywhere: QUBO energy is ``x^T Q x + offset``, and Ising energy
is ``sum(h_i Z_i) + sum(J_ij Z_i Z_j) + constant``. Dropping either constant
would silently change the objective.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from app.domain.optimisation.bit_order import decode_canonical_bitstring, validate_bitstring

DEFAULT_FORMULATION_ID = "quorvia_one_hot_stage_a_v1"
_QUBO_TOLERANCE = 1e-9


class QuboProblem(BaseModel):
    """Symmetric QUBO matrix plus its constant energy offset."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    formulation_id: str
    variable_ids: tuple[str, ...]
    costs_veh_s: tuple[float, ...]
    penalty_veh_s: float
    offset_veh_s: float
    q_matrix: tuple[tuple[float, ...], ...]

    @property
    def num_variables(self) -> int:
        return len(self.variable_ids)

    @field_validator("costs_veh_s")
    @classmethod
    def _valid_costs(cls, value: tuple[float, ...]) -> tuple[float, ...]:
        if not value:
            raise ValueError("a QUBO needs at least one variable")
        for cost in value:
            if not math.isfinite(cost) or cost < 0.0:
                raise ValueError("linear costs must be finite and non-negative")
        return value

    @field_validator("penalty_veh_s", "offset_veh_s")
    @classmethod
    def _finite_scalar(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("penalty and offset must be finite")
        return value

    @model_validator(mode="after")
    def _consistent_matrix(self) -> Self:
        n = len(self.variable_ids)
        if n == 0:
            raise ValueError("variable_ids must not be empty")
        if len(set(self.variable_ids)) != n:
            raise ValueError("variable_ids must be unique")
        if len(self.costs_veh_s) != n:
            raise ValueError("costs_veh_s must have one entry per variable")
        if len(self.q_matrix) != n or any(len(row) != n for row in self.q_matrix):
            raise ValueError("q_matrix must be square with shape (n, n)")
        for i in range(n):
            for j in range(i + 1, n):
                if not math.isclose(
                    self.q_matrix[i][j], self.q_matrix[j][i], abs_tol=_QUBO_TOLERANCE
                ):
                    raise ValueError("q_matrix must be symmetric")
        for row in self.q_matrix:
            for entry in row:
                if not math.isfinite(entry):
                    raise ValueError("q_matrix entries must be finite")
        max_cost = max(self.costs_veh_s)
        if self.penalty_veh_s <= max_cost:
            raise ValueError(
                f"penalty {self.penalty_veh_s:g} must be strictly greater than "
                f"the largest feasible cost {max_cost:g}"
            )
        return self


class IsingModel(BaseModel):
    """Ising coefficients equivalent to a QUBO under ``x_i = (1 - Z_i) / 2``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    num_variables: int
    h: tuple[float, ...]
    j_pairs: tuple[tuple[int, int, float], ...]
    constant: float
    mapping: Literal["x=(1-Z)/2"] = "x=(1-Z)/2"
    bit_order: Literal["index_0_left"] = "index_0_left"

    @model_validator(mode="after")
    def _consistent_shape(self) -> Self:
        if self.num_variables <= 0 or len(self.h) != self.num_variables:
            raise ValueError("h must have one entry per variable")
        expected_pairs = self.num_variables * (self.num_variables - 1) // 2
        if len(self.j_pairs) != expected_pairs:
            raise ValueError("j_pairs must contain exactly one coefficient per i<j pair")
        seen: set[tuple[int, int]] = set()
        for i, j, value in self.j_pairs:
            if not (0 <= i < j < self.num_variables):
                raise ValueError("j_pairs must be ordered as 0 <= i < j < n")
            if (i, j) in seen or not math.isfinite(value):
                raise ValueError("j_pairs must have unique, finite coefficients")
            seen.add((i, j))
        if not math.isfinite(self.constant) or any(not math.isfinite(v) for v in self.h):
            raise ValueError("Ising coefficients must be finite")
        return self


def build_one_hot_qubo(
    variable_ids: Sequence[str],
    costs_veh_s: Sequence[float],
    formulation_id: str = DEFAULT_FORMULATION_ID,
    penalty_margin_veh_s: float = 1.0,
) -> QuboProblem:
    """Build ``E(x) = sum_i c_i x_i + P (sum_i x_i - 1)^2``.

    Because every ``c_i`` is non-negative, choosing ``P > max_i c_i`` makes
    every one-hot assignment strictly cheaper than every zero or multi-hot
    assignment. Expanding with ``x_i^2 = x_i`` gives:

        E(x) = P + sum_i (c_i - P) x_i + 2 P sum_{i<j} x_i x_j

    so ``Q_ii = c_i - P``, ``Q_ij = Q_ji = P`` and ``offset = P``.
    """
    ids = tuple(variable_ids)
    costs = tuple(float(cost) for cost in costs_veh_s)
    if len(ids) != len(costs):
        raise ValueError("variable_ids and costs_veh_s must have the same length")
    if not math.isfinite(penalty_margin_veh_s) or penalty_margin_veh_s <= 0.0:
        raise ValueError("penalty_margin_veh_s must be finite and strictly positive")
    if not formulation_id.strip():
        raise ValueError("formulation_id must not be empty")

    max_cost = max(costs, default=0.0)
    penalty = max_cost + penalty_margin_veh_s
    if not math.isfinite(penalty) or penalty <= max_cost:
        raise ValueError("penalty is not strictly larger than the maximum feasible cost")

    n = len(ids)
    q_matrix = tuple(
        tuple((costs[i] - penalty) if i == j else penalty for j in range(n)) for i in range(n)
    )
    return QuboProblem(
        formulation_id=formulation_id,
        variable_ids=ids,
        costs_veh_s=costs,
        penalty_veh_s=penalty,
        offset_veh_s=penalty,
        q_matrix=q_matrix,
    )


def qubo_energy(bitstring: str, problem: QuboProblem) -> float:
    """Evaluate ``x^T Q x + offset`` for a canonical bitstring."""
    validate_bitstring(bitstring, problem.num_variables)
    bits = [1.0 if bit == "1" else 0.0 for bit in bitstring]
    n = problem.num_variables

    energy = problem.offset_veh_s
    for i in range(n):
        if bits[i]:
            energy += problem.q_matrix[i][i]
            for j in range(i + 1, n):
                if bits[j]:
                    energy += 2.0 * problem.q_matrix[i][j]
    if not math.isfinite(energy):
        raise ValueError("QUBO energy is not finite")
    return energy


def ising_from_qubo(problem: QuboProblem) -> IsingModel:
    """Convert a symmetric QUBO with offset into Ising form.

    Substitute ``x_i = (1 - Z_i) / 2`` into ``sum_i Q_ii x_i +
    sum_{i != j} Q_ij x_i x_j + offset``. For symmetric Q:

        h_i      = -0.5 * (Q_ii + sum_{j != i} Q_ij)
        J_ij     =  0.5 * Q_ij                       for i < j
        constant =  offset + 0.5 * sum_i Q_ii
                          + 0.25 * sum_{i != j} Q_ij
    """
    n = problem.num_variables
    q = problem.q_matrix

    h_values = tuple(-0.5 * (q[i][i] + sum(q[i][j] for j in range(n) if j != i)) for i in range(n))
    j_pairs = tuple((i, j, 0.5 * q[i][j]) for i in range(n) for j in range(i + 1, n))
    row_sums = sum(q[i][i] for i in range(n))
    off_diagonal_sum = sum(q[i][j] for i in range(n) for j in range(n) if i != j)
    constant = problem.offset_veh_s + 0.5 * row_sums + 0.25 * off_diagonal_sum

    return IsingModel(
        num_variables=n,
        h=h_values,
        j_pairs=j_pairs,
        constant=constant,
    )


def ising_energy(bitstring: str, model: IsingModel) -> float:
    """Evaluate ``sum(h_i Z_i) + sum(J_ij Z_i Z_j) + constant``.

    Canonical bit 1 maps to spin -1 and bit 0 maps to spin +1, matching
    ``x_i = (1 - Z_i) / 2``.
    """
    validate_bitstring(bitstring, model.num_variables)
    spins = [1.0 - 2.0 * float(bit == "1") for bit in bitstring]

    energy = model.constant + sum(h * spin for h, spin in zip(model.h, spins, strict=True))
    for i, j, coupling in model.j_pairs:
        energy += coupling * spins[i] * spins[j]
    if not math.isfinite(energy):
        raise ValueError("Ising energy is not finite")
    return energy


def selected_variable_ids(bitstring: str, problem: QuboProblem) -> tuple[str, ...]:
    """Return the variable identifiers selected by a canonical bitstring."""
    return tuple(
        problem.variable_ids[index]
        for index in decode_canonical_bitstring(bitstring, problem.num_variables)
    )
