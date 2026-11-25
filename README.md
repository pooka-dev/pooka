# pooka

An open-source desktop workspace for turning a Korean notice or a monitored web page into an approved Excel update. Attach an HWP/HWPX notice and a workbook, select the evidence and target cells, and review the proposed changes in the same chat. Approval creates a new representative file. Earlier versions remain available for restoration.

![HWPX evidence, Excel change review and approval in the local chat](frontend/public/document-workflow.gif)

Open **방 작업** in a chat to review documents, schedule a page check, choose a local model or inspect installed CLI agents. The Electron app manages a loopback UI and API. Conversations and settings use SQLite, documents stay in local files, and the app can run the review flow without a model account. Model-assisted runs have an explicit destination and protected documents have an outbound preview. [Desktop quick start](docs/specs/desktop-runtime.md) · [Current capabilities](docs/specs/README.md) · [Known limitations](docs/known-limitations.md) · [Product plan](docs/product-plan.md)

## Open-source foundations

| Upstream project | License | How pooka uses it |
|---|---|---|
| [Vstorm's full-stack-ai-agent-template](https://github.com/vstorm-co/full-stack-ai-agent-template) | MIT | The app was generated with `fastapi-fullstack` 0.2.21. The template provides the FastAPI and PydanticAI backend, Next.js 15 chat, authentication, conversation storage and Docker setup. |
| [A2UI](https://github.com/a2ui-project/a2ui) | Apache-2.0 | The Python SDK validates agent-generated UI and the React renderer displays it. pooka adds `OfficeDocument` and `Diagram` to the catalog and sends button clicks and form submissions back as conversation turns. |
| [OfficeCLI](https://github.com/iOfficeAI/OfficeCLI) | Apache-2.0 | The agent calls the pinned binary through the guarded `office` tool to read, create and edit `.docx`, `.xlsx` and `.pptx` files. OfficeCLI also renders their HTML previews. |
| [kordoc](https://github.com/chrisryugj/kordoc) | MIT | The backend extracts Markdown from attached `.hwp` and `.hwpx` files so the agent can read Korean documents and tables. |
| [Archify](https://github.com/tt-a1i/archify) | Apache-2.0 for the software; see [asset notices](THIRD_PARTY_NOTICES.md#archify--apache-license-20) | The `diagram` tool runs the pinned Node.js package to validate and render 10 diagram types, including architecture, sequence and ERD diagrams. It produces an interactive HTML viewer, an editable spec and, when export succeeds, an SVG that can be embedded in Office files. |
| [assistant-ui](https://github.com/assistant-ui/assistant-ui) and [AG-UI](https://github.com/ag-ui-protocol/ag-ui) | MIT | Render one-turn CLI output in the room workbench and handle run, message and cancellation events. |
| [Electron](https://github.com/electron/electron) | MIT | Runs the local UI, API and system tray and isolates the app session from websites. |
| [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) | MIT | The optional `archify-mcp` extra exposes the local diagram tools to other CLI agents over stdio. |

pooka also integrates with user-installed software. [ego-lite](https://lite.ego.app/) reads the page selected for a room and hands control to the user for login. Runtime Doctor checks the installed [Claude Code](https://code.claude.com/docs/en/setup), [Codex CLI](https://developers.openai.com/codex/cli/) and [Gemini CLI](https://geminicli.com/docs/get-started/installation/) clients. [Supported execution modes](docs/specs/protected-runtime.md)

pooka stores generated files in a workspace for each conversation. In chat,
`show_document` and `diagram` present those files as A2UI cards with previews and
download links. Upstream attribution and redistribution notices are in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

```mermaid
flowchart LR
    U["Chat UI<br/>Next.js + @a2ui/react"] <-- "WebSocket<br/>text · tool results · A2UI · actions" --> S["AgentSession<br/>FastAPI"]
    S --> A["PydanticAI agent"]
    A -- "UI and preview cards" --> G["A2UI SDK<br/>compile + validate"]
    A -- "office(args)" --> O["OfficeService<br/>guard → officecli"]
    A -- "diagram(spec)" --> D["DiagramService<br/>sanitise → archify (Node)"]
    O --> W[("workspace/<br/>{conversation_id}")]
    D --> W
    U -- "preview · download" --> P["Workspace API<br/>via Next.js proxy"] --> W
```

For the architecture, security model and extension points, see the [integration guide](docs/integration.md).

## Try the local demo (no API key)

```bash
cp backend/.env.example backend/.env    # local settings
make officecli                          # pinned OfficeCLI → backend/.bin/
make archify                            # pinned Archify → backend/.bin/ (optional, needs Node 18+)
make kordoc                             # HWP/HWPX attachments (optional, needs Node 20+ and npm)
make install
make db-upgrade
uv run --directory backend pooka user create --email you@example.com --password changeme123 --superuser
make run-demo                           # backend with the scripted demo model
```

In a second terminal, run `cd frontend && bun install && bun dev`, then open
[the local UI](http://127.0.0.1:3000).

Log in, send any message: the demo "model" writes `report.docx` with OfficeCLI, shows it
with a preview, and offers **Make slides** — press it and it builds `deck.pptx` — and
**Show how this works**, which draws an architecture diagram with Archify. For
real work, choose a model and configure its provider key. See [Configuration](#configuration).

Local CLI agents can use the same Archify renderer through the optional
[Archify MCP server](docs/integration.md#local-cli-agents), built with the
[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk).

## What the agent can do

| Tool | |
|---|---|
| `office(args)` | Any OfficeCLI document command — create, view, get/query, add/set/remove, batch, merge, dump, help — sandboxed to the conversation workspace |
| `office_files()` | List workspace files |
| `show_document(file)` | Preview card + download for a .docx / .xlsx / .pptx |
| `show_ui(payload)` | Native UI from an A2UI block (validated; errors go back to the model) |
| `diagram_reference(type)` | Schema, rules and example for one of ten diagram types |
| `diagram(type, spec, name)` | Validate + render a diagram → interactive viewer card in the chat, `<name>.html` + `<name>.svg` in the workspace (errors with JSON paths go back to the model) |
| `diagram_source(name)` | The spec of an earlier diagram, for revisions |
| `load_capability` | On-demand skills: vendored OfficeCLI guides (pitch deck, financial model, dashboard, academic paper, Word forms, docx/xlsx/pptx) and the adapted `archify` diagram guide |
| `ask_user` | Ask clarifying questions mid-run (from the template) |

Office files the user attaches are copied into the workspace so the agent can edit them.
Attach an `.hwp` or `.hwpx` file to ask about its contents or use its tables as
source material for a new Office document. The original remains downloadable.

Feature settings include `OFFICE_TOOLS_ENABLED`, `ARCHIFY_ENABLED`,
`A2UI_ENABLED`, `KORDOC_ENABLED` and `PII_MODE`. The agent's tool list and skill
catalog reflect the available runtimes. See [ENV_VARS.md](ENV_VARS.md).

## Stack

| Component | Technology |
|-----------|-----------|
| **Backend** | FastAPI + Pydantic v2, PydanticAI 2.x (Anthropic · OpenAI · Google · OpenRouter) |
| **Generative UI** | A2UI v1.0 — `a2ui-agent-sdk` / `@a2ui/react` |
| **Documents** | OfficeCLI v1.0.163 (single binary, no Office needed) |
| **Hancom attachments** | kordoc 4.25.14 on Node.js 20+ |
| **Diagrams** | Archify v3.3.0 on Node.js 18+ (renders locally) |
| **Database** | SQLite (async via aiosqlite) |
| **Auth** | JWT + refresh tokens + API keys |
| **Frontend** | Next.js 15 + React 19 + Tailwind v4 |

---

## Prerequisites

| Tool | Version | Install |
|---|---|---|
| **Make** | GNU Make 3.81+ (preinstalled on macOS/Linux) | Windows: install via [chocolatey](https://chocolatey.org/) `choco install make` or use WSL2 |
| **uv** | latest | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| **bun** | 1.x | `curl -fsSL https://bun.sh/install \| bash` (or use `npm` / `pnpm` if you prefer) |

> **Windows users:** the Makefile and shell helpers assume bash. Use **WSL2** or **Git Bash** for the smoothest experience. The native installer can be built with the Windows packaging workflow. Hardware coverage is listed in [Known limitations](docs/known-limitations.md).

---

## Local development

The backend and frontend run on loopback. From the repository root:

```bash
cp backend/.env.example backend/.env
make install
make db-upgrade
make create-admin
make run
```

In another terminal, run `cd frontend && bun install && bun dev` and open
[the local UI](http://127.0.0.1:3000). The mockup is available at
[/prototype](http://127.0.0.1:3000/prototype).

An optional Docker workflow runs the same SQLite-backed API in a local
container. See [local operation](docs/deploy.md) for storage and commands.

## Project Structure

```
backend/app/
├── main.py               # FastAPI app + lifespan
├── api/
│   ├── deps.py           # Annotated DI aliases (DBSession, CurrentUser, *Svc)
│   ├── exception_handlers.py
│   └── routes/v1/        # HTTP endpoints — call services, never repos
├── core/
│   ├── config.py         # pydantic-settings (reads .env)
│   ├── security.py       # JWT, bcrypt, API key verification
│   ├── exceptions.py     # AppException → NotFound / Auth / etc.
│   └── middleware.py
├── db/
│   ├── base.py           # DeclarativeBase + TimestampMixin
│   └── models/           # SQLAlchemy models (Mapped[] type hints)
├── schemas/              # Pydantic v2: *Create / *Update / *Read / *List
├── repositories/         # Data access — db.flush() never commit
├── services/             # Business logic — raises domain exceptions
├── agents/               # AI agent wrappers + tools
└── commands/             # Click CLI commands (auto-discovered by `pooka cmd …`)

frontend/src/
├── app/
│   ├── [locale]/         # next-intl routes (en/pl)
│   │   └── (dashboard)/  # Authenticated app
│   └── api/              # Server-side API proxies (forward auth cookies)
├── components/           # React components (chat, marketing, ui primitives)
├── hooks/                # useAuth, useChat, useConversations, …
├── stores/               # Zustand stores
└── lib/                  # api-client, server-api, utils
```

---

## CLI

After `make install`, use the `pooka` CLI from the backend environment.

```bash
pooka server run --reload          # dev server
pooka db upgrade                   # apply migrations
pooka db migrate -m "message"      # create new migration
pooka user create-admin            # interactive admin creation
```

Run `make help` for a categorized list, or `pooka --help` for full CLI docs.

---

## Configuration

Copy [`backend/.env.example`](backend/.env.example) to `backend/.env`.
New installations use `backend/media/pooka.sqlite3`. Existing installations
reopen their database and conversation files. Set `SQLITE_DB_PATH` to use
another file. [Desktop storage and upgrades](docs/specs/desktop-runtime.md#저장과-통신)

`AI_MODEL=demo` needs no provider key. A provider-backed model uses its
corresponding API key. See [environment variables](ENV_VARS.md).

## Development

The [desktop implementation plan](agent-work/2611-desktop-first/README.md) and
tasks live in [agent-work](agent-work/README.md). Claude Code, Codex and Gemini CLI
share the repository instructions in [AGENTS.md](AGENTS.md).

| Command | What it does |
|---|---|
| `make test` | Run pytest |
| `make lint` | Run ruff check + format check + ty |
| `make format` | Auto-format with ruff |
| `make db-migrate` | Generate a new migration from model changes (interactive) |
| `make db-upgrade` | Apply pending migrations |
| `make db-downgrade` | Roll back one migration |
| `make db-current` | Show current head |
| `make create-admin` | Interactive admin creation |
| `make user-list` | List all users |

---

---

## Frontend

```bash
cd frontend
bun install
bun dev          # http://127.0.0.1:3000
bun run lint
bun run build
```

The frontend talks to the backend through Next.js API route handlers in `src/app/api/*` (server-side proxy that forwards auth cookies to the FastAPI backend), so HTTP traffic never leaves the frontend origin. The one exception is the chat WebSocket: the browser opens it straight against the backend at `NEXT_PUBLIC_WS_URL`, so that origin must be reachable from the browser and the backend port (or a proxy route to it) has to be exposed.

i18n (PL + EN) ships out of the box via `next-intl`. Add a new locale by extending `messages/<lang>.json` and `src/i18n.ts`.

---

## Guides

| Guide | What |
|-------|-------|
| `docs/howto/add-api-endpoint.md` | Add a new REST endpoint |
| `docs/howto/add-agent-tool.md` | Create an agent tool |
| `docs/howto/customize-agent-prompt.md` | Tune system prompts |

---

*Generated with [Full-Stack AI Agent Template](https://github.com/vstorm-co/full-stack-ai-agent-template) v0.2.21.*
