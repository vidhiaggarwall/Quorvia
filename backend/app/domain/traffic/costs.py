"""Deterministic, unit-labelled planning cost for the Stage A QUBO.

This is a queueing proxy used to formulate and verify the optimisation model.
It is NOT a SUMO delay measurement. Later phases evaluate candidate plans in
SUMO and report simulator metrics separately from this planning objective.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from app.domain.traffic.models import CandidatePlan, SignalNetwork, TrafficState


def _require_state_matches_network(state: TrafficState, network: SignalNetwork) -> None:
    if set(state.queues_vehicles) != set(network.approaches):
        raise ValueError(
            f"traffic state approaches {sorted(a.value for a in state.queues_vehicles)} "
            f"do not match network {network.network_id} approaches "
            f"{sorted(a.value for a in network.approaches)}"
        )


def approach_queue_vehicle_seconds(
    queue_vehicles: float,
    green_s: float,
    saturation_flow_veh_per_s: float,
    window_s: float,
) -> tuple[float, float]:
    """Integrate the deterministic queue over one decision window.

    Vehicles discharge at ``saturation_flow_veh_per_s`` while the approach has
    green. No new arrivals are added inside the window, which keeps the proxy
    closed-form and reproducible. Returns ``(queue_vehicle_seconds,
    residual_vehicles)``.
    """
    discharge_capacity_veh = saturation_flow_veh_per_s * green_s

    if queue_vehicles <= discharge_capacity_veh:
        # The queue empties at t = queue / flow, so the area under the queue
        # curve during green is the triangle q^2 / (2 * flow).
        queue_vehicle_seconds_during_green = (
            queue_vehicles * queue_vehicles / (2.0 * saturation_flow_veh_per_s)
        )
        residual_vehicles = 0.0
    else:
        # Queue falls linearly all the way to the end of green.
        queue_vehicle_seconds_during_green = (
            queue_vehicles * green_s - 0.5 * saturation_flow_veh_per_s * green_s * green_s
        )
        residual_vehicles = queue_vehicles - discharge_capacity_veh

    queue_vehicle_seconds_after_green = residual_vehicles * (window_s - green_s)
    total = queue_vehicle_seconds_during_green + queue_vehicle_seconds_after_green
    if not math.isfinite(total) or total < 0.0:
        raise ValueError("computed queue cost must be finite and non-negative")
    return total, residual_vehicles


def plan_cost_veh_s(
    plan: CandidatePlan,
    state: TrafficState,
    network: SignalNetwork,
) -> float:
    """Total queue vehicle-seconds for all approaches in one decision window."""
    _require_state_matches_network(state, network)

    phase_definition = next(
        (phase for phase in network.phases if phase.phase_id == plan.phase_id),
        None,
    )
    if phase_definition is None:
        raise ValueError(f"phase {plan.phase_id.value} is not defined in {network.network_id}")

    total_veh_s = 0.0
    for approach in network.approaches:
        queue = state.queues_vehicles[approach]
        flow = state.saturation_flow_veh_per_s[approach]

        if approach in phase_definition.serves:
            served_cost_veh_s, _ = approach_queue_vehicle_seconds(
                queue_vehicles=queue,
                green_s=plan.green_s,
                saturation_flow_veh_per_s=flow,
                window_s=network.window_s,
            )
            total_veh_s += served_cost_veh_s
        else:
            # Unserved approaches hold their queue for the full window in this
            # single-epoch proxy. Progression and spillback come in later stages.
            total_veh_s += queue * network.window_s

    return total_veh_s


def candidate_costs_veh_s(
    plans: Sequence[CandidatePlan],
    state: TrafficState,
    network: SignalNetwork,
) -> tuple[float, ...]:
    """Cost vector ``c`` aligned one-to-one with ``plans``."""
    return tuple(plan_cost_veh_s(plan, state, network) for plan in plans)
