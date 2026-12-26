"""Exhaustive QUBO/Ising, bit-order and exact-optimum tests."""

from __future__ import annotations

import math

import pytest

from app.domain.optimisation.bit_order import (
    canonical_bitstring_from_indices,
    canonical_to_qiskit_measurement,
    decode_canonical_bitstring,
    qiskit_measurement_to_canonical,
)
from app.domain.optimisation.exact import ExactEvaluator, relative_gap_percent
from app.domain.optimisation.fixtures import (
    build_stage_a_instance,
    one_junction_network,
    sample_traffic_state,
    stage_a_candidate_plans,
)
from app.domain.optimisation.qubo import (
    QuboProblem,
    build_one_hot_qubo,
    ising_energy,
    ising_from_qubo,
    qubo_energy,
)
from app.domain.traffic.models import ApproachId, TrafficState


def test_bit_order_helpers_use_index_zero_on_the_left() -> None:
    assert decode_canonical_bitstring("0100", 4) == (1,)
    assert canonical_bitstring_from_indices([1], 4) == "0100"
    assert canonical_bitstring_from_indices([], 4) == "0000"

    # Qiskit prints qubit 3 first and qubit 0 last. Variable 1 is qubit 1,
    # which appears at position 2 of a 4-character Qiskit measurement.
    assert canonical_to_qiskit_measurement("0100", 4) == "0010"
    assert qiskit_measurement_to_canonical("0010", 4) == "0100"

    for value in range(16):
        canonical = format(value, "04b")
        display = canonical_to_qiskit_measurement(canonical, 4)
        assert qiskit_measurement_to_canonical(display, 4) == canonical


@pytest.mark.parametrize("bad", ["010", "0120", "01000"])
def test_bit_order_helpers_reject_malformed_strings(bad: str) -> None:
    with pytest.raises(ValueError):
        decode_canonical_bitstring(bad, 4)


def test_canonical_bitstring_rejects_out_of_range_indices() -> None:
    with pytest.raises(ValueError):
        canonical_bitstring_from_indices([4], 4)


def test_stage_a_qubo_matrix_and_penalty_match_derivation() -> None:
    instance = build_stage_a_instance()
    problem = instance.problem

    assert problem.formulation_id == "quorvia_one_hot_stage_a_v1"
    assert problem.variable_ids == ("ns_10s", "ns_20s", "ew_10s", "ew_20s")
    assert problem.costs_veh_s == pytest.approx((710.0, 520.0, 865.0, 865.0))
    assert problem.penalty_veh_s == 866.0
    assert problem.offset_veh_s == 866.0
    assert problem.q_matrix == (
        (-156.0, 866.0, 866.0, 866.0),
        (866.0, -346.0, 866.0, 866.0),
        (866.0, 866.0, -1.0, 866.0),
        (866.0, 866.0, 866.0, -1.0),
    )
    assert qubo_energy("0100", problem) == pytest.approx(520.0)
    assert qubo_energy("0000", problem) == pytest.approx(866.0)


def test_ising_coefficients_match_worked_example() -> None:
    instance = build_stage_a_instance()
    ising = ising_from_qubo(instance.problem)

    assert ising.h == pytest.approx((-1221.0, -1126.0, -1298.5, -1298.5))
    assert len(ising.j_pairs) == 6
    assert all(coupling == pytest.approx(433.0) for _, _, coupling in ising.j_pairs)
    assert ising.constant == pytest.approx(3212.0)
    assert ising_energy("0100", ising) == pytest.approx(520.0)
    assert ising_energy("0000", ising) == pytest.approx(866.0)


def test_qubo_and_ising_energies_agree_for_every_bitstring() -> None:
    instance = build_stage_a_instance()
    ising = ising_from_qubo(instance.problem)

    for value in range(16):
        bitstring = format(value, "04b")
        evaluation = instance.evaluator.evaluate_bitstring(bitstring)
        assert evaluation.qubo_energy_veh_s == pytest.approx(ising_energy(bitstring, ising))
        assert evaluation.ising_energy_veh_s == pytest.approx(evaluation.qubo_energy_veh_s)


def test_feasible_bitstrings_match_direct_cost_and_infeasible_respect_penalty() -> None:
    instance = build_stage_a_instance()
    problem = instance.problem
    feasible = {"1000": 710.0, "0100": 520.0, "0010": 865.0, "0001": 865.0}

    for value in range(16):
        bitstring = format(value, "04b")
        evaluation = instance.evaluator.evaluate_bitstring(bitstring)
        if bitstring in feasible:
            assert evaluation.feasibility.valid
            assert evaluation.direct_objective_veh_s == pytest.approx(feasible[bitstring])
            assert evaluation.qubo_energy_veh_s == pytest.approx(feasible[bitstring])
        else:
            assert not evaluation.feasibility.valid
            assert evaluation.direct_objective_veh_s is None
            assert evaluation.qubo_energy_veh_s >= problem.penalty_veh_s - 1e-9


