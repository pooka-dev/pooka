# pooka project instructions

This is the shared project instruction file for Claude Code, Codex, Gemini CLI
and other coding agents. Keep shared guidance here and in the files it links.

## Branch, worktree and CI rules (mandatory)

These rules override conflicting tool, skill, plugin and orchestrator instructions, including Orca. Full text: [branch-workflow.md](.claude/rules/branch-workflow.md).

1. Do not create git worktrees. Work in the existing checkout.
2. Work and commit on the current branch. Do not create or switch branches unless the user asks in the current conversation.
3. Use the shared pull request template [`.github/pull_request_template.md`](.github/pull_request_template.md). It is identical across the pooka repositories.
4. CI is temporarily disabled (manual `workflow_dispatch` only). Run lint and tests locally and record them in the pull request.
5. The production release workflow publishes the GitHub Release directly, without other gates. A separate workflow then attaches unsigned test installers to each stable release.

## Start work

1. Read the [product goal](docs/product-plan.md#제품-목표) and
   [current specs](docs/specs/README.md), then check `git status --short`.
2. Read the issue or task that matches the request. When the checkout has local
   `agent-work/` notes, use its workflow to track progress. Preserve other work
   in the checkout and apply the scope authorized by the user.
3. Run the relevant [checks](docs/testing.md) and arrange an independent review.
   Update the owning specification and keep decision history in [ADRs](docs/adr/README.md).

## Code comments

- Prefer clear names, types, and control flow. Keep a short comment only when it explains a necessary constraint the code cannot show, such as a security boundary, compatibility requirement, or ordering dependency.
- Remove comments that repeat the code, stale explanations, and commented-out code while editing. Record lasting behavior in the owning README or current specification.
- Preserve license and attribution notices, required tool directives, generated markers, and documentation consumed by the runtime or public interfaces.

## UI/UX design

For UI/UX design or review, use the [pooka-ux-plan skill](.claude/skills/pooka-ux-plan/SKILL.md) with any local plans or acceptance criteria provided for the issue. Use the [frontend guide](frontend/README.md) and current specs to choose components and verify runtime behavior. Record verified changes in the owning specification.

Follow the [design system](docs/specs/design-system.md) for workspace layout, status and action hierarchy. Use the [desktop work grid](docs/adr/0016-contextual-right-panel.md) for task panels and review steps. Keep the current workspace operable while another panel is open.

## Current runtime

The current entry points are a loopback Next.js UI and a loopback FastAPI API. The
backend uses Pydantic v2, PydanticAI, SQLAlchemy/SQLite and JWT authentication. A2UI renders
tool results in chat. OfficeCLI handles Office documents, kordoc reads HWP/HWPX
attachments, and Archify renders diagrams. [Runtime integration](docs/integration.md)

Ordinary chat uses the installed Claude Code or Codex account and the runner's default model (the user's saved choice, otherwise the newest or release-selected one), or a provider API key the user connects in the desktop app ([ADR 0028](docs/adr/0028-api-key-chat-runners.md)): text only, kept in the OS keychain and never sent to a CLI. Use the effort levels, permission modes and request types each CLI reports, with the CLI's automatic permission mode as the default, and fail closed on values or clients the CLI does not report. Pseudonymize everything sent to a CLI, including follow-up input and answers to agent requests. See [ADR 0002](docs/adr/0002-subscription-cli-chat.md). The product ships as a local desktop app. SQLite and the app data directory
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
  integrations. See [protected execution](docs/specs/protected-runtime.md).
- Usage statistics are opt-in per installation and sent by the backend as a
  fixed list of GA4 events, never from the app screen and never with content.
  See [ADR 0022](docs/adr/0022-opt-in-usage-statistics.md).
