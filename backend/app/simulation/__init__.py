"""Simulation layer: SUMO/TraCI adapter, micro fallback and rolling horizon."""

from app.simulation.assets import SCENARIOS, DemandScenario, get_scenario
from app.simulation.base import Observation, SimulationAdapter, SimulationMetrics
from app.simulation.discovery import SumoUnavailableError, find_sumo_binary
from app.simulation.micro import MicroAdapter, MicroConfig
from app.simulation.runner import EpochRecord, RollingHorizonResult, run_rolling_horizon
from app.simulation.sumo_adapter import SumoAdapter, SumoConfig

__all__ = [
    "SCENARIOS",
    "DemandScenario",
    "EpochRecord",
    "MicroAdapter",
    "MicroConfig",
    "Observation",
    "RollingHorizonResult",
    "SimulationAdapter",
    "SimulationMetrics",
    "SumoAdapter",
    "SumoConfig",
    "SumoUnavailableError",
    "find_sumo_binary",
    "get_scenario",
    "run_rolling_horizon",
]
