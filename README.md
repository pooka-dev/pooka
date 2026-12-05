# pooka

Privacy-Oriented Orchestration for Knowledge Agents

**Bring your agent. Own your workflow.**<br>
An open-source, local-first AI workspace.

**AI는 자유롭게, 업무는 나의 방식대로.**<br>
내 컴퓨터에서 시작하는 오픈소스 AI 업무 공간.

Chat with the Claude Code, Codex or Antigravity CLI account on your computer, or with your own Anthropic, OpenAI or Google API key. Keep source files, recurring checks, and approved documents in the conversation where you use them.

[Desktop quick start](docs/specs/desktop-runtime.md) · [Current capabilities](docs/specs/README.md) · [Known limitations](docs/known-limitations.md)

## Install the desktop app

Each stable release on this repository's **Releases** page includes the desktop installers. When a stable release is published, the **Attach desktop installers** workflow builds them from the release tag, checks the packaged runtime and a silent Windows install, and attaches the files below. If a release has no installers yet, the workflow has not passed for that tag.

| File | For |
| --- | --- |
| `pooka-VERSION-macos-arm64-test.dmg` | macOS on Apple Silicon |
| `pooka-VERSION-windows-x64-test.exe` | Windows x64 |
| `SHA256SUMS-test` | SHA-256 checksums of the two installers |

**These are unsigned test builds.** They are not yet signed with an Apple Developer ID (or notarized) or a Windows code-signing certificate, so each OS asks you to confirm the first launch. You can compare a download with `SHA256SUMS-test` using `shasum -a 256 <file>` on macOS or `Get-FileHash <file>` in PowerShell. Signed releases will skip these prompts.

**macOS.** Open the DMG and drag **pooka** into Applications. On the first launch macOS blocks the app. Choose **Done** (`완료`), then open **System Settings → Privacy & Security** (`시스템 설정 → 개인정보 보호 및 보안`) and select **Open Anyway** (`그래도 열기`) next to the message that pooka was blocked. Confirm with your password or Touch ID and choose **Open Anyway** once more. Later launches open normally.

**Windows.** Run the installer. If Microsoft Defender SmartScreen shows **Windows protected your PC** (`Windows의 PC 보호`), select **More info** (`추가 정보`) and then **Run anyway** (`실행`). If User Account Control shows **Unknown publisher** (`알 수 없는 게시자`), choose **Yes** (`예`) to continue.

