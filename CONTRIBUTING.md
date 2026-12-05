# Contributing to pooka

## Development setup

From the repository root:

```bash
cp backend/.env.example backend/.env
make install
make db-upgrade
make create-admin
make run
```

Start the UI in a second terminal with `cd frontend && bun install && bun dev`.
See the [local operation guide](docs/deploy.md) for storage and container commands.

## Code style

- **Python:** ruff (`uv run ruff check . --fix && uv run ruff format .`). Line length 120.
- **Type hints:** modern syntax (`str | None`, `list[X]`, `dict[str, Any]`). Use `Annotated[T, Depends(...)]` for DI in route signatures.
- **TypeScript:** strict mode, no `any` unless typed external API. ESLint + Prettier (run `bun run lint`).
- **Imports:** stdlib → third-party → local, separated by blank lines. Use `TYPE_CHECKING` block to break circular refs.
- **Datetime:** `datetime.now(UTC)` not `datetime.utcnow()`.
- **Comparisons:** `secrets.compare_digest()` for tokens/keys (constant-time).

## Testing

```bash
cd backend
uv run pytest                              # all backend tests
uv run pytest tests/test_file.py::test -v  # single test
uv run pytest -k "name_substring" -v       # by name pattern
uv run pytest --cov=app                    # with coverage
```

```bash
cd frontend
bun run test:run          # vitest
bunx tsc --noEmit         # type-check without emit
```

## Architecture rules

- **Routes** never import repositories directly. Always go through a service.
- **Services** raise domain exceptions (`NotFoundError`, `AlreadyExistsError`) — never return `None` for "not found".
- **Repositories** use `db.flush()` + `db.refresh()`, NEVER `db.commit()` (session auto-commits in `get_db_session`).
- **Pydantic schemas:** separate `*Create`, `*Update`, `*Read`, `*List` per operation.
- **Migrations:** one Alembic revision per logical change; never edit a merged migration.

See `docs/architecture.md` for the full layered architecture rules.

## Pre-commit

Configured via `.pre-commit-config.yaml`. Install once:

```bash
uv run pre-commit install
```

Will run ruff + (frontend lint if present) on every commit. Bypass with `--no-verify` only when fixing a hook bug.

## Pull-request checklist

- [ ] `uv run ruff check . && uv run ruff format --check .` clean
- [ ] `cd frontend && bunx tsc --noEmit` clean
- [ ] Tests added for new code paths; `uv run pytest` green
- [ ] If schema changed: alembic migration committed (`uv run alembic revision --autogenerate -m "..."`)
- [ ] Updated `ENV_VARS.md` if new env vars added
- [ ] PR targets `develop` and keeps every section of `.github/pull_request_template.md`
- [ ] CI runs only by manual dispatch for now: record local `make lint`, `make test` and frontend `lint`/`type-check`/`test:run` results under `## Verification`
- [ ] Commit subjects and the PR title follow Conventional Commits (release notes group commits by type)
