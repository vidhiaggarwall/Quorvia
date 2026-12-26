"""Schema parity, feasibility and determinism tests for all classical solvers."""

from __future__ import annotations

import pytest
from tests.unit.solvers.scenarios import canonical_problem

from app.domain.optimisation.bit_order import canonical_bitstring_from_indices
from app.domain.traffic.costs import plan_cost_veh_s
from app.domain.traffic.feasibility import ViolationCode, validate_plan
from app.domain.traffic.models import ApproachId, PhaseId, SignalControllerState, TrafficState
from app.solvers import build_default_solvers
from app.solvers.base import Solver, SolverProblem


def _zero_state() -> TrafficState:
    return TrafficState(
        queues_vehicles=dict.fromkeys(ApproachId, 0.0),
        saturation_flow_veh_per_s=dict.fromkeys(ApproachId, 0.5),
    )


def _classical_solvers() -> dict[str, Solver]:
    # The default QAOA configuration is deliberately excluded from the
    # multi-seed contract loops below (each run costs seconds of simulator
    # time); test_quantum.py covers QAOA schema parity with a small budget.
    return {
        solver_id: solver
        for solver_id, solver in build_default_solvers().items()
        if solver_id != "qaoa"
    }


@pytest.mark.parametrize("seed", [0, 7, 42, 10_000])
def test_all_solvers_share_result_schema_on_canonical_problem(seed: int) -> None:
    problem = canonical_problem(seed=seed)
    expected_fields = set(build_default_solvers()["fixed_time"].solve(problem).model_dump())

    for solver_id, solver in _classical_solvers().items():
        result = solver.solve(problem)

        assert set(result.model_dump()) == expected_fields
        assert result.solver_id == solver_id
        assert result.seed == seed
        assert result.feasible is True
        assert result.selected_plan is not None
        assert result.objective is not None

        index = problem.plans.index(result.selected_plan)
        assert result.bitstring == canonical_bitstring_from_indices([index], len(problem.plans))
        assert result.total_cost_veh_s == pytest.approx(
            plan_cost_veh_s(result.selected_plan, problem.traffic_state, problem.network)
        )
        assert validate_plan(result.selected_plan, problem.network, problem.controller_state).valid
        assert result.runtime_seconds >= 0.0
        assert result.solver_config
        assert result.metadata["feasible_candidate_count"] == 4


def test_all_solvers_are_deterministic_for_a_fixed_problem() -> None:
    problem = canonical_problem(seed=123)

    for solver in _classical_solvers().values():
        first = solver.solve(problem)
        second = solver.solve(problem)

        assert first.model_copy(update={"runtime_seconds": 0.0}) == second.model_copy(
            update={"runtime_seconds": 0.0}
        )
        assert first.selected_plan == second.selected_plan
        assert first.total_cost_veh_s == second.total_cost_veh_s


def test_solver_problem_rejects_bad_seeds_and_duplicate_plans() -> None:
    problem = canonical_problem()
    data = problem.model_dump()

    with pytest.raises(ValueError, match="seed"):
        SolverProblem.model_validate({**data, "seed": -1})

    duplicate = problem.model_copy(update={"plans": (problem.plans[0], problem.plans[0])})
    assert duplicate.plans[0] == duplicate.plans[1]  # copy bypasses validation by design
    with pytest.raises(ValueError, match="unique"):
        SolverProblem.model_validate({**data, "plans": data["plans"][:1] * 2})


def test_no_solver_emits_a_green_plan_while_clearance_is_active() -> None:
    problem = canonical_problem(
        controller_state=SignalControllerState(
            previous_phase=PhaseId.NS_THROUGH,
            clearance_completed=False,
            elapsed_green_s=10.0,
        )
    )

    for solver in _classical_solvers().values():
        result = solver.solve(problem)

        assert result.selected_plan is None
        assert result.feasible is False
        assert result.objective is None
        assert result.bitstring is None
        assert ViolationCode.CLEARANCE_IN_PROGRESS in {
            violation.code for violation in result.feasibility.violations
        }
        assert result.metadata["feasible_candidate_count"] == 0


def test_all_solvers_stay_feasible_on_zero_queue_state() -> None:
    problem = canonical_problem(traffic_state=_zero_state())

    for solver in _classical_solvers().values():
        result = solver.solve(problem)
        assert result.feasible is True
        assert result.selected_plan is not None
        assert result.total_cost_veh_s == pytest.approx(0.0)


def test_objective_breakdown_terms_match_planning_cost() -> None:
    problem = canonical_problem(seed=1)
    result = build_default_solvers()["exact_small"].solve(problem)

    assert result.objective is not None
    assert result.objective.total_veh_s == pytest.approx(520.0)
    assert result.objective.served_veh_s == pytest.approx(100.0)
    assert result.objective.unserved_veh_s == pytest.approx(420.0)
    assert result.objective.per_approach_veh_s[ApproachId.N] == pytest.approx(64.0)
    assert result.objective.per_approach_veh_s[ApproachId.S] == pytest.approx(36.0)
    assert result.objective.per_approach_veh_s[ApproachId.E] == pytest.approx(240.0)
    assert result.objective.residual_vehicles[ApproachId.N] == pytest.approx(0.0)
