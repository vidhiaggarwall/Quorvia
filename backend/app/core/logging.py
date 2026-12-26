"""Minimal logging setup for the Phase 1 skeleton.

Structured JSON logs, request-scoped context and experiment tracing are planned
for Phase 9; until then keep this predictable and easy to read locally.
"""

from __future__ import annotations

import logging

_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
_DATE_FORMAT = "%Y-%m-%dT%H:%M:%S%z"


def configure_logging(level: str) -> None:
    """Set the root level and attach one stream handler if none exist yet.

    We avoid ``force=True`` so test runners and Uvicorn keep control of their
    own handlers.
    """
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    root = logging.getLogger()
    root.setLevel(numeric_level)

    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT))
        root.addHandler(handler)
