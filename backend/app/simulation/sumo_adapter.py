"""SUMO/TraCI adapter with a safety gate in front of every phase command."""

from __future__ import annotations

import contextlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from app.domain.traffic.models import PhaseId, TrafficState
from app.simulation.base import Observation, SimulationMetrics
from app.simulation.discovery import SumoUnavailableError, require_sumo_binary, sumo_home

if TYPE_CHECKING:
    import traci

INCOMING_EDGES: dict[PhaseId, tuple[str, ...]] = {
    PhaseId.NS_THROUGH: ("fromN", "fromS"),
    PhaseId.EW_THROUGH: ("fromE", "fromW"),
}
EDGE_TO_APPROACH = {"fromN": "N", "fromS": "S", "fromE": "E", "fromW": "W"}


def classify_phase_name(name: str) -> tuple[str, PhaseId | None]:
    """Map a SUMO phase name to ('green', phase), ('clearance', None) or ('unknown', None)."""
    if name == "NS":
        return "green", PhaseId.NS_THROUGH
    if name == "EW":
        return "green", PhaseId.EW_THROUGH
    if "yellow" in name or "all_red" in name:
        return "clearance", None
    return "unknown", None


def clearance_start_index(phase_names: list[str], target: PhaseId) -> int | None:
    """Index of the yellow phase that begins the clearance chain into `target`."""
    target_name = "NS" if target == PhaseId.NS_THROUGH else "EW"
    if target_name not in phase_names:
        return None
    index = (phase_names.index(target_name) - 1) % len(phase_names)
    start = index
    while classify_phase_name(phase_names[index])[0] == "clearance":
        start = index
        index = (index - 1) % len(phase_names)
    return start


@dataclass(frozen=True)
class SumoConfig:
    net_path: Path
    route_path: Path
    seed: int = 42
    duration_s: int = 900
    tls_id: str = "J"
    saturation_flow_veh_per_s: float = 0.5
    green_hold_s: int = 3600


