# Quorvia

**Hybrid quantum-classical traffic signal optimisation — research platform.**

Quorvia models a small road network, simulates traffic demand, proposes safe
signal-control plans, and compares classical controllers with a QAOA-based
hybrid approach on identical scenarios. It is a simulation research prototype:
it is **not** connected to live traffic infrastructure and makes **no** claim of
quantum advantage.

> The source research blueprint in [`docs/PROJECT.md`](docs/PROJECT.md) uses the
> working title *QuantumRoute*. Quorvia is the product/project name used in
> code, UI and current documentation.

## Status

Phases 1-5 of 10 are complete: repository foundation, backend/frontend
scaffolds, the Stage A mathematical model with verified QUBO/Ising mapping and
exact evaluator, classical solver baselines (fixed-time, actuated,
max-pressure-style, exact-small, simulated annealing) behind one shared
contract, real SUMO/TraCI simulation with a safety-gated signal adapter and
seeded demand scenarios, and a QAOA solver on the pinned Qiskit stack with
full run metadata. Experiment runner, API/DB, product UI and production
hardening land in later phases.

See:

- [`docs/IMPLEMENTATION.md`](docs/IMPLEMENTATION.md) — phase plan, acceptance
  criteria, status, commit messages.
- [`docs/CONTEXT.md`](docs/CONTEXT.md) — shared agent context, pinned versions,
  decisions and open research items.
- [`docs/architecture.md`](docs/architecture.md) — system boundaries and current
  vs planned components.
- [`docs/CHANGES.md`](docs/CHANGES.md) — prompt/response/change ledger.
- [`AGENTS.md`](AGENTS.md) — rules for contributors/agents.

## Repository layout

```text
backend/            FastAPI + Pydantic backend (Python 3.11+)
frontend/           React 19 + TypeScript + Vite + Tailwind v4 UI
docs/               Blueprint, phase plan, context, architecture, change log
docker-compose.yml  Local dev outline: PostgreSQL + API container
.github/workflows/  CI quality gates
```

Future phases add `simulation/` (SUMO assets) and `experiments/` (protocol
configs, scripts, generated reports).

## Quick start (local development)

Prerequisites: Python 3.11–3.14, Node 22.12+ (24 recommended), npm. Docker is
optional through Phase 2. On Windows PowerShell use `npm.cmd` (`npm.ps1` is
blocked by execution policy).

### Both servers together (recommended)

From the repository root:

```powershell
npm.cmd install        # once, creates the small root lockfile
npm.cmd run dev
```

This starts Uvicorn on `127.0.0.1:8000` and Vite on `localhost:5173` in one
session, with `[backend]` / `[frontend]` prefixed logs, a port-in-use check,
health confirmation and clean shutdown on Ctrl+C or if either process exits.
Open `http://localhost:5173`; `/api` is proxied to the backend automatically.

Optional overrides: `BACKEND_PORT`, `FRONTEND_PORT`, `QUORVIA_PYTHON` (explicit
Python interpreter). If `BACKEND_PORT` is changed, the Vite proxy follows it via
`QUORVIA_BACKEND_URL`.

### Backend on its own

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Health check: `http://127.0.0.1:8000/api/v1/health`
(interactive docs at `/docs` outside production). Copy `.env.example` to `.env`
at the repository root to change settings.

Quality gates:

```powershell
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy app tests
.\.venv\Scripts\python.exe -m pytest
```

### Frontend

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

Dev server: `http://localhost:5173` (proxies `/api` to the backend on port
8000). Quality gates:

```powershell
npm.cmd run format:check
npm.cmd run lint
npm.cmd run typecheck
npm.cmd test
npm.cmd run build
```

### Docker outline

```powershell
Copy-Item .env.example .env   # then edit the password
docker compose up --build api
```

`docker-compose.yml` currently provides the dev PostgreSQL service and API
container; the worker, frontend serving and production profiles arrive in
Phases 7–9.

## Research integrity

Every metric displayed or reported will come from persisted simulator runs with
recorded seeds, scenario versions and software versions. QAOA may or may not
outperform classical baselines; both outcomes are reportable. Safety rules are
enforced by an independent feasibility validator and simulator adapter, not by
objective penalties alone.