def test_exact_solver_returns_hand_computed_optimum() -> None:
    instance = build_stage_a_instance()
    result = instance.evaluator.solve()

    assert result.evaluations == 16
    assert result.feasible_count == 4
    assert result.best_bitstring == "0100"
    assert result.best_feasible_cost_veh_s == pytest.approx(520.0)
    assert result.optimum_bitstrings == ("0100",)
    assert result.min_qubo_energy_veh_s == pytest.approx(520.0)
    assert result.min_ising_energy_veh_s == pytest.approx(520.0)
    assert result.min_qubo_energy_feasible_veh_s == pytest.approx(520.0)


def test_penalty_bound_holds_for_various_non_negative_cost_vectors() -> None:
    plans = stage_a_candidate_plans()
    network = one_junction_network()
    state = sample_traffic_state()
    vectors = (
        (0.0, 0.0, 0.0, 0.0),
        (1.5, 0.2, 3.0, 2.2),
        (100.0, 5.0, 0.0, 50.0),
    )

    for costs in vectors:
        problem = build_one_hot_qubo(
            variable_ids=tuple(plan.plan_id for plan in plans),
            costs_veh_s=costs,
        )
        evaluator = ExactEvaluator(problem, plans, network, state)
        result = evaluator.solve()

        assert result.min_qubo_energy_veh_s == pytest.approx(min(costs))
        assert result.min_qubo_energy_feasible_veh_s == pytest.approx(min(costs))
        assert result.best_feasible_cost_veh_s == pytest.approx(min(costs))
        for bitstring in result.optimum_bitstrings:
            assert evaluator.evaluate_bitstring(bitstring).feasibility.valid


def test_zero_cost_instance_reports_deterministic_ties() -> None:
    zero_state = TrafficState(
        queues_vehicles=dict.fromkeys(ApproachId, 0.0),
        saturation_flow_veh_per_s=dict.fromkeys(ApproachId, 0.5),
    )
    instance = build_stage_a_instance(state=zero_state)
    result = instance.evaluator.solve()

    assert result.best_bitstring == "0001"
    assert result.best_feasible_cost_veh_s == 0.0
    assert result.optimum_bitstrings == ("0001", "0010", "0100", "1000")
    assert result.min_qubo_energy_veh_s == 0.0


def test_ising_mapping_general_symmetric_qubo_with_offset() -> None:
    problem = QuboProblem(
        formulation_id="general-symmetry-check",
        variable_ids=("a", "b", "c"),
        costs_veh_s=(0.0, 0.0, 0.0),
        penalty_veh_s=10.0,
        offset_veh_s=2.5,
        q_matrix=(
            (1.0, -0.5, 2.0),
            (-0.5, 3.0, 0.25),
            (2.0, 0.25, -1.0),
        ),
    )
    ising = ising_from_qubo(problem)

    for value in range(8):
        bitstring = format(value, "03b")
        assert ising_energy(bitstring, ising) == pytest.approx(qubo_energy(bitstring, problem))


def test_relative_gap_percent_and_zero_optimum_handling() -> None:
    assert relative_gap_percent(520.0, 520.0) == 0.0
    assert relative_gap_percent(600.0, 520.0) == pytest.approx(100.0 * 80.0 / 520.0)
    assert relative_gap_percent(0.0, 0.0) == 0.0
    assert relative_gap_percent(5.0, 0.0) is None

    with pytest.raises(ValueError):
        relative_gap_percent(-1.0, 10.0)


def test_formulation_and_enumeration_guards() -> None:
    instance = build_stage_a_instance()
    with pytest.raises(ValueError, match="limited to"):
        instance.evaluator.solve(max_variables=2)

    with pytest.raises(ValueError, match="symmetric"):
        QuboProblem(
            formulation_id="bad-symmetry",
            variable_ids=("a", "b"),
            costs_veh_s=(1.0, 2.0),
            penalty_veh_s=5.0,
            offset_veh_s=5.0,
            q_matrix=((1.0, 2.0), (0.0, 2.0)),
        )

    with pytest.raises(ValueError, match="strictly greater"):
        QuboProblem(
            formulation_id="bad-penalty",
            variable_ids=("a", "b"),
            costs_veh_s=(3.0, 10.0),
            penalty_veh_s=10.0,
            offset_veh_s=10.0,
            q_matrix=((-7.0, 10.0), (10.0, 0.0)),
        )

    with pytest.raises(ValueError, match="match candidate plan identifiers"):
        ExactEvaluator(
            problem=build_one_hot_qubo(("other", "names", "x", "y"), (1.0, 2.0, 3.0, 4.0)),
            plans=instance.plans,
            network=instance.network,
            state=instance.state,
        )


def test_energy_equivalence_does_not_depend_on_floating_noise() -> None:
    instance = build_stage_a_instance()
    ising = ising_from_qubo(instance.problem)

    for value in range(16):
        bitstring = format(value, "04b")
        assert math.isclose(
            qubo_energy(bitstring, instance.problem),
            ising_energy(bitstring, ising),
            abs_tol=1e-9,
        )
