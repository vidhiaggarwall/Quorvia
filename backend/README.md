# Quorvia backend

FastAPI service for Quorvia. Phase 1 provides the application factory,
environment-validated settings, request context middleware and the liveness
endpoint.

## Run locally

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

`GET http://127.0.0.1:8000/api/v1/health` returns service status and version.
Settings use the `QUORVIA_` environment prefix; see the repository root
`.env.example`. Documentation endpoints are disabled by default in production.

## Checks

```powershell
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy app tests
.\.venv\Scripts\python.exe -m pytest
```
