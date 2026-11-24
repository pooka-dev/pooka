# Full-Stack Agent Kit

A full-stack AI agent template that **answers with native UI, real Office files and checked diagrams**.

It stitches together four open-source projects:

- **[full-stack-ai-agent-template](https://github.com/vstorm-co/full-stack-ai-agent-template)** (MIT) — FastAPI + PydanticAI backend, Next.js 15 chat frontend, auth, conversations, Docker.
- **[A2UI](https://github.com/a2ui-project/a2ui)** (Apache-2.0) — the agent composes cards, forms and buttons that render natively in the chat; button presses come back to the agent as the next turn.
- **[OfficeCLI](https://github.com/iOfficeAI/OfficeCLI)** (Apache-2.0) — the agent creates and edits .docx / .xlsx / .pptx in a per-conversation workspace, and the chat shows a live preview with a download button.
- **[Archify](https://github.com/tt-a1i/archify)** (Apache-2.0) — the agent draws validated architecture, workflow, sequence, dataflow, state, ERD, class, tree, timeline and waterfall diagrams: an interactive viewer in the chat plus an SVG it can drop into documents.

```mermaid
flowchart LR
    U["Chat UI<br/>Next.js + @a2ui/react"] <-- "WebSocket<br/>text · tool results · A2UI · actions" --> S["AgentSession<br/>FastAPI"]
    S --> A["PydanticAI agent"]
    A -- "show_ui / show_document" --> G["A2UI SDK<br/>compile + validate"]
    A -- "office(args)" --> O["OfficeService<br/>guard → officecli"]
    A -- "diagram(spec)" --> D["DiagramService<br/>sanitise → archify (Node)"]
    O --> W[("workspace/<br/>{conversation_id}")]
    D --> W
    U -- "preview · download" --> W
```

**Architecture, security model and extension guide: [docs/integration.md](docs/integration.md).**

## Try it in two minutes (no API key)

```bash
cp backend/.env.example backend/.env    # local defaults (DB password "postgres")
make officecli                          # pinned OfficeCLI → backend/.bin/
make archify                            # pinned Archify → backend/.bin/ (optional, needs Node 18+)
make install
docker compose -f docker-compose.dev.yml up -d db && make db-upgrade
uv run --directory backend agent_kit user create --email you@example.com --password changeme123 --superuser
make run-demo                           # backend with the scripted demo model
cd frontend && bun install && bun dev   # http://localhost:3000
```

Log in, send any message: the demo "model" writes `report.docx` with OfficeCLI, shows it
with a preview, and offers **Make slides** — press it and it builds `deck.pptx` — and
**Show how this works**, which draws an architecture diagram with Archify. Then set
`AI_MODEL` (e.g. `anthropic/claude-opus-5-5`) and its API key in `backend/.env` for real work.
With Docker (`make dev`), put `AI_MODEL=demo` in `backend/.env` instead — the image ships its own officecli, Node.js and Archify.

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

Every capability has an on/off switch — `OFFICE_TOOLS_ENABLED`, `ARCHIFY_ENABLED`,
`A2UI_ENABLED`, `PII_MODE` (see [ENV_VARS.md](ENV_VARS.md)). A switched-off or
uninstalled capability disappears from the tool list, the prompt and the skill catalog.

## Stack

| Component | Technology |
|-----------|-----------|
| **Backend** | FastAPI + Pydantic v2, PydanticAI 2.x (Anthropic · OpenAI · Google · OpenRouter) |
| **Generative UI** | A2UI v1.0 — `a2ui-agent-sdk` / `@a2ui/react` |
| **Documents** | OfficeCLI v1.0.163 (single binary, no Office needed) |
| **Diagrams** | Archify v3.3.0 on Node.js 18+ (no browser needed on the server) |
| **Database** | PostgreSQL (async via asyncpg) |
| **Auth** | JWT + refresh tokens + API keys |
| **Frontend** | Next.js 15 + React 19 + Tailwind v4 |

Licenses and attributions: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

---

## Prerequisites

| Tool | Version | Install |
|---|---|---|
| **Docker** | Desktop / Engine 24+ | <https://docs.docker.com/get-docker/> |
| **Make** | GNU Make 3.81+ (preinstalled on macOS/Linux) | Windows: install via [chocolatey](https://chocolatey.org/) `choco install make` or use WSL2 |
| **uv** | latest | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| **bun** | 1.x | `curl -fsSL https://bun.sh/install \| bash` (or use `npm` / `pnpm` if you prefer) |

> **Windows users:** the Makefile and shell helpers assume bash. Use **WSL2** or **Git Bash** for the smoothest experience. The Docker workflow below works identically on macOS, Linux, and WSL2.

---

## Quick Start (Local Dev)

### First time

```bash
make bootstrap       # = make dev + make seed
```

That's the only command you need on a fresh clone. After this, day-to-day is just `make dev`.

### Subsequent runs

```bash
make dev
```

`make dev` is **idempotent** — re-run it any time. It will:

1. Build the backend Docker image (cached after first run)
2. Start services via `docker-compose.dev.yml` (with hot-reload bind mounts)
3. Poll Postgres until it accepts connections (`pg_isready` — no fixed sleeps)
4. Apply pending Alembic migrations (no-op if already at head)

It does **not** re-seed the admin user — that lives in `make seed` and is run once. This way `make dev` stays cheap to re-run after every code/config change.

**Then access:**

- API: <http://localhost:8000>
- Docs: <http://localhost:8000/docs>
- Admin: <http://localhost:8000/admin> — `admin@example.com` / `admin123` after `make seed`
- Frontend: <http://localhost:3000> — start with `make dev-frontend` (Docker) or `cd frontend && bun install && bun dev` (local)

### Day-to-day commands

```bash
make dev           # bootstrap or restart (idempotent, no admin re-seed)
make seed          # one-shot admin creation (no-op if admin already exists)
make dev-down      # stop everything
make dev-logs      # tail logs (Ctrl-C to exit)
make dev-rebuild   # force-rebuild backend image (after pyproject.toml change)
make dev-frontend  # start the Next.js container
```

If you prefer running the backend on the host (not in Docker) — useful for breakpoints / IDE debugging:

```bash
make install       # uv sync + pre-commit install
docker compose -f docker-compose.dev.yml up -d db
make db-upgrade    # apply migrations
make run           # run uvicorn locally with --reload
```

---

## Environments

| `make` target | Compose file | Use case |
|---|---|---|
| `make dev` | `docker-compose.dev.yml` | Local development with hot-reload + bind-mounted source. |
| `make stage` | `docker-compose.yml` | Production-like build, no bind mounts, runs on localhost. Good for sanity-checking before deploy. |
| `make prod` | `docker-compose.prod.yml` | Production. Requires `backend/.env` (copy from `backend/.env.example`, fill real secrets) and an external Nginx using `nginx/nginx.conf`. |

Each env has matching `-down`, `-logs`, `-rebuild` siblings (e.g. `make stage-down`).

---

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
└── commands/             # Click CLI commands (auto-discovered by `agent_kit cmd …`)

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

The generated project ships a Click CLI exposed as `agent_kit` (after `make install`):

```bash
agent_kit server run --reload          # dev server
agent_kit db upgrade                   # apply migrations
agent_kit db migrate -m "message"      # create new migration
agent_kit user create-admin            # interactive admin creation
```

Run `make help` for a categorized list, or `agent_kit --help` for full CLI docs.

---

## Configuration

All backend config lives in `backend/.env` (committed for dev defaults). Key variables:

```bash
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_USER=postgres
POSTGRES_PASSWORD=postgres
POSTGRES_DB=agent_kit

# OpenAI — required for chat + embeddings
OPENAI_API_KEY=sk-…
ANTHROPIC_API_KEY=sk-ant-…
GOOGLE_API_KEY=…
```

See `backend/.env.example` for the full list with comments.

For production, **never** commit secrets — `backend/.env` is gitignored. Fill it with real values on the server (or inject them via your platform's secret manager: Doppler, AWS Secrets Manager, GitHub Actions secrets, etc.). The same `backend/.env` is used for dev and prod — there is no separate `.env.prod`.

---

## Development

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
bun dev          # http://localhost:3000
bun run lint
bun run build
```

The frontend talks to the backend through Next.js API route handlers in `src/app/api/*` (server-side proxy that forwards auth cookies to the FastAPI backend), so HTTP traffic never leaves the frontend origin. The one exception is the chat WebSocket: the browser opens it straight against the backend at `NEXT_PUBLIC_WS_URL`, so that origin must be reachable from the browser and the backend port (or a proxy route to it) has to be exposed.

i18n (PL + EN) ships out of the box via `next-intl`. Add a new locale by extending `messages/<lang>.json` and `src/i18n.ts`.

---

## Deployment

### Frontend → Vercel

```bash
cd frontend && npx vercel --prod
```

Set in the Vercel dashboard:

- `BACKEND_URL` = `https://api.your-domain.com` (server-side only)
- `NEXT_PUBLIC_API_URL` = `https://api.your-domain.com`
- `NEXT_PUBLIC_WS_URL` = `wss://api.your-domain.com`
- `NEXT_PUBLIC_SITE_URL` = `https://your-domain.com`

`NEXT_PUBLIC_*` values are inlined into the browser bundle at build time, so
changing one needs a redeploy, and each must be an address the **browser** can
reach.

### Backend → your server

```bash
# 1. SSH to the box, clone the repo
# 2. cp backend/.env.example backend/.env, fill in real secrets
# 3. Configure nginx using nginx/nginx.conf as reference
# 4. Bring up the stack:
make prod

# Day-to-day:
make prod-logs
make prod-down
```

Migrations run automatically on `make prod`. For a fresh deploy on a new host, the same `make prod` is the bootstrap command.

---

## Guides

| Guide | What |
|-------|-------|
| `docs/howto/add-api-endpoint.md` | Add a new REST endpoint |
| `docs/howto/add-agent-tool.md` | Create an agent tool |
| `docs/howto/customize-agent-prompt.md` | Tune system prompts |

---

*Generated with [Full-Stack AI Agent Template](https://github.com/vstorm-co/full-stack-ai-agent-template) v0.2.21.*