class SumoAdapter:
    """TraCI session whose signal writes only ever start legal clearance chains.

    The gate rules, evaluated before each step:

    - desired green already showing: extend its remaining duration;
    - yellow/all-red showing: never interrupt clearance, just wait;
    - other green showing: switch to the yellow phase that starts the
      clearance chain into the desired green (SUMO then runs yellow and
      all-red automatically before the target green appears).
    """

    def __init__(self, config: SumoConfig) -> None:
        self.config = config
        self._traci: traci.module | None = None
        self._phase_names: list[str] = []
        self._metrics = SimulationMetrics()
        self._queues: dict[str, float] = dict.fromkeys(EDGE_TO_APPROACH.values(), 0.0)
        self._moving_vehicle_ids: set[str] = set()
        self._last_green: PhaseId | None = None
        self._holding_phase: PhaseId | None = None

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        try:
            import traci
        except ImportError as error:
            raise SumoUnavailableError(
                'traci is not installed; run `pip install -e ".[sumo]"` in backend/.'
            ) from error

        if self._traci is not None:
            raise RuntimeError("SumoAdapter is already started")

        binary = require_sumo_binary()
        home = sumo_home()
        if home is not None:
            os.environ.setdefault("SUMO_HOME", str(home))

        command = [
            str(binary),
            "-n",
            str(self.config.net_path),
            "-r",
            str(self.config.route_path),
            "--end",
            str(self.config.duration_s),
            "--seed",
            str(self.config.seed),
            "--no-step-log",
        ]
        traci.start(command)
        self._traci = traci

        logics = traci.trafficlight.getAllProgramLogics(self.config.tls_id)
        if not logics:
            raise RuntimeError(f"no traffic-light program found for {self.config.tls_id!r}")
        self._phase_names = [phase.name for phase in logics[0].phases]
        self._metrics = SimulationMetrics()
        self._queues = dict.fromkeys(EDGE_TO_APPROACH.values(), 0.0)
        self._moving_vehicle_ids = set()
        self._last_green = None
        self._holding_phase = None

    def close(self) -> None:
        if self._traci is not None:
            with contextlib.suppress(Exception):
                self._traci.close()
            self._traci = None

    def __enter__(self) -> SumoAdapter:
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- internals ---------------------------------------------------------
    def _require_started(self) -> traci.module:
        if self._traci is None:
            raise RuntimeError("SumoAdapter.start() must be called first")
        return self._traci

    def _current_phase_name(self) -> str:
        traci = self._require_started()
        return str(traci.trafficlight.getPhaseName(self.config.tls_id))

    def _apply_gate(self, desired: PhaseId | None) -> None:
        traci = self._require_started()
        if desired is None:
            return

        current_name = self._current_phase_name()
        kind, current_green = classify_phase_name(current_name)

        if kind == "clearance":
            return
        if kind == "unknown":
            self._metrics = self._metrics.model_copy(
                update={"safety_violations": self._metrics.safety_violations + 1}
            )
            return
        if current_green == desired:
            if self._holding_phase != desired:
                traci.trafficlight.setPhaseDuration(self.config.tls_id, self.config.green_hold_s)
                self._holding_phase = desired
            return

        # Other green is showing: begin the legal clearance chain.
        start_index = clearance_start_index(self._phase_names, desired)
        if start_index is None:
            self._metrics = self._metrics.model_copy(
                update={"safety_violations": self._metrics.safety_violations + 1}
            )
            return
        traci.trafficlight.setPhase(self.config.tls_id, start_index)
        self._holding_phase = None

    def _read_queues(self) -> dict[str, float]:
        traci = self._require_started()
        queues: dict[str, float] = {}
        for edge_id, approach in EDGE_TO_APPROACH.items():
            try:
                queues[approach] = float(traci.edge.getLastStepHaltingNumber(edge_id))
            except Exception:
                queues[approach] = 0.0
        return queues

    def _update_metrics(self, time_s: float) -> None:
        traci = self._require_started()
        arrived = int(traci.simulation.getArrivedNumber())
        departed = int(traci.simulation.getDepartedNumber())

        travel_time_sum = 0.0
        try:
            for vehicle_id in traci.simulation.getArrivedIDList():
                try:
                    travel_time_sum += float(traci.vehicle.getTravelTime(vehicle_id))
                except Exception:
                    continue
        except Exception:
            travel_time_sum = 0.0

        total_halting = sum(self._queues.values())
        stops = 0
        now_moving: set[str] = set()
        for vehicle_id in traci.vehicle.getIDList():
            try:
                speed = float(traci.vehicle.getSpeed(vehicle_id))
            except Exception:
                continue
            if speed < 0.1:
                if vehicle_id in self._moving_vehicle_ids:
                    stops += 1
            else:
                now_moving.add(vehicle_id)
        self._moving_vehicle_ids = now_moving

        phase_name = self._current_phase_name()
        _, green = classify_phase_name(phase_name)
        switches = self._metrics.phase_switches
        if green is not None and self._last_green is not None and green != self._last_green:
            switches += 1
        if green is not None:
            self._last_green = green

        elapsed = self._metrics.elapsed_s
        dt = time_s - elapsed if elapsed > 0 else 1.0
        self._metrics = SimulationMetrics(
            elapsed_s=time_s,
            arrived_vehicles=self._metrics.arrived_vehicles + arrived,
            departed_vehicles=self._metrics.departed_vehicles + departed,
            queue_vehicle_seconds=self._metrics.queue_vehicle_seconds + total_halting * dt,
            max_queue_vehicles=max(self._metrics.max_queue_vehicles, total_halting),
            travel_time_total_s=self._metrics.travel_time_total_s + travel_time_sum,
            stop_events=self._metrics.stop_events + stops,
            phase_switches=switches,
            safety_violations=self._metrics.safety_violations,
        )

    # -- adapter protocol ----------------------------------------------------
    def observe(self) -> Observation:
        traci = self._require_started()
        phase_name = self._current_phase_name()
        kind, green = classify_phase_name(phase_name)
        traffic_state = TrafficState(
            queues_vehicles=dict(self._queues),
            saturation_flow_veh_per_s=dict.fromkeys(
                EDGE_TO_APPROACH.values(), self.config.saturation_flow_veh_per_s
            ),
        )
        return Observation(
            time_s=float(traci.simulation.getTime()),
            traffic_state=traffic_state,
            current_phase=green,
            clearance_active=kind == "clearance",
            current_phase_name=phase_name,
            metrics=self._metrics,
        )

    def step(self, desired_phase: PhaseId | None) -> Observation:
        traci = self._require_started()
        self._apply_gate(desired_phase)
        traci.simulationStep()
        self._queues = self._read_queues()
        time_s = float(traci.simulation.getTime())
        self._update_metrics(time_s)
        return self.observe()
