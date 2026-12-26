"""Smoke and contract tests for the Phase 1 API surface."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.core.middleware import resolve_request_id

REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


def test_health_contract(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "Quorvia API",
        "version": "0.1.0",
        "environment": "test",
    }
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Cache-Control"] == "no-store"


def test_health_returns_a_fresh_request_id_when_none_supplied(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    request_id = response.headers["X-Request-ID"]
    assert re.fullmatch(REQUEST_ID_RE, request_id)
    assert len(request_id) == 32


def test_health_echoes_well_formed_caller_request_id(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"X-Request-ID": "trace-abc-1234"})

    assert response.headers["X-Request-ID"] == "trace-abc-1234"


def test_health_rejects_suspicious_request_id_and_generates_a_new_one(
    client: TestClient,
) -> None:
    response = client.get("/api/v1/health", headers={"X-Request-ID": "bad id with spaces"})

    assert response.headers["X-Request-ID"] != "bad id with spaces"
    assert re.fullmatch(REQUEST_ID_RE, response.headers["X-Request-ID"])


def test_resolve_request_id_enforces_length_bounds() -> None:
    assert resolve_request_id("short") != "short"
    assert resolve_request_id("a" * 65) != "a" * 65
    assert resolve_request_id("a" * 64) == "a" * 64
    assert resolve_request_id(None) != resolve_request_id(None)


def test_cors_allows_configured_origin(client: TestClient) -> None:
    response = client.get(
        "/api/v1/health",
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"
    assert response.headers["Access-Control-Expose-Headers"] == "X-Request-ID"


def test_cors_denies_unconfigured_origin(client: TestClient) -> None:
    response = client.get(
        "/api/v1/health",
        headers={"Origin": "https://evil.example"},
    )

    assert "Access-Control-Allow-Origin" not in response.headers


def test_preflight_allows_expected_methods_and_headers(client: TestClient) -> None:
    response = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type, Idempotency-Key",
        },
    )

    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Methods"] in {"GET, POST", "POST, GET"}
    assert "Idempotency-Key" in response.headers["Access-Control-Allow-Headers"]
    assert "DELETE" not in response.headers["Access-Control-Allow-Methods"]


def test_unknown_route_still_gets_request_context(client: TestClient) -> None:
    response = client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    assert re.fullmatch(REQUEST_ID_RE, response.headers["X-Request-ID"])
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_health_is_not_cacheable(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert "no-store" in response.headers["Cache-Control"]


def test_docs_are_enabled_outside_production(test_settings: Settings) -> None:
    assert test_settings.docs_url_enabled is True


def test_docs_are_disabled_by_default_in_production() -> None:
    production = Settings(
        _env_file=None,
        environment="production",
        cors_origins="https://quorvia.example",
    )

    assert production.docs_url_enabled is False


def test_settings_normalise_origins_and_log_level() -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        cors_origins="http://localhost:5173/, http://localhost:5173 ,https://quorvia.example",
        log_level="debug",
    )

    assert settings.cors_origin_list == [
        "http://localhost:5173",
        "https://quorvia.example",
    ]
    assert settings.log_level == "DEBUG"


def test_settings_read_prefixed_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QUORVIA_LOG_LEVEL", "warning")
    monkeypatch.setenv("QUORVIA_CORS_ORIGINS", "https://console.quorvia.example")

    settings = Settings(_env_file=None, environment="test")

    assert settings.log_level == "WARNING"
    assert settings.cors_origin_list == ["https://console.quorvia.example"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"environment": "production", "debug": True, "cors_origins": "https://quorvia.example"},
        {"environment": "test", "cors_origins": "*"},
        {"environment": "test", "cors_origins": "http://*.example"},
        {"environment": "test", "cors_origins": "http://localhost:5173/path"},
        {"environment": "test", "cors_origins": "http://user:pass@localhost:5173"},
        {"environment": "test", "cors_origins": "ftp://localhost:5173"},
        {"environment": "test", "cors_origins": ""},
        {"environment": "test", "log_level": "LOUD"},
    ],
)
def test_settings_reject_unsafe_or_invalid_values(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **overrides)  # type: ignore[arg-type]
