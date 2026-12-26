"""Liveness endpoint.

This only proves the API process is responding. Dependency readiness checks
(database, worker) arrive with those components in later phases.
"""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.core.config import Settings
from app.schemas.health import HealthResponse

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse, summary="Process liveness")
def read_health(request: Request) -> HealthResponse:
    settings: Settings = request.app.state.settings
    return HealthResponse(
        service=settings.app_name,
        version=settings.version,
        environment=settings.environment,
    )
