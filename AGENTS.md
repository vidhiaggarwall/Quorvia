# Quorvia — Agent Rules

Read this before changing anything in the repository.

## Required reading order

1. `docs/PROJECT.md` — the research/engineering blueprint (source of truth for
   scope, math expectations, experiment protocol and honesty rules).
2. `docs/IMPLEMENTATION.md` — phase plan, current status and acceptance
   criteria. Work only on the next uncompleted phase unless the user says
   otherwise.
3. `docs/CONTEXT.md` — current implementation snapshot, pinned versions,
   environment pitfalls, decisions and open items.
4. `docs/CHANGES.md` — ledger of prompts, responses, files and changes.

## Non-negotiable rules

- **Never run git write commands** (no add/commit/push/tag/reset/checkout).
  At the end of each phase, provide a commit message for the human.
- Never invent benchmark results, tune scenarios to favour QAOA, or claim
  quantum advantage / real-time city deployment. Simulation research prototype
  only.
- Never change the mathematical objective or constraints without updating the
  math specification and tests.
- Keep QUBO/QAOA, SUMO, traffic domain logic, classical solvers, API and UI
  separated. The UI must never call Qiskit or SUMO directly.
- Every solver result passes the same independent feasibility validator before
  any simulator applies it. Penalty terms are not safety guarantees.
- Every random experiment accepts and records a seed. Classical and quantum
  runs use identical scenario inputs, warm-up, horizon and metric definitions.
- Pin exact tested dependency versions. Verify Qiskit/Aer/qiskit-algorithms
  compatibility in a clean environment before adopting; document exact versions.
- Do not silently swallow exceptions. Missing optional tools (e.g. SUMO) must
  fail with actionable errors or tests must skip with an explicit reason.
- Never commit `.env`, secrets, generated SUMO outputs, results or private
  data. Commit only `.env.example` templates.
- Add or update tests for every functional change. Run formatter, linter, type
  checker and relevant tests before calling a phase complete.
- Prefer small, reviewable, well-structured changes. Do not delete or overwrite
  user work without checking it first.
- Keep code clean and readable. Write comments that explain reasoning or
  invariants in a natural human voice; no decorative comment banners, no
  restating obvious code, no AI filler.
- Update `docs/IMPLEMENTATION.md` (status/checkboxes), `docs/CONTEXT.md`
  (snapshot/decisions/handoff) and append a full entry to `docs/CHANGES.md`
  (user prompt, assistant response summary, files changed and what changed,
  verification commands/results) at the end of every phase.

## Local environment notes

- Windows PowerShell host: use `npm.cmd` (npm.ps1 is blocked).
- Use the backend virtualenv interpreter (`backend\.venv\Scripts\python.exe`)
  rather than bare `python`.
- Frontend: Vite + React 19 + TypeScript 6 + Tailwind CSS v4. Backend: FastAPI +
  Pydantic v2, Ruff, mypy strict, pytest.

## Definition of a finished phase

- All acceptance criteria in `docs/IMPLEMENTATION.md` for the phase are met.
- Format, lint, type-check, tests and build pass (where applicable).
- Docs are updated, changes logged, and a suggested commit message is given.
