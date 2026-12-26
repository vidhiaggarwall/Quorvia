"""Qiskit adapter: Ising Hamiltonian, QAOA ansatz and count decoding.

Everything Qiskit-specific lives here so the traffic domain and the solver
contract stay library-agnostic. Qiskit imports are deferred to call time so
the rest of the backend imports fine without the optional quantum stack.

Bit-order contract (see `app.domain.optimisation.bit_order`): variable/qubit
`i` is canonical character `i` (leftmost). Qiskit Pauli labels and measured
bitstrings put qubit 0 last, and the helpers here translate accordingly.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from app.domain.optimisation.bit_order import qiskit_measurement_to_canonical
from app.domain.optimisation.qubo import IsingModel, QuboProblem, qubo_energy

if TYPE_CHECKING:
    from qiskit.circuit.library import QAOAAnsatz
    from qiskit.quantum_info import SparsePauliOp


def _pauli_label(num_qubits: int, terms: dict[int, str]) -> str:
    """Build a Pauli label; qubit 0 is the rightmost character."""
    chars = ["I"] * num_qubits
    for qubit, pauli in terms.items():
        chars[num_qubits - 1 - qubit] = pauli
    return "".join(chars)


def build_cost_operator(model: IsingModel) -> SparsePauliOp:
    """SparsePauliOp for `sum h_i Z_i + sum J_ij Z_i Z_j + constant`."""
    from qiskit.quantum_info import SparsePauliOp

    n = model.num_variables
    terms: list[tuple[str, float]] = [("I" * n, model.constant)]
    for i in range(n):
        terms.append((_pauli_label(n, {i: "Z"}), model.h[i]))
    for i, j, coupling in model.j_pairs:
        terms.append((_pauli_label(n, {i: "Z", j: "Z"}), coupling))
    return SparsePauliOp.from_list(terms)


def build_ansatz(model: IsingModel, reps: int) -> QAOAAnsatz:
    """QAOA ansatz with the standard (constraint-non-preserving) X mixer."""
    from qiskit.circuit.library import QAOAAnsatz
    from qiskit.quantum_info import SparsePauliOp

    n = model.num_variables
    mixer_terms = [(_pauli_label(n, {i: "X"}), 1.0) for i in range(n)]
    mixer = SparsePauliOp.from_list(mixer_terms)
    return QAOAAnsatz(cost_operator=build_cost_operator(model), mixer_operator=mixer, reps=reps)


def parameter_assignment(ansatz: QAOAAnsatz, vector: list[float]) -> dict[Any, float]:
    """Map our `[beta_0..beta_{p-1}, gamma_0..gamma_{p-1}]` vector to parameters."""
    params = list(ansatz.parameters)
    if len(vector) != len(params):
        raise ValueError(f"expected {len(params)} parameters, got {len(vector)}")
    reps = len(params) // 2
    beta_values = vector[:reps]
    gamma_values = vector[reps:]
    assignment: dict[Any, float] = {}
    for param in params:
        name = param.name
        if name.startswith("β"):
            index = int(name.strip("β[]"))
            assignment[param] = float(beta_values[index])
        elif name.startswith("γ"):
            index = int(name.strip("γ[]"))
            assignment[param] = float(gamma_values[index])
        else:  # pragma: no cover - QAOAAnsatz naming is stable in pinned versions
            raise ValueError(f"unexpected QAOA parameter name {name!r}")
    return assignment


def decode_counts(counts: Mapping[str, int], num_variables: int) -> dict[str, int]:
    """Translate Qiskit measurement strings into canonical bitstrings."""
    decoded: dict[str, int] = {}
    for measurement, count in counts.items():
        cleaned = measurement.replace(" ", "")
        canonical = qiskit_measurement_to_canonical(cleaned, num_variables)
        decoded[canonical] = decoded.get(canonical, 0) + int(count)
    return decoded


def score_counts(
    canonical_counts: Mapping[str, int],
    problem: QuboProblem,
    costs_veh_s: tuple[float, ...],
    feasible_indices: frozenset[int],
) -> tuple[float, int, int, tuple[str, int, float] | None]:
    """Expected QUBO energy, feasible/total samples, best feasible sample.

    The best feasible entry is `(bitstring, index, direct_cost)`; ties keep
    the lexicographically first bitstring so reporting is deterministic.
    """
    total = 0
    feasible_samples = 0
    weighted_energy = 0.0
    best: tuple[str, int, float] | None = None

    for bitstring in sorted(canonical_counts):
        count = canonical_counts[bitstring]
        total += count
        weighted_energy += count * qubo_energy(bitstring, problem)
        indices = [index for index, bit in enumerate(bitstring) if bit == "1"]
        if len(indices) == 1 and indices[0] in feasible_indices:
            feasible_samples += count
            cost = costs_veh_s[indices[0]]
            if best is None or cost < best[2] - 1e-9:
                best = (bitstring, indices[0], cost)

    if total <= 0:
        raise ValueError("cannot score an empty measurement distribution")
    return weighted_energy / total, feasible_samples, total, best
