# CLAUDE.md

## Project Overview

**agent_kit** (Full-Stack Agent Kit) — FastAPI + Next.js AI agent app generated from [Full-Stack AI Agent Template](https://github.com/vstorm-co/full-stack-ai-agent-template), extended with A2UI generative UI, OfficeCLI document tools and Archify diagrams.

**Stack:** FastAPI + Pydantic v2, PostgreSQL (async via asyncpg)
, JWT + API Key auth, PydanticAI, Next.js 15, A2UI v1.0, OfficeCLI, Archify

## Commands

```bash
# Backend
cd backend
uv run uvicorn app.main:app --reload --port 8000
uv run pytest
uv run pytest tests/test_file.py::test_name -v
uv run ruff check . --fix && uv run ruff format .
uv run ty check

# Database migrations
uv run alembic upgrade head
uv run alembic revision --autogenerate -m "Description"

# Frontend
cd frontend
bun dev
bun test
bun run lint

# Docker
docker compose up -d
```

## Documents + generative UI (this kit's additions)

Full map, security model and upgrade notes: `docs/integration.md`.

- `backend/app/services/office/` — OfficeCLI facade (thick domain): `guard.py` refuses anything that
  reaches outside the conversation workspace; never loosen it without adding cases to
  `tests/test_office_guard.py`. Runner never uses a shell and never passes API keys to the child.
- `backend/app/agents/a2ui.py` + `catalogs/office_v1.json` — A2UI negotiation/compile/validate and the
  custom `OfficeDocument` / `Diagram` components. The frontend twin is `frontend/src/components/a2ui/office-catalog.tsx`;
  catalog ids must match (`frontend/src/lib/a2ui-protocol.ts`).
- UI tools return `ToolReturn(return_value=<short text for the model>, metadata={"a2ui": [...]})`;
  `AgentSession` packs that into the tool result as `{"text", "a2ui"}` — don't send A2UI JSON to the model.
- `AI_MODEL=demo` (`make run-demo`) is a scripted model for key-free testing; refused in production.
- officecli binary: `make officecli` (pinned, sha256-verified → `backend/.bin/`). Tests needing it skip without it.
- `backend/app/services/diagram/` — Archify facade (thick domain): runs `node archify.mjs deliver|export-svg`
  without a browser; `spec.py` strips link/remote-brand fields and owns `meta.output`. Tools `diagram_reference`,
  `diagram`, `diagram_source` + A2UI `Diagram` component; adapted skill in `backend/skills/archify/`.
  `make archify` (pinned, sha256-verified → `backend/.bin/archify`, Node 18+). Tests needing it skip without it.
- On/off switches: `OFFICE_TOOLS_ENABLED`, `ARCHIFY_ENABLED`, `A2UI_ENABLED`, `PII_MODE`. Off or not installed →
  tools, prompt section and skills are all hidden (`_hidden_skills` in `assistant.py`).

## Hard Boundaries

Non-obvious rules that are easy to violate and cross-cutting enough to state up front:

- Repositories use `db.flush()` + `db.refresh()`, **never** `db.commit()` — the session auto-commits via `get_db_session`.
- Routes call services only — **never** import or call repositories directly.
- Route handlers return `-> Any`; serialization is handled by `response_model` (avoids double Pydantic validation).
- `datetime.now(UTC)`, never `datetime.utcnow()`.
- `secrets.compare_digest()` for API key comparison, never `==`.

## Detailed Conventions

Path-scoped guidance lives in `.claude/rules/*` and loads automatically when you edit matching files — it is intentionally NOT repeated here:

- `architecture.md` — Routes → Services → Repositories, dependency injection, thin vs. thick domains
- `schemas-models.md` — Pydantic v2 schemas (`*Create`/`*Update`/`*Read`/`*List`), SQLAlchemy models
- `api-conventions.md` — REST structure, status codes, response format, pagination, auth
- `exceptions-security.md` — domain exceptions (`NotFoundError`, etc.), JWT, RBAC
- `code-style.md` — formatting, naming, imports, type hints
- `testing.md` — test structure, fixtures, async patterns
- `frontend.md` — Next.js 15 conventions

Longer-form docs: `docs/architecture.md`, `docs/adding_features.md`, `docs/testing.md`, `docs/patterns.md`.