[Installation and updates](docs/specs/desktop-runtime.md#설치-파일과-업데이트) · [Release workflow](docs/desktop-release.md#unsigned-test-installers-on-each-stable-release)

### Install a chat runner

pooka chats through a CLI you install and sign in to yourself. The setup guide can start each vendor's official installer in your terminal (**Install in Terminal**, `터미널에서 설치`), or you can run it yourself. None of them needs Node.js or administrator rights. If you cannot install a CLI, choose **Connect with an API key** in the same step. The key stays in the OS keychain, is used for text chat only and is never passed to a CLI.

| Runner | macOS · Linux | Windows (PowerShell) |
| --- | --- | --- |
| Claude Code | `curl -fsSL https://claude.ai/install.sh \| bash` | `irm https://claude.ai/install.ps1 \| iex` |
| Codex CLI | `curl -fsSL https://chatgpt.com/codex/install.sh \| sh` | `irm https://chatgpt.com/codex/install.ps1 \| iex` |
| Antigravity CLI | `curl -fsSL https://antigravity.google/cli/install.sh \| bash` | `irm https://antigravity.google/cli/install.ps1 \| iex` |

Web schedules recommend the ego lite browser. On macOS the guide installs it the same way from its official script (`curl -fsSL https://raw.githubusercontent.com/citrolabs/ego-lite/main/skills/ego-browser/scripts/install.sh | sh`); on Windows, download it from [lite.ego.app](https://lite.ego.app/). Finish ego lite's first-run setup so it registers the `ego-browser` command.

The same commands, with a confirmation prompt, are in [`install-runner.sh`](backend/app/services/protected_runtime/runner_install/install-runner.sh) and [`install-runner.ps1`](backend/app/services/protected_runtime/runner_install/install-runner.ps1). pooka finds the new CLI without a restart; then choose **Connect** (`연결`) to sign in.

## From an HWPX notice to an approved Excel copy

A sample Korean supplier notice changes the quote amount from **12,000 to 15,000**. Open **Document work** (`문서 작업`) beside the chat, choose the notice as the source for `Sheet1!B4`, review the proposed change, and approve a new workbook version. The chat keeps a status card for the same work, so you can see what is waiting without leaving the conversation. This example runs locally without a model account. [Try the same example](docs/specs/document-review.md#예제-실행)

[![POOKA chat with the Approved document card next to the approved workbook and its Save a copy action](docs/assets/approved-workbook.png)](docs/assets/document-workflow.mp4)

The walkthrough uses three product screenshots and synthetic data. [Watch the 15-second walkthrough (MP4)](docs/assets/document-workflow.mp4)

| Time | What you see |
|---|---|
| `00:00` | The HWPX paragraphs beside the current value `12000` in `Sheet1!B4`, with the `15000` row selected as the source. The chat card reads **Waiting for source selection** (`근거 선택 대기`). |
| `00:05` | The review shows `12000 → 15000` and the cited paragraph. The chat card reads **Cells to review · 1** (`셀 1개 검토 필요`) with the same cell, and the room header shows **To check · 1** (`확인 필요 1건`). Opening the review sends no approval. |
| `00:10` | After **Confirm** (`확인`), the chat card reads **Approved** (`확정 완료`) with **Open approved version** (`확정본 열기`), and the panel offers **Save a copy** (`사본 저장`). |

<details>
<summary>View the animated walkthrough (GIF)</summary>

![Three screens showing the HWPX source, the reviewed change, and the approved copy with the chat status card](frontend/public/document-workflow.gif)

</details>

Use **Schedules** (`예약`) in the room list to run a page check or a recurring checklist for the same conversation. Waiting sign-ins and new notices appear as cards at the end of that chat. The desktop app stores conversations in local SQLite and keeps settings and documents on the device. For protected document runs that use an external model, review the masked excerpt and destination before sending. [Document work and schedules](docs/specs/desktop-runtime.md#문서-작업과-예약) · [Chat status cards](docs/specs/design-system.md#채팅의-상태-위젯) · [Protected execution](docs/specs/protected-runtime.md)

## Open-source foundations

| Project | License | Role in pooka |
|---|---|---|
| [assistant-ui](https://github.com/assistant-ui/assistant-ui) and [AG-UI](https://github.com/ag-ui-protocol/ag-ui) | MIT | Chat composer, transcript, and streamed run events for local CLI chat. |
| [A2UI](https://github.com/a2ui-project/a2ui) | Apache-2.0 | Structured review and result cards, including Office document and diagram previews. |
| [kordoc](https://github.com/chrisryugj/kordoc) | MIT | Extracts HWP and HWPX text and tables for document review. |
| [OfficeCLI](https://github.com/iOfficeAI/OfficeCLI) | Apache-2.0 | Reads, edits, and previews Office files through the guarded workspace tool. |
| [VeilKit](backend/pipeline/privacy/VEILKIT-LICENSE.txt) | MIT | Structured privacy detection and authenticated encryption for room-scoped file recovery mappings. |
| [Archify](https://github.com/tt-a1i/archify) | Apache-2.0 for software | Optional local renderer for interactive diagrams and SVG. Release builds exclude the runtime. |
| [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) | MIT | Exposes the optional local Archify tools to compatible CLI clients over stdio. |
| [Electron](https://github.com/electron/electron) | MIT | Manages the desktop window, tray, and loopback services. |

See the [third-party notices](THIRD_PARTY_NOTICES.md) for attribution and distribution terms.

## Start a chat

Install Claude Code, Codex or Antigravity CLI on this computer, then choose **Connect** under **Settings → Runtime** (Antigravity: **Connect in Terminal**) and sign in with your subscription, or connect a provider API key. Then choose the runner, model and effort in the chat composer. [Claude Code setup](https://code.claude.com/docs/en/setup) · [Codex setup](https://developers.openai.com/codex/cli/) · [Supported execution modes](docs/specs/protected-runtime.md)

See how to [connect a CLI client to the local Archify MCP server](docs/integration.md#local-cli-agents).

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
| `ask_user` | Ask clarifying questions mid-run |

Office files the user attaches are copied into the workspace so the agent can edit them.
Attach an `.hwp` or `.hwpx` file to ask about its contents or use its tables as
source material for a new Office document. The original remains downloadable.

Feature settings include `OFFICE_TOOLS_ENABLED`, `ARCHIFY_ENABLED`,
`A2UI_ENABLED`, `KORDOC_ENABLED` and `PII_MODE`. The agent's tool list and skill
catalog reflect the available runtimes. See [ENV_VARS.md](ENV_VARS.md).

## Stack

| Component | Technology |
|-----------|-----------|
| **Backend** | FastAPI + Pydantic v2, installed CLI adapters, PydanticAI API-key runners and document demo |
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
```

The frontend guide lists the current layers and links to each layer's specification. [Frontend structure](frontend/README.md#project-structure)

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

Use the [product plan](docs/product-plan.md), [current specs](docs/specs/README.md),
and [repository instructions](AGENTS.md) when contributing. Local planning notes
and Word documents are ignored by Git.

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

The frontend guide covers local setup, API and demo WebSocket configuration, and the English and Korean catalogs. [Frontend guide](frontend/README.md)

### Design system and component gallery

Start the frontend with `bun dev` or `npm run dev`, then open the [component gallery](http://127.0.0.1:3000/dev/components). The development gallery uses synthetic data and runs without a backend or login.

See the [frontend guide](frontend/README.md) for the shared component structure.

---

## Guides

| Guide | What |
|-------|-------|
| [Architecture](docs/architecture.md) | Layers and directory layout |
| [Permissions](docs/permissions.md) | Auth dependencies and endpoint access |
| [Add an API endpoint](docs/howto/add-api-endpoint.md) | Add a new REST endpoint |
| [Add an agent tool](docs/howto/add-agent-tool.md) | Create a tool for the demo agent |
| [Customize the agent prompt](docs/howto/customize-agent-prompt.md) | Tune system prompts |
