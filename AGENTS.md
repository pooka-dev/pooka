# pooka project instructions

This is the shared project instruction file for Claude Code, Codex, Gemini CLI
and other coding agents. Keep shared guidance here and in the files it links.

## Start work

1. Read the [product goal](docs/product-plan.md#제품-목표) and
   [agent-work/README.md](agent-work/README.md), then check `git status --short`.
2. Read the relevant module and milestone in the [project roadmap](agent-work/roadmap.md),
   then the epic and task that match the user's request. Use the
   [project plan](docs/product-plan.md) to resolve product scope and priorities.
   Reuse an existing task or create one for a new implementation scope. Preserve
   other work in the checkout.
3. When implementation begins, move the task from `pending/` to `progress/` and
   update its frontmatter in the same change. Planning requests stay in `pending/`.
4. Before closing a task, run the relevant checks, arrange an independent review,
   and record the actual behavior, decisions and verification. Follow the shared
   [completion rules](agent-work/README.md#진행과-출고) for `done/` and commit scope.

Use [current specs](docs/specs/README.md) for implemented behavior and the
[desktop epic](agent-work/2611-desktop-first/README.md) for implementation tasks.
Apply only the work authorized in the current request.

## UI/UX design

For a UI/UX design or review request, use the [pooka-ux-plan skill](.claude/skills/pooka-ux-plan/SKILL.md). Start from the [numbered plan index](plans/README.md), update an existing topic at its registered path, or register the next permanent plan number and create `plans/<NNN>-<slug>/README.md`. Keep requested wireframes and interaction decisions with that topic. A design-only request ends with the plan and its open questions.

When implementing a planned interaction, read the linked design and its acceptance scenarios from the `agent-work/` task. Record verified behavior in the current specs after implementation.

For UI changes, use the [pooka design system](plans/design-system/README.md) to choose tokens and components and record the applicable checks. Use the current specs to verify runtime behavior.

## Current runtime

pooka started from Vstorm's full-stack AI agent template. The
current entry points are a loopback Next.js UI and a loopback FastAPI API. The
backend uses Pydantic v2, PydanticAI, SQLAlchemy/SQLite and JWT authentication. A2UI renders
tool results in chat. OfficeCLI handles Office documents, kordoc reads HWP/HWPX
attachments, and Archify renders diagrams. [Runtime integration](docs/integration.md)

Ordinary chat uses the installed Claude Code or Codex account and a release-selected model. Use the effort levels, permission modes and request types each CLI reports, with the CLI's automatic permission mode as the default, and fail closed on values or clients the CLI does not report. Pseudonymize everything sent to a CLI, including follow-up input and answers to agent requests. See [ADR 0002](docs/adr/0002-subscription-cli-chat.md). The product ships as a local desktop app. SQLite and the app data directory
are the storage boundary. Electron manages the loopback services and the tray.
Read [desktop behavior](docs/specs/desktop-runtime.md), [document review](docs/specs/document-review.md) and [protected execution](docs/specs/protected-runtime.md) before changing those routes.

## Commands

From the repository root, use `make run` for the backend or `make run-demo` for
the key-free scripted model. Use `make lint` and `make test` to check the backend.
For focused checks, run `uv run --directory backend pytest tests/<file>.py`.
Use `make db-upgrade` for migrations. Set `SQLITE_DB_PATH` to a disposable file
when testing storage changes.

In `frontend/`, use `bun dev`, `bun run lint`, `bun run type-check`, and
`bun run test:run`. An existing npm install can run the same checks with `npm run`.
Use `make officecli`, `make archify`, and `make kordoc` to install the pinned
document runtimes for local testing. Tests that require OfficeCLI or Archify
skip when those runtimes are unavailable.

## Backend conventions

- Routes call services. Services own domain logic and raise domain exceptions
  such as `NotFoundError` and `AlreadyExistsError`.
- Repositories use `db.flush()` and refresh generated values when needed.
  Transaction commits belong to the session boundary.
- Use separate request and response schemas. For existing routes with a FastAPI
  `response_model`, follow the established `-> Any` handler annotation.
- Use `datetime.now(UTC)` for UTC timestamps and `secrets.compare_digest()` for
  API key comparisons.
- CLI commands live in `backend/app/commands/` and are auto-discovered by the
  launcher in `backend/cli/`.

Read the existing path-specific guides when the task touches the corresponding
code. The same guides apply in all clients.

| Scope | Guide |
|---|---|
| Python backend layers and dependency injection | [Architecture](.claude/rules/architecture.md) |
| HTTP and WebSocket routes | [API conventions](.claude/rules/api-conventions.md) |
| Schemas and ORM models | [Schemas and models](.claude/rules/schemas-models.md) |
| Domain errors, auth and services | [Exceptions and security](.claude/rules/exceptions-security.md) |
| Python formatting and typing | [Code style](.claude/rules/code-style.md) |
| Backend tests | [Testing](.claude/rules/testing.md) |
| Next.js and frontend UI | [Frontend](.claude/rules/frontend.md) |

See [Adding Features](docs/adding_features.md) and [Code Patterns](docs/patterns.md)
for implementation examples.

## Document and UI contracts

- Keep OfficeCLI scoped to the conversation workspace. Changes to
  `backend/app/services/office/guard.py` that broaden input handling require
  coverage in `backend/tests/test_office_guard.py`. Child processes use fixed
  executable calls and receive a restricted environment.
- Keep the catalog IDs and component schemas in `backend/app/agents/catalogs/`
  aligned with `frontend/src/lib/a2ui-protocol.ts` and the frontend catalog.
  Put model-facing text in `ToolReturn.return_value` and A2UI in metadata.
  `AgentSession` saves and streams the UI payload separately from model context.
- Archify uses `deliver` and `export-svg` in `backend/app/services/diagram/`.
  The service owns the output path and strips external source and link fields.
- kordoc runs through the upload service and a bounded Node runner. Keep format
  detection and extraction limited to HWP/HWPX and preserve an owner's original
  download. The extracted Markdown uses the attachment context path.
- Restrict the key-free `AI_MODEL=demo` to local and development environments.
  Keep tool and skill availability aligned with `OFFICE_TOOLS_ENABLED`,
  `ARCHIFY_ENABLED` and `A2UI_ENABLED`. `KORDOC_ENABLED` controls Hancom
  extraction, while `PII_MODE` controls the optional model-bound masking.

## Desktop changes

- Keep the runtime and its data on the user's device. The project has no
  hosted service or remotely controlled device mode.
- Bind bundled servers to loopback and authenticate app requests. Keep the app
  screen and websites in separate permission boundaries.
- Keep original files, browser sessions and the PII token map on the device in
  desktop mode. Treat local PII detection and local chat inference as separate
  features. Review what each tool can send outside the device before restoring
  original values or enabling a web action.
- User-enabled external model providers and web sources are outbound
  integrations. See the [desktop epic](agent-work/2611-desktop-first/README.md).
