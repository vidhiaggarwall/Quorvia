"""Application settings loaded from QUORVIA_-prefixed environment variables."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal, Self
from urllib.parse import urlparse

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "test", "production"]

_LOG_LEVELS = frozenset({"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"})


class Settings(BaseSettings):
    """Runtime configuration.

    Values come from process environment variables first, then `.env` files in
    the current directory and its parent. That parent lookup keeps the repo-root
    `.env` working when the API is started from `backend/`.
    """

    model_config = SettingsConfigDict(
        env_prefix="QUORVIA_",
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "Quorvia API"
    version: str = "0.1.0"
    environment: Environment = "development"
    debug: bool = False
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # None means "decide from environment": enabled outside production.
    docs_enabled: bool | None = None

    @field_validator("app_name", "version")
    @classmethod
    def _require_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("must not be empty")
        return cleaned

    @field_validator("log_level")
    @classmethod
    def _normalise_log_level(cls, value: str) -> str:
        level = value.strip().upper()
        if level not in _LOG_LEVELS:
            allowed = ", ".join(sorted(_LOG_LEVELS))
            raise ValueError(f"unknown log level; expected one of: {allowed}")
        return level

    @property
    def cors_origin_list(self) -> list[str]:
        """Return de-duplicated origins in the form expected by CORSMiddleware."""
        origins: list[str] = []
        for raw_origin in self.cors_origins.split(","):
            origin = raw_origin.strip().rstrip("/")
            if origin and origin not in origins:
                origins.append(origin)
        return origins

    @property
    def docs_url_enabled(self) -> bool:
        if self.docs_enabled is not None:
            return self.docs_enabled
        return self.environment != "production"

    @model_validator(mode="after")
    def _validate_security_posture(self) -> Self:
        origins = self.cors_origin_list
        if not origins:
            raise ValueError("QUORVIA_CORS_ORIGINS must contain at least one concrete origin")

        for origin in origins:
            if "*" in origin:
                raise ValueError("wildcard CORS origins are not allowed")
            parsed = urlparse(origin)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.username is not None
                or parsed.password is not None
                or parsed.path not in {"", "/"}
                or parsed.query
                or parsed.fragment
            ):
                raise ValueError(f"invalid CORS origin: {origin!r}")

        if self.environment == "production" and self.debug:
            raise ValueError("QUORVIA_DEBUG must be false when environment is production")

        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
