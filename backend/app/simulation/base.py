"""Shared simulation observation/metric types and the adapter protocol.

Metric definitions (identical for SUMO and the micro fallback, step dt = 1 s):

- `arrived_vehicles`: vehicles that completed their route (SUMO arrived).
- `departed_vehicles`: vehicles inserted into the network so far.
- `queue_vehicle_seconds`: integral of total halting vehicles over time.
- `mean_queue_vehicles`: queue_vehicle_seconds / elapsed seconds.
- `max_queue_vehicles`: largest one-step total halting count.
- `mean_travel_time_s`: mean SUMO travel time over arrived vehicles.
- `stop_events`: moving -> halting transitions observed per vehicle.
- `phase_switches`: green-phase changes applied/observed.
- `safety_violations`: illegal transition attempts refused by the safety gate.
  The target for every run is exactly zero.
"""

from __future__ import annotations

import math
from typing import Protocol

from pydantic import BaseModel, ConfigDict, field_validator

from app.domain.traffic.models import PhaseId, TrafficState


class SimulationMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    elapsed_s: float = 0.0
    arrived_vehicles: int = 0
    departed_vehicles: int = 0
    queue_vehicle_seconds: float = 0.0
    max_queue_vehicles: float = 0.0
    travel_time_total_s: float = 0.0
    stop_events: int = 0
    phase_switches: int = 0
    safety_violations: int = 0

    @property
    def mean_queue_vehicles(self) -> float:
        if self.elapsed_s <= 0.0:
            return 0.0
        return self.queue_vehicle_seconds / self.elapsed_s

    @property
    def mean_travel_time_s(self) -> float | None:
        if self.arrived_vehicles <= 0:
            return None
        return self.travel_time_total_s / self.arrived_vehicles

    @field_validator(
        "elapsed_s",
        "queue_vehicle_seconds",
        "max_queue_vehicles",
        "travel_time_total_s",
    )
    @classmethod
    def _finite_non_negative(cls, value: float) -> float:
        if not math.isfinite(value) or value < 0.0:
            raise ValueError("metric values must be finite and non-negative")
        return value

    @field_validator(
        "arrived_vehicles",
        "departed_vehicles",
        "stop_events",
        "phase_switches",
        "safety_violations",
    )
    @classmethod
    def _non_negative_counts(cls, value: int) -> int:
        if value < 0:
            raise ValueError("metric counts must be non-negative")
        return value


class Observation(BaseModel):
    """One-second simulator snapshot handed to controllers."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    time_s: float
    traffic_state: TrafficState
    # Green phase currently displayed; None during yellow/all-red.
    current_phase: PhaseId | None
    clearance_active: bool
    current_phase_name: str
    metrics: SimulationMetrics

    @field_validator("time_s")
    @classmethod
    def _valid_time(cls, value: float) -> float:
        if not math.isfinite(value) or value < 0.0:
            raise ValueError("time_s must be finite and non-negative")
        return value


class SimulationAdapter(Protocol):
    """Minimal surface the rolling-horizon runner needs."""

    def start(self) -> None:
        """Start (or reset) the simulation."""
        ...

    def close(self) -> None:
        """Stop the simulation and release resources."""
        ...

    def observe(self) -> Observation:
        """Current state without advancing time."""
        ...

    def step(self, desired_phase: PhaseId | None) -> Observation:
        """Apply the safety-gated desired phase, advance 1 s, observe."""
        ...

    def __enter__(self) -> SimulationAdapter: ...

    def __exit__(self, *exc: object) -> None: ...
