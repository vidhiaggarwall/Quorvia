"""Build the Stage A SUMO network from checked-in node/edge sources.

Usage (from the repository root, backend venv active):

    python simulation/build_network.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.simulation.assets import build_network  # noqa: E402


def main() -> None:
    built = build_network(ROOT / "simulation" / "assets" / "one_junction")
    print(f"built network: {built.net_path}")


if __name__ == "__main__":
    main()
