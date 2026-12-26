"""Rolling-horizon loop: observe -> solver decides -> safety adapter applies.

Only the first decision of each epoch is applied. The next epoch starts after
the selected green has elapsed; the solver then sees the updated traffic state
and the continuous-green bookkeeping the validator needs. This runner is the
Phase 4 repeatable-run mechanism and the foundation Phase 6 builds on.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from app.domain.traffic.models import CandidatePlan, PhaseId, SignalControllerState, SignalNetwork
from app.simulation.base import SimulationAdapter, SimulationMetrics
from app.solvers.base import Solver, SolverProblem


class EpochRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    epoch_index: int
    start_time_s: float
    solver_id: str
    selected_plan_id: str | None
    green_s: float | None
    bitstring: str | None
    cost_veh_s: float | None
    feasible: bool


class RollingHorizonResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    solver_id: str
    seed: int
    duration_s: float
    metrics: SimulationMetrics
    epochs: tuple[EpochRecord, ...]


def run_rolling_horizon(
    adapter: SimulationAdapter,
    solver: Solver,
    network: SignalNetwork,
    plans: tuple[CandidatePlan, ...],
    seed: int = 42,
    duration_s: float = 600.0,
) -> RollingHorizonResult:
    if duration_s <= 0:
        raise ValueError("duration_s must be positive")

    epochs: list[EpochRecord] = []
    pending_phase: PhaseId | None = None
    epoch_end_s = 0.0
    green_since_s: float | None = None
    tracked_green: PhaseId | None = None
    final_metrics: SimulationMetrics | None = None

    adapter.start()
    try:
        step_index = 0
        while step_index < int(duration_s):
            observation = adapter.observe()
            current_time = observation.time_s

            if observation.current_phase is not None:
                if tracked_green != observation.current_phase:
                    tracked_green = observation.current_phase
                    green_since_s = current_time
            else:
                tracked_green = None
                green_since_s = None

            if not observation.clearance_active and current_time >= epoch_end_s:
                elapsed_green = (
                    current_time - green_since_s
                    if green_since_s is not None and observation.current_phase is not None
                    else 0.0
                )
                problem = SolverProblem(
                    network=network,
                    plans=plans,
                    traffic_state=observation.traffic_state,
                    controller_state=SignalControllerState(
                        previous_phase=observation.current_phase,
                        clearance_completed=True,
                        elapsed_green_s=elapsed_green,
                    ),
                    seed=seed,
                )
                result = solver.solve(problem)
                selected = result.selected_plan
                epochs.append(
                    EpochRecord(
                        epoch_index=len(epochs),
                        start_time_s=current_time,
                        solver_id=result.solver_id,
                        selected_plan_id=selected.plan_id if selected else None,
                        green_s=selected.green_s if selected else None,
                        bitstring=result.bitstring,
                        cost_veh_s=result.total_cost_veh_s,
                        feasible=result.feasible,
                    )
                )
                if selected is not None:
                    pending_phase = selected.phase_id
                    epoch_end_s = current_time + selected.green_s
                else:
                    pending_phase = None
                    epoch_end_s = current_time + 1.0

            observation = adapter.step(pending_phase)
            final_metrics = observation.metrics
            step_index += 1
    finally:
        adapter.close()

    if final_metrics is None:
        raise RuntimeError("rolling-horizon run produced no observations")

    return RollingHorizonResult(
        solver_id=solver.solver_id,
        seed=seed,
        duration_s=duration_s,
        metrics=final_metrics,
        epochs=tuple(epochs),
    )
