"""Locating a usable SUMO installation without hard-coding one machine.

Discovery order: `SUMO_HOME` environment variable, `PATH` (`sumo`/`netconvert`
on Windows use the `.exe` names), then the pinned `eclipse-sumo` pip package
(extra `backend[sumo]`) which bundles the binaries under its `sumo` package.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
from pathlib import Path


class SumoUnavailableError(RuntimeError):
    """Raised when no SUMO binary can be found; message tells the user the fix."""


def _binary_name(stem: str) -> str:
    return f"{stem}.exe" if os.name == "nt" else stem


def find_binary(stem: str) -> Path | None:
    """Find `sumo` or `netconvert` following the discovery order above."""
    sumo_home = os.environ.get("SUMO_HOME")
    if sumo_home:
        candidate = Path(sumo_home) / "bin" / _binary_name(stem)
        if candidate.is_file():
            return candidate

    on_path = shutil.which(_binary_name(stem)) or shutil.which(stem)
    if on_path:
        return Path(on_path)

    spec = importlib.util.find_spec("sumo")
    if spec is not None and spec.submodule_search_locations is not None:
        for root in spec.submodule_search_locations:
            candidate = Path(root) / "bin" / _binary_name(stem)
            if candidate.is_file():
                return candidate
    return None


def find_sumo_binary() -> Path | None:
    return find_binary("sumo")


def find_netconvert_binary() -> Path | None:
    return find_binary("netconvert")


def sumo_home() -> Path | None:
    binary = find_sumo_binary()
    if binary is None:
        return None
    # <home>/bin/sumo(.exe) -> <home>
    return binary.parent.parent


def require_sumo_binary() -> Path:
    binary = find_sumo_binary()
    if binary is not None:
        return binary
    raise SumoUnavailableError(
        "SUMO binary not found. Install the pinned stack with "
        '`pip install -e ".[sumo]"` (provides eclipse-sumo 1.29.0), or install '
        "SUMO 1.29.x yourself and set SUMO_HOME / add it to PATH."
    )
