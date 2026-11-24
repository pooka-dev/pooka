# AGENTS.md

This file provides guidance for AI coding agents (Codex, Copilot, Cursor, Zed, OpenCode).

## Project Overview

**agent_kit** (Full-Stack Agent Kit) — FastAPI + Next.js AI agent app generated from [Full-Stack AI Agent Template](https://github.com/vstorm-co/full-stack-ai-agent-template), extended with A2UI generative UI and OfficeCLI document tools.

**Stack:** FastAPI + Pydantic v2, PostgreSQL
, JWT + API Key auth
, pydantic_ai (all), Next.js 15, A2UI v1.0, OfficeCLI

## Commands

```bash
# Run server
cd backend && uv run uvicorn app.main:app --reload

# Tests & lint
pytest
ruff check . --fix && ruff format .

# Migrations
uv run alembic upgrade head
uv run alembic revision --autogenerate -m "Description"
```

## Project Structure

```
backend/app/
├── api/routes/v1/    # Endpoints
├── services/         # Business logic
├── repositories/     # Data access
├── schemas/          # Pydantic models
├── db/models/        # DB models
├── agents/           # AI agents
└── commands/         # CLI commands
```

## Documents + generative UI (this kit's additions)

Full map, security model and upgrade notes: `docs/integration.md`.

- `backend/app/services/office/` — OfficeCLI facade (thick domain): `guard.py` refuses anything that
  reaches outside the conversation workspace; never loosen it without adding cases to
  `tests/test_office_guard.py`. Runner never uses a shell and never passes API keys to the child.
- `backend/app/agents/a2ui.py` + `catalogs/office_v1.json` — A2UI negotiation/compile/validate and the
  custom `OfficeDocument` component. The frontend twin is `frontend/src/components/a2ui/office-catalog.tsx`;
  catalog ids must match (`frontend/src/lib/a2ui-protocol.ts`).
- UI tools return `ToolReturn(return_value=<short text for the model>, metadata={"a2ui": [...]})`;
  `AgentSession` packs that into the tool result as `{"text", "a2ui"}` — don't send A2UI JSON to the model.
- `AI_MODEL=demo` (`make run-demo`) is a scripted model for key-free testing; refused in production.
- officecli binary: `make officecli` (pinned, sha256-verified → `backend/.bin/`). Tests needing it skip without it.

## Key Conventions

- `db.flush()` in repositories, not `commit()`
- Services raise `NotFoundError`, `AlreadyExistsError`
- Separate `Create`, `Update`, `Response` schemas
- Commands auto-discovered from `app/commands/`

## More Info

- `docs/architecture.md` - Architecture details
- `docs/adding_features.md` - How to add features
- `docs/testing.md` - Testing guide
- `docs/patterns.md` - Code patterns
