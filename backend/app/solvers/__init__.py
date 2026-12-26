"""Classical solver baselines behind one shared result contract."""

from app.solvers.actuated import ActuatedConfig, ActuatedSolver
from app.solvers.base import ObjectiveBreakdown, Solver, SolverProblem, SolverResult
from app.solvers.exact_small import ExactSmallConfig, ExactSmallSolver
from app.solvers.fixed_time import FixedTimeConfig, FixedTimeSolver
from app.solvers.max_pressure import MaxPressureConfig, MaxPressureStyleSolver
from app.solvers.qaoa import QaoaConfig, QaoaSolver
from app.solvers.qubo_heuristic import SimulatedAnnealingConfig, SimulatedAnnealingSolver

SOLVER_IDS = (
    "fixed_time",
    "actuated",
    "max_pressure_style",
    "exact_small",
    "simulated_annealing",
    "qaoa",
)


def build_default_solvers() -> dict[str, Solver]:
    """Fresh solver instances with documented default configurations."""
    return {
        "fixed_time": FixedTimeSolver(),
        "actuated": ActuatedSolver(),
        "max_pressure_style": MaxPressureStyleSolver(),
        "exact_small": ExactSmallSolver(),
        "simulated_annealing": SimulatedAnnealingSolver(),
        "qaoa": QaoaSolver(),
    }


__all__ = [
    "SOLVER_IDS",
    "ActuatedConfig",
    "ActuatedSolver",
    "ExactSmallConfig",
    "ExactSmallSolver",
    "FixedTimeConfig",
    "FixedTimeSolver",
    "MaxPressureConfig",
    "MaxPressureStyleSolver",
    "ObjectiveBreakdown",
    "QaoaConfig",
    "QaoaSolver",
    "SimulatedAnnealingConfig",
    "SimulatedAnnealingSolver",
    "Solver",
    "SolverProblem",
    "SolverResult",
    "build_default_solvers",
]
