# pooka

Privacy-Oriented Orchestration for Knowledge Agents

**Bring your agent. Own your workflow.**<br>
An open-source, local-first AI workspace.

**AI는 자유롭게, 업무는 나의 방식대로.**<br>
내 컴퓨터에서 시작하는 오픈소스 AI 업무 공간.

Chat using the Claude Code or Codex account on your computer. When a supplier changes a delivery date, use its HWP/HWPX notice or a monitored web page as evidence for an update to your Excel tracker. In the same room, choose the passage and cells, preview the excerpt if you use an external model, and decide whether to approve the update. You can restore an earlier workbook version there.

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
| [assistant-ui](https://github.com/assistant-ui/assistant-ui) and [AG-UI](https://github.com/ag-ui-protocol/ag-ui) | MIT | Render streamed CLI output in the chat room and handle run, message and cancellation events. |
| [Electron](https://github.com/electron/electron) | MIT | Runs the local UI, API and system tray and isolates the app session from websites. |
| [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) | MIT | The optional `archify-mcp` extra exposes the local diagram tools to other CLI agents over stdio. |

Runtime Doctor checks the installed Claude Code and Codex clients and their login state. The chat composer offers one model per CLI and low, medium (default), or high effort. ego-lite handles monitored pages and login handoff. [Claude Code setup](https://code.claude.com/docs/en/setup) · [Codex setup](https://developers.openai.com/codex/cli/) · [Supported execution modes](docs/specs/protected-runtime.md)

pooka stores generated files in a workspace for each conversation. In chat,
`show_document` and `diagram` present those files as A2UI cards with previews and
download links. Upstream attribution and redistribution notices are in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

```mermaid
flowchart LR
    U["Room chat · Next.js"] --> G["Local PII check · FastAPI"]
    G --> C["Claude Code or Codex · user account"]
    C --> R["Restore text locally"]
    R --> U
    U --> D["Document workbench · review and approve"]
    D --> W[("SQLite and conversation files")]
```

## Start a chat

Install Claude Code or Codex on this computer and sign in with your subscription. Open pooka, choose the CLI and effort in chat, enter your message and confirm the external send. The supported chat models are Claude Opus 5.5 and GPT-6.2 Astra. Use **방 작업** for HWP and Excel files. [Desktop quick start](docs/specs/desktop-runtime.md) · [Local development](#local-development)

Local CLI agents can use the same Archify renderer through the optional
[Archify MCP server](docs/integration.md#local-cli-agents), built with the
[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk).

## Document tools and scripted agent demo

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
| **Backend** | FastAPI + Pydantic v2, installed CLI adapters and PydanticAI document demo |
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

The backend and frontend run on loopback. Follow
[local operation](docs/deploy.md#start-from-source) for the setup steps, data
paths and the optional Docker workflow. In short, `make run` starts the API on
port 8000 and `cd frontend && bun dev` starts the [local UI](http://127.0.0.1:3000).
The mockup is available at [/prototype](http://127.0.0.1:3000/prototype).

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
├── agents/               # Demo PydanticAI agent + tools (AI_MODEL=demo)
└── commands/             # Click CLI commands (auto-discovered by `pooka cmd …`)

frontend/src/
├── app/
│   ├── [locale]/         # next-intl routes (en)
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

Desktop chat uses the CLI account. The optional `AI_MODEL=demo` WebSocket is available to local development tools. See [environment variables](ENV_VARS.md).

## Development

The [project roadmap](agent-work/roadmap.md),
[desktop implementation plan](agent-work/2611-desktop-first/README.md), and
tasks live in [agent-work](agent-work/README.md). Claude Code, Codex and Gemini CLI
share the repository instructions in [AGENTS.md](AGENTS.md).

Start a UI/UX design or continue a review in [plans/](plans/README.md).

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

See the [commands reference](docs/commands.md) for every Make target and CLI command.

---

## Frontend

```bash
cd frontend
bun install
bun dev          # http://127.0.0.1:3000
bun run lint
bun run build
```

The frontend talks to the backend through Next.js API route handlers in `src/app/api/*` (server-side proxy that forwards auth cookies to the FastAPI backend), so HTTP traffic never leaves the frontend origin. The one exception is the demo agent WebSocket (`/api/v1/ws/agent`, `AI_MODEL=demo` only). The browser opens it against the backend at `NEXT_PUBLIC_WS_URL`, which defaults to `ws://127.0.0.1:8000`, the `make run` port. The desktop app passes the API's loopback port to the window instead.

i18n ships with English only (`messages/en.json`) via `next-intl`. Add a locale by adding `messages/<lang>.json` and extending `locales` in `src/i18n.ts`.

### Design system and component gallery

Start the frontend with `bun dev` or `npm run dev`, then open the [component gallery](http://127.0.0.1:3000/dev/components). The development gallery uses synthetic data and runs without a backend or login.

See the [design system](plans/design-system/README.md) for the shared UI rules, [font sizes and letter spacing](plans/design-system/README.md#글자-크기와-자간), and the [gallery walkthrough](plans/design-system/README.md#컴포넌트-갤러리).

---

## Guides

| Guide | What |
|-------|-------|
| [Architecture](docs/architecture.md) | Layers and directory layout |
| [Permissions](docs/permissions.md) | Auth dependencies and endpoint access |
| [Add an API endpoint](docs/howto/add-api-endpoint.md) | Add a new REST endpoint |
| [Add an agent tool](docs/howto/add-agent-tool.md) | Create a tool for the demo agent |
| [Customize the agent prompt](docs/howto/customize-agent-prompt.md) | Tune system prompts |

---

*Generated with [Full-Stack AI Agent Template](https://github.com/vstorm-co/full-stack-ai-agent-template) v0.2.21.*
