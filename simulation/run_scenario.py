"""Run one reproducible rolling-horizon scenario and write a JSON summary.

Examples (from the repository root, backend venv active):

    python simulation/run_scenario.py --scenario medium-v1 --solver fixed_time --seed 42
    python simulation/run_scenario.py --scenario peak-v1 --solver exact_small --backend micro

SUMO runs write routes/output under `simulation/outputs/` (gitignored).
The micro backend is a deterministic test model, never SUMO evidence.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.domain.optimisation.fixtures import one_junction_network, stage_a_candidate_plans  # noqa: E402
from app.simulation.assets import build_network, generate_routes, get_scenario  # noqa: E402
from app.simulation.micro import MicroAdapter, MicroConfig  # noqa: E402
from app.simulation.runner import run_rolling_horizon  # noqa: E402
from app.simulation.sumo_adapter import SumoAdapter, SumoConfig  # noqa: E402
from app.solvers import build_default_solvers  # noqa: E402

ASSETS_DIR = ROOT / "simulation" / "assets" / "one_junction"
OUTPUTS_DIR = ROOT / "simulation" / "outputs"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", default="medium-v1")
    parser.add_argument("--solver", default="fixed_time")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--duration", type=float, default=600.0)
    parser.add_argument("--backend", choices=["sumo", "micro"], default="sumo")
    parser.add_argument("--output", type=Path, default=None)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    scenario = get_scenario(args.scenario)
    solvers = build_default_solvers()
    if args.solver not in solvers:
        raise SystemExit(f"unknown solver {args.solver!r}; choices: {sorted(solvers)}")
    solver = solvers[args.solver]

    routes_path = OUTPUTS_DIR / f"{args.scenario}-seed{args.seed}.rou.xml"
    generate_routes(scenario, args.seed, routes_path)

    if args.backend == "sumo":
        net_path = ASSETS_DIR / "one_junction.net.xml"
        if not net_path.is_file():
            net_path = build_network(ASSETS_DIR).net_path
        adapter: object = SumoAdapter(
            SumoConfig(
                net_path=net_path,
                route_path=routes_path,
                seed=args.seed,
                duration_s=int(args.duration) + 60,
            )
        )
    else:
        adapter = MicroAdapter(MicroConfig(scenario=scenario, seed=args.seed))

    result = run_rolling_horizon(
        adapter,  # type: ignore[arg-type]
        solver,
        one_junction_network(),
        stage_a_candidate_plans(),
        seed=args.seed,
        duration_s=args.duration,
    )
    payload = result.model_dump(mode="json")
    payload["backend"] = args.backend
    payload["scenario"] = args.scenario

    output_path = args.output or (OUTPUTS_DIR / f"{args.scenario}-{args.solver}-seed{args.seed}.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    metrics = result.metrics
    print(
        f"backend={args.backend} scenario={args.scenario} solver={args.solver} seed={args.seed} "
        f"arrived={metrics.arrived_vehicles} departed={metrics.departed_vehicles} "
        f"queue_veh_s={metrics.queue_vehicle_seconds:.1f} switches={metrics.phase_switches} "
        f"safety_violations={metrics.safety_violations} epochs={len(result.epochs)}"
    )
    print(f"wrote {output_path}")


if __name__ == "__main__":
    main()
