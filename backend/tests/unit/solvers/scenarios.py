"""Shared helpers for solver tests built on the canonical Stage A instance."""

from __future__ import annotations

from app.domain.optimisation.fixtures import (
    idle_controller_state,
    one_junction_network,
    sample_traffic_state,
    stage_a_candidate_plans,
)
from app.domain.traffic.models import SignalControllerState, TrafficState
from app.solvers.base import SolverProblem


def canonical_problem(
    controller_state: SignalControllerState | None = None,
    traffic_state: TrafficState | None = None,
    seed: int = 7,
) -> SolverProblem:
    return SolverProblem(
        network=one_junction_network(),
        plans=stage_a_candidate_plans(),
        traffic_state=traffic_state or sample_traffic_state(),
        controller_state=controller_state or idle_controller_state(),
        seed=seed,
    )
