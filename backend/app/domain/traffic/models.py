"""Domain types for the Stage A one-intersection signal optimisation problem.

The model deliberately describes a single four-arm junction with two
non-conflicting through phases. That is small enough that every QUBO/Ising
claim can be checked against exhaustive enumeration, while still carrying the
safety ingredients (clearance, legal phases, conflicting movements) that the
simulation layer will need later.
"""

from __future__ import annotations

import math
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, field_validator, model_validator


class ApproachId(StrEnum):
    N = "N"
    E = "E"
    S = "S"
    W = "W"


class PhaseId(StrEnum):
    NS_THROUGH = "ns_through"
    EW_THROUGH = "ew_through"


class PhaseDefinition(BaseModel):
    """A legal signal phase and the approaches that receive green in it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    phase_id: PhaseId
    serves: frozenset[ApproachId]
    description: str = ""

    @field_validator("serves")
    @classmethod
    def _must_serve_an_approach(cls, value: frozenset[ApproachId]) -> frozenset[ApproachId]:
        if not value:
            raise ValueError("a legal phase must serve at least one approach")
        return value


class SignalNetwork(BaseModel):
    """Static geometry, legal phases and signal timing limits.

    ``clearance_s`` is the enforced transition interval. It is the greater of
    the vehicle clearance (yellow + all-red) and pedestrian clearance, so a
    phase switch can never truncate either requirement.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    network_id: str
    approaches: frozenset[ApproachId]
    phases: tuple[PhaseDefinition, ...]
    conflicting_approach_pairs: tuple[tuple[ApproachId, ApproachId], ...]
    yellow_s: float = 3.0
    all_red_s: float = 2.0
    pedestrian_clearance_s: float = 5.0
    min_green_s: float = 10.0
    max_green_s: float = 20.0
    green_choices_s: tuple[float, ...] = (10.0, 20.0)
    window_s: float = 60.0

    @property
    def clearance_s(self) -> float:
        return max(self.yellow_s + self.all_red_s, self.pedestrian_clearance_s)

    @field_validator(
        "yellow_s",
        "all_red_s",
        "pedestrian_clearance_s",
        "min_green_s",
        "max_green_s",
        "window_s",
    )
    @classmethod
    def _finite_positive(cls, value: float) -> float:
        if not math.isfinite(value) or value <= 0.0:
            raise ValueError("timing values must be finite and strictly positive")
        return value

    @field_validator("green_choices_s")
    @classmethod
    def _finite_green_choices(cls, value: tuple[float, ...]) -> tuple[float, ...]:
        if not value:
            raise ValueError("at least one discrete green choice is required")
        for green in value:
            if not math.isfinite(green) or green <= 0.0:
                raise ValueError("green choices must be finite and strictly positive")
        if len(set(value)) != len(value):
            raise ValueError("green choices must be unique")
        return value

    @model_validator(mode="after")
    def _validate_network_definition(self) -> Self:
        if not self.approaches:
            raise ValueError("a network must define at least one approach")

        phase_ids = [phase.phase_id for phase in self.phases]
        if len(set(phase_ids)) != len(phase_ids):
            raise ValueError("phase identifiers must be unique")

        served: set[ApproachId] = set()
        for phase in self.phases:
            if not phase.serves.issubset(self.approaches):
                raise ValueError(f"phase {phase.phase_id} serves an unknown approach")
            served.update(phase.serves)
            for first, second in self.conflicting_approach_pairs:
                if {first, second}.issubset(phase.serves):
                    raise ValueError(
                        f"phase {phase.phase_id} gives simultaneous green to conflicting "
                        f"movements {first} and {second}"
                    )

        if served != set(self.approaches):
            raise ValueError("every approach must be served by at least one legal phase")

        for first, second in self.conflicting_approach_pairs:
            if first == second:
                raise ValueError("a conflict pair must contain two distinct approaches")
            if first not in self.approaches or second not in self.approaches:
                raise ValueError("a conflict pair references an unknown approach")

        if self.min_green_s > self.max_green_s:
            raise ValueError("minimum green must not exceed maximum green")

        for green in self.green_choices_s:
            if not self.min_green_s <= green <= self.max_green_s:
                raise ValueError(
                    f"green choice {green}s is outside [{self.min_green_s}, {self.max_green_s}]"
                )

        if self.window_s < self.max_green_s + self.clearance_s:
            raise ValueError("the decision window must fit maximum green plus clearance")

        return self


class TrafficState(BaseModel):
    """Observed approach queues and saturation flows at one decision epoch.

    Queues are vehicle counts; saturation flows are vehicles per second per
    approach. Keeping the state explicit makes every cost calculation auditable
    and stops later solvers from inventing hidden traffic inputs.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    queues_vehicles: dict[ApproachId, float]
    saturation_flow_veh_per_s: dict[ApproachId, float]

    @field_validator("queues_vehicles")
    @classmethod
    def _valid_queues(cls, value: dict[ApproachId, float]) -> dict[ApproachId, float]:
        if not value:
            raise ValueError("at least one approach queue is required")
        for approach, queue in value.items():
            if not math.isfinite(queue) or queue < 0.0:
                raise ValueError(f"queue for {approach} must be finite and non-negative")
        return value

    @field_validator("saturation_flow_veh_per_s")
    @classmethod
    def _valid_flows(cls, value: dict[ApproachId, float]) -> dict[ApproachId, float]:
        if not value:
            raise ValueError("at least one saturation flow is required")
        for approach, flow in value.items():
            if not math.isfinite(flow) or flow <= 0.0:
                raise ValueError(f"saturation flow for {approach} must be finite and positive")
        return value

    @model_validator(mode="after")
    def _matching_approaches(self) -> Self:
        if set(self.queues_vehicles) != set(self.saturation_flow_veh_per_s):
            raise ValueError("queues and saturation flows must cover the same approaches")
        return self


class CandidatePlan(BaseModel):
    """One discrete legal action: a phase and a green duration in seconds."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    plan_id: str
    phase_id: PhaseId
    green_s: float

    @field_validator("plan_id")
    @classmethod
    def _non_empty_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("plan_id must not be empty")
        return cleaned

    @field_validator("green_s")
    @classmethod
    def _positive_green(cls, value: float) -> float:
        if not math.isfinite(value) or value <= 0.0:
            raise ValueError("green duration must be finite and strictly positive")
        return value


class SignalControllerState(BaseModel):
    """What the controller knows about the signal right before a decision.

    ``clearance_completed=False`` means yellow/all-red/pedestrian clearance is
    still running; no green command may be applied until it finishes.
    ``elapsed_green_s`` counts continuous green already spent in
    ``previous_phase``, which bounds how much extra green may be added.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    previous_phase: PhaseId | None = None
    clearance_completed: bool = True
    elapsed_green_s: float = 0.0

    @field_validator("elapsed_green_s")
    @classmethod
    def _non_negative_elapsed(cls, value: float) -> float:
        if not math.isfinite(value) or value < 0.0:
            raise ValueError("elapsed green must be finite and non-negative")
        return value
