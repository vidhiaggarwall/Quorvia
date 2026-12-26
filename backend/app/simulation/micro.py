"""Deterministic micro traffic model for fast unit tests.

This is a deliberately simple queue-discharge model, NOT SUMO. It exists so
controller/runner logic can be tested quickly and deterministically. Metrics
here are approximations (fixed exit travel delay, stop events counted when a
served queue is cut off by a phase switch) and must never be reported as
SUMO results. Research evaluation uses `SumoAdapter`.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from app.domain.traffic.models import ApproachId, PhaseId, TrafficState
from app.simulation.assets import DemandScenario
from app.simulation.base import Observation, SimulationMetrics

SERVED_APPROACHES: dict[PhaseId, tuple[ApproachId, ...]] = {
    PhaseId.NS_THROUGH: (ApproachId.N, ApproachId.S),
    PhaseId.EW_THROUGH: (ApproachId.E, ApproachId.W),
}
EXIT_TRAVEL_S = 7.0


@dataclass
class MicroConfig:
    scenario: DemandScenario
    seed: int = 42
    clearance_s: float = 5.0
    saturation_flow_veh_per_s: float = 0.5
    initial_queues_vehicles: dict[ApproachId, float] = field(default_factory=dict)


class MicroAdapter:
    """Seeded arrivals + deterministic discharge + enforced clearance."""

    def __init__(self, config: MicroConfig) -> None:
        self.config = config
        self._reset()

    def _reset(self) -> None:
        self._time_s = 0.0
        self._queues: dict[ApproachId, float] = {
            approach: float(self.config.initial_queues_vehicles.get(approach, 0.0))
            for approach in ApproachId
        }
        self._current: PhaseId | None = None
        self._last_green: PhaseId | None = None
        self._switches = 0
        self._clearance_remaining_s = 0.0
        self._clearance_target: PhaseId | None = None
        self._metrics = SimulationMetrics()
        self._pipeline: list[tuple[float, float]] = []  # (completion_time, vehicles)

        rng = random.Random(self.config.seed)
        self._arrival_times: dict[ApproachId, list[float]] = {}
        self._arrival_index: dict[ApproachId, int] = {}
        for approach in ApproachId:
            rate = self.config.scenario.hourly_rate_by_approach[approach.value]
            times: list[float] = []
            if rate > 0:
                mean_gap = 3600.0 / rate
                moment = rng.expovariate(1.0 / mean_gap)
                while moment < self.config.scenario.duration_s:
                    times.append(moment)
                    moment += rng.expovariate(1.0 / mean_gap)
            self._arrival_times[approach] = times
            self._arrival_index[approach] = 0

    def start(self) -> None:
        self._reset()

    def close(self) -> None:
        return None

    def __enter__(self) -> MicroAdapter:
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _apply_arrivals(self) -> int:
        arrived_count = 0
        for approach in ApproachId:
            times = self._arrival_times[approach]
            index = self._arrival_index[approach]
            while index < len(times) and times[index] <= self._time_s:
                self._queues[approach] += 1.0
                index += 1
                arrived_count += 1
            self._arrival_index[approach] = index
        return arrived_count

    def _discharge(self) -> float:
        if self._current is None:
            return 0.0
        discharged = 0.0
        capacity = self.config.saturation_flow_veh_per_s
        for approach in SERVED_APPROACHES[self._current]:
            served = min(self._queues[approach], capacity)
            self._queues[approach] -= served
            discharged += served
        if discharged > 0:
            self._pipeline.append((self._time_s + EXIT_TRAVEL_S, discharged))
        return discharged

    def step(self, desired_phase: PhaseId | None) -> Observation:
        self._time_s += 1.0
        departed = self._apply_arrivals()

        stop_events = 0
        if self._clearance_remaining_s > 0:
            self._clearance_remaining_s -= 1.0
            if self._clearance_remaining_s <= 0 and self._clearance_target is not None:
                self._current = self._clearance_target
                self._clearance_target = None
                if self._last_green is not None and self._current != self._last_green:
                    self._switches += 1
                self._last_green = self._current
        elif desired_phase is not None and desired_phase != self._current:
            if self._current is not None:
                # Vehicles still queued on the outgoing phase stop at the switch.
                stop_events += int(sum(self._queues[a] for a in SERVED_APPROACHES[self._current]))
            if self._current is None:
                self._current = desired_phase
                self._last_green = desired_phase
            else:
                self._clearance_remaining_s = self.config.clearance_s
                self._clearance_target = desired_phase
                self._current = None

        self._discharge()

        completed_vehicles = 0.0
        still_in_pipeline: list[tuple[float, float]] = []
        for completion_time, count in self._pipeline:
            if completion_time <= self._time_s:
                completed_vehicles += count
            else:
                still_in_pipeline.append((completion_time, count))
        self._pipeline = still_in_pipeline

        total_queue = sum(self._queues.values())
        self._metrics = SimulationMetrics(
            elapsed_s=self._time_s,
            arrived_vehicles=self._metrics.arrived_vehicles + int(completed_vehicles),
            departed_vehicles=self._metrics.departed_vehicles + departed,
            queue_vehicle_seconds=self._metrics.queue_vehicle_seconds + total_queue,
            max_queue_vehicles=max(self._metrics.max_queue_vehicles, total_queue),
            travel_time_total_s=self._metrics.travel_time_total_s
            + completed_vehicles * EXIT_TRAVEL_S,
            stop_events=self._metrics.stop_events + stop_events,
            phase_switches=self._switches,
            safety_violations=self._metrics.safety_violations,
        )
        return self.observe()

    def observe(self) -> Observation:
        clearance = self._clearance_remaining_s > 0
        return Observation(
            time_s=self._time_s,
            traffic_state=TrafficState(
                queues_vehicles=dict(self._queues),
                saturation_flow_veh_per_s=dict.fromkeys(
                    ApproachId, self.config.saturation_flow_veh_per_s
                ),
            ),
            current_phase=None if clearance else self._current,
            clearance_active=clearance,
            current_phase_name="clearance"
            if clearance
            else (self._current.value if self._current else "none"),
            metrics=self._metrics,
        )
