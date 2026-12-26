"""QAOA + simulated-annealing tests (quantum parts skip without the stack)."""

from __future__ import annotations

import importlib.util
from importlib import metadata

import pytest
from tests.unit.solvers.scenarios import canonical_problem

from app.domain.optimisation.fixtures import build_stage_a_instance
from app.domain.traffic.models import PhaseId, SignalControllerState
from app.solvers.qaoa import QaoaConfig, QaoaSolver
from app.solvers.quantum_adapter import (
    build_ansatz,
    build_cost_operator,
    decode_counts,
    parameter_assignment,
    score_counts,
)
from app.solvers.qubo_heuristic import SimulatedAnnealingConfig, SimulatedAnnealingSolver

QUANTUM_AVAILABLE = (
    importlib.util.find_spec("qiskit") is not None
    and importlib.util.find_spec("qiskit_aer") is not None
)
quantum_only = pytest.mark.skipif(
    not QUANTUM_AVAILABLE,
    reason="qiskit/qiskit-aer unavailable; install backend[quantum] to run QAOA tests",
)


@quantum_only
def test_cost_operator_matches_ising_coefficients() -> None:
    ising = build_stage_a_instance().evaluator.ising_model
    operator = build_cost_operator(ising)

    terms = {
        str(term): float(coeff.real)
        for term, coeff in zip(operator.paulis, operator.coeffs, strict=True)
    }
    assert terms["IIII"] == pytest.approx(ising.constant)
    # Qubit 0 is the rightmost character in a Pauli label.
    assert terms["IIIZ"] == pytest.approx(ising.h[0])
    assert terms["ZIII"] == pytest.approx(ising.h[3])
    pair_terms = [label for label in terms if label.count("Z") == 2]
    assert len(pair_terms) == 6
    assert all(terms[label] == pytest.approx(433.0) for label in pair_terms)


@quantum_only
def test_ansatz_builds_with_expected_parameters() -> None:
    ising = build_stage_a_instance().evaluator.ising_model
    ansatz = build_ansatz(ising, reps=2)

    assert ansatz.num_qubits == 4
    assert len(ansatz.parameters) == 4
    assignment = parameter_assignment(ansatz, [0.1, 0.2, 0.3, 0.4])
    bound = ansatz.assign_parameters(assignment)
    assert len(bound.parameters) == 0


def test_decode_counts_reverses_qiskit_bit_order() -> None:
    # Qiskit prints qubit 3 first; variable 1 (qubit 1) sits at position 2.
    assert decode_counts({"0010": 7}, 4) == {"0100": 7}
    assert decode_counts({"0000": 1, "1000": 2}, 4) == {"0000": 1, "0001": 2}


def test_score_counts_handles_mixed_feasibility() -> None:
    instance = build_stage_a_instance()
    expected, feasible, total, best = score_counts(
        {"0100": 10, "0000": 5, "1010": 5},
        instance.problem,
        instance.problem.costs_veh_s,
        frozenset({0, 1, 2, 3}),
    )

    # Energies: 520 (0100), 866 (0000), 710+865+866=2441 (1010).
    assert expected == pytest.approx((10 * 520.0 + 5 * 866.0 + 5 * 2441.0) / 20.0)
    assert (feasible, total) == (10, 20)
    assert best is not None
    assert best[0] == "0100"
    assert best[2] == pytest.approx(520.0)


@quantum_only
def test_qaoa_recovers_canonical_optimum_with_cobyla() -> None:
    solver = QaoaSolver(QaoaConfig(shots=1024, max_evaluations=25))
    result = solver.solve(canonical_problem(seed=42))

    assert result.feasible is True
    assert result.selected_plan is not None
    assert result.selected_plan.plan_id == "ns_20s"
    assert result.total_cost_veh_s == pytest.approx(520.0)

    metadata_dict = result.metadata
    assert metadata_dict["formulation_id"] == "quorvia_one_hot_stage_a_v1"
    assert metadata_dict["num_qubits"] == 4
    assert metadata_dict["reps"] == 1
    assert metadata_dict["optimizer"] == "COBYLA"
    assert metadata_dict["shots"] == 1024
    assert metadata_dict["best_feasible_bitstring"] == "0100"
    assert metadata_dict["best_feasible_objective_veh_s"] == pytest.approx(520.0)
    feasibility_rate = metadata_dict["feasibility_rate_overall"]
    evaluations_run = metadata_dict["objective_evaluations"]
    assert isinstance(feasibility_rate, float)
    assert 0.0 < feasibility_rate < 1.0
    assert isinstance(evaluations_run, int)
    assert evaluations_run >= 10
    versions = metadata_dict["package_versions"]
    assert isinstance(versions, dict)
    assert versions["qiskit"] == metadata.version("qiskit")
    assert metadata_dict["mixer"] == "standard_X_constraint_non_preserving"


@quantum_only
def test_qaoa_spsa_smoke_run_returns_feasible_plan() -> None:
    solver = QaoaSolver(QaoaConfig(optimizer="SPSA", shots=512, max_evaluations=12))
    result = solver.solve(canonical_problem(seed=3))

    assert result.feasible is True
    assert result.selected_plan is not None
    assert result.metadata["optimizer"] == "SPSA"
    evaluations_run = result.metadata["objective_evaluations"]
    assert isinstance(evaluations_run, int)
    assert evaluations_run <= 12


@quantum_only
def test_qaoa_returns_no_plan_during_clearance() -> None:
    problem = canonical_problem(
        controller_state=SignalControllerState(
            previous_phase=PhaseId.NS_THROUGH, clearance_completed=False
        )
    )
    result = QaoaSolver(QaoaConfig(shots=256, max_evaluations=6)).solve(problem)

    assert result.selected_plan is None
    assert result.feasible is False


def test_qaoa_config_validation_and_qubit_guard() -> None:
    with pytest.raises(ValueError):
        QaoaConfig(reps=0)
    with pytest.raises(ValueError):
        QaoaConfig(shots=0)
    with pytest.raises(ValueError):
        QaoaSolver(QaoaConfig(max_qubits=2)).solve(canonical_problem())


def test_simulated_annealing_finds_optimum_deterministically() -> None:
    problem = canonical_problem(seed=42)
    solver = SimulatedAnnealingSolver(SimulatedAnnealingConfig(iterations=2000))

    first = solver.solve(problem)
    second = solver.solve(problem)

    assert first.selected_plan is not None
    assert first.selected_plan.plan_id == "ns_20s"
    assert first.total_cost_veh_s == pytest.approx(520.0)
    assert first.model_copy(update={"runtime_seconds": 0.0}) == second.model_copy(
        update={"runtime_seconds": 0.0}
    )
    assert first.metadata["evaluations"] == 2001
