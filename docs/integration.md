# Architecture: agent + generative UI + Office documents + diagrams

The main open-source integrations are listed below.

| Project | License | Role here | How it is consumed |
|---|---|---|---|
| [full-stack-ai-agent-template](https://github.com/vstorm-co/full-stack-ai-agent-template) 0.2.21 | MIT | The application: FastAPI + PydanticAI backend, Next.js chat frontend, auth, conversations, Docker | Generated once (see `.fastapi-fullstack.json`), then edited in place |
| [A2UI](https://github.com/a2ui-project/a2ui) protocol v1.0 | Apache-2.0 | The agent answers with native UI (cards, forms, buttons) instead of only text | `a2ui-agent-sdk` (PyPI) on the backend, `@a2ui/react` + `@a2ui/web_core` (npm) on the frontend |
| [OfficeCLI](https://github.com/iOfficeAI/OfficeCLI) v1.0.163 | Apache-2.0 | The agent creates, edits and renders .docx / .xlsx / .pptx | Pinned binary (`backend/scripts/install-officecli.sh`, Docker stage) + vendored skills in `backend/skills/` |
| [kordoc](https://github.com/chrisryugj/kordoc) 4.25.14 | MIT | The agent reads Markdown extracted from HWP and HWPX attachments | Pinned npm package called by the file upload service. See [File Processing](file-processing.md#hancom-attachments). |
| [Archify](https://github.com/tt-a1i/archify) v3.3.0 | Apache-2.0 for the software; see [asset notices](../THIRD_PARTY_NOTICES.md#archify--apache-license-20) | The agent draws checked diagrams (10 types) as an interactive viewer + SVG | Pinned package run by Node.js (`backend/scripts/install-archify.sh`, Docker stage) + an adapted skill in `backend/skills/archify/` |
| [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) 2.3.0 | MIT | Local CLI clients can call the Archify diagram tools over stdio | Optional `archify-mcp` extra. See [Local CLI agents](#local-cli-agents). |

Ordinary desktop chat runs Claude Code or Codex over a local child process. The following diagrams describe the developer WebSocket and document tools. [Desktop chat, models and effort](specs/protected-runtime.md)

## The big picture

```mermaid
flowchart LR
    subgraph Browser["Local UI — Next.js 15"]
        Chat["Chat UI<br/>use-chat.ts"]
        Render["A2UI renderer<br/>@a2ui/react + basic catalog"]
        OfficeComp["OfficeDocument · Diagram<br/>(office catalog)"]
        Frame["Sandboxed preview iframe<br/>sandbox=allow-scripts"]
        Chat --> Render --> OfficeComp --> Frame
    end

    subgraph Next["Loopback Next.js"]
        Proxy["/api/conversations/[id]/workspace/*<br/>cookie → Bearer proxy"]
    end

    subgraph API["Loopback FastAPI"]
        WS["/ws/agent<br/>AgentSession"]
        Agent["PydanticAI agent<br/>assistant.py"]
        Tools["Tools: office · office_files · show_document ·<br/>diagram_reference · diagram · diagram_source ·<br/>show_ui · ask_user · load_capability"]
        A2UIMod["agents/a2ui.py<br/>negotiate · compile · validate"]
        OfficeSvc["services/office<br/>guard · runner · workspaces · previews"]
        DiagramSvc["services/diagram<br/>sanitise · runner · references"]
        WSApi["/api/v1/conversations/{id}/workspace<br/>list · download · preview"]
        WS --> Agent --> Tools
        Tools --> A2UIMod
        Tools --> OfficeSvc
        Tools --> DiagramSvc
        WSApi --> OfficeSvc
    end

    LLM[("Scripted local demo")]
    DB[("Local SQLite<br/>conversations · messages · tool_calls")]
    FS[("Workspace folders<br/>media/workspaces/{conversation_id}")]
    Bin["officecli binary<br/>(subprocess, no shell)"]
    Node["node archify.mjs<br/>deliver · export-svg"]

    Chat <-- "JSON frames<br/>+ a2ui_capabilities" --> WS
    Agent <--> LLM
    WS --> DB
    OfficeSvc --> Bin --> FS
    DiagramSvc --> Node --> FS
    Frame -- "GET preview" --> Proxy --> WSApi
    OfficeComp -- "GET download" --> Proxy
```

## One turn, end to end

```mermaid
sequenceDiagram
    autonumber
    participant U as User (browser)
    participant S as AgentSession (WebSocket)
    participant A as PydanticAI agent
    participant O as OfficeService
    participant X as officecli
    participant R as @a2ui/react

    U->>S: {message, a2ui_capabilities: {"1.0": {supportedCatalogIds: [basic, office]}}}
    S->>S: negotiate A2UI processor · resolve workspace for the conversation
    S->>A: run (instructions = base prompt + Office guide + A2UI catalog prompt)
    A->>O: office(["create","report.docx"]) … office(["batch", …])
    O->>O: ArgumentGuard: verb allow-list, workspace-only files, no URLs
    O->>X: subprocess in workspace dir (scrubbed env)
    X-->>O: output (server paths redacted, truncated)
    A->>O: show_document("report.docx")
    O-->>S: ToolReturn(text for model, metadata.a2ui = surface with OfficeDocument)
    A->>A: show_ui(payload in A2UI Express) → compile + validate (errors go back to the model)
    S-->>U: tool_result {"text": …, "a2ui": [createSurface …]}
    U->>R: render surfaces (basic catalog web components + OfficeDocument)
    R->>U: preview iframe → GET …/workspace/report.docx/preview (HTML from officecli view html)
    U->>S: {type: "a2ui_action", action: {name: "make_slides", context: {…}}}
    S->>A: next turn: "[UI action: make_slides] …"
```

### What travels where

* **Renderer capabilities** — every chat frame carries
  `a2ui_capabilities` (`frontend/src/lib/a2ui-protocol.ts`). The backend
  negotiates an `A2uiRequestProcessor` from them (`app/agents/a2ui.py`). No
  capabilities (an API client, Slack) → no `show_ui` tool, no A2UI prompt.
* **Model-facing vs. UI-facing results** — UI tools return a pydantic-ai
  `ToolReturn`: the model sees one short sentence (`return_value`), while the
  validated A2UI messages ride in `metadata`. `AgentSession` packs them into
  the tool result as `{"text": …, "a2ui": [...]}`, which is both streamed and
  persisted in `tool_calls.result`, so a reloaded conversation renders the
  same UI with no extra table or migration.
* **One surface per tool call** — chat mode: each `show_ui` /
  `show_document` call creates a new surface, and the frontend gives each
  result its own `MessageProcessor` keyed by payload content.
* **Actions** — buttons and forms fire A2UI actions. The browser sends
  `{type: "a2ui_action", action}`; the backend turns it into a user turn
  (`format_ui_action`): `[UI action: <name>]`, the user message, then the
  action context as `- key: value` lines.

## The two catalogs

| Catalog | Id | Where |
|---|---|---|
| A2UI basic v1 | `https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json` | Shipped by `a2ui-core` (Python) and `@a2ui/web_core/catalogs/basic/v1` (TS) |
| Office v1 | `https://agent-kit.local/catalogs/office/v1/catalog.json` | `OfficeDocument` and `Diagram`. Schema: `backend/app/agents/catalogs/office_v1.json`. Implementation: `frontend/src/components/a2ui/office-catalog.tsx` |

The catalog id is an identifier, not a URL that has to resolve. Both sides
must agree on it — `backend/tests/test_a2ui.py` and
`frontend/src/lib/a2ui-protocol.test.ts` check that.

**Add a component** (e.g. a `Chart` backed by your design system):

1. Add it to `office_v1.json` (or a new catalog file registered in
   `_generator()` in `app/agents/a2ui.py`) with a JSON-schema `properties`
   block using `common_types.json#/$defs/Dynamic*` types.
2. Implement it with `createComponentImplementation` in the frontend catalog
   and add it to the `Catalog` constructor.
3. If you add a new catalog, list its id in `A2UI_RENDERER_CAPABILITIES`.

The agent learns the component from the catalog's `description` and
`instructions` — the prompt snippet is generated from the schema.

**Inference format** — `A2UI_INFERENCE_FORMAT=express` (default) has the model
write the compact Express DSL (~25k characters of prompt for both catalogs);
`json` uses raw A2UI JSON messages (~43k). Prompt caching makes either cheap
after the first turn.

## OfficeCLI integration

### Tools the agent gets

| Tool | What it does |
|---|---|
| `office(args)` | Runs one officecli command — the same tokens a human types after `officecli`. Sequential per workspace. |
| `office_files()` | Lists the conversation's workspace. |
| `show_document(file, title?, summary?)` | Puts a document on screen: A2UI surface with `OfficeDocument` (preview + download). Without a renderer it just reports the file. |
| `load_capability` | Loads one of the vendored OfficeCLI skills (pitch deck, financial model, dashboard, academic paper, Word forms, docx/xlsx/pptx guides). |

Tools appear only when they can work: no officecli binary → document tools
are hidden and the prompt says so; no workspace (no conversation) → hidden.

### Security model

The agent is driven by model output, and model output can be steered by
prompt injection in an uploaded document. The command runner therefore assumes
hostile arguments:

| Layer | Guard | Code |
|---|---|---|
| Process | `create_subprocess_exec` (no shell), cwd = workspace, timeout + kill, env reduced to `PATH/LANG/TZ/TMPDIR` (no API keys or DB credentials), private `HOME`, `OFFICECLI_SKIP_UPDATE`, `NO_AUTO_INSTALL`, `NO_AUTO_RESIDENT` | `services/office/cli.py` |
| Verbs | Allow-list: document verbs only. `install`, `mcp`, `skills`, `plugins`, `watch`, resident `open/close/save` are refused; `view` only in text/HTML/SVG modes (no screenshot or PDF) | `services/office/guard.py` |
| Options | Parsed like officecli parses them: a per-verb option table, values after a space, `=` or `:` (`--out:x`), unknown options refused, no `--`, no `@` response files, no extra positionals | `VERB_OPTIONS` |
| Files | Documents, `-o/--out`, `--save`, `--input`, `--file`, merge outputs, import sources: plain names inside the workspace only; `batch --input` files are read and checked like inline commands | `safe_workspace_name` |
| Property values | officecli reads `src=`, `data=`, media and 3D-model values from local paths. For those keys any path resolving outside the workspace is refused; for other keys, paths that resolve to something real outside it. Checked after trimming the whitespace officecli ignores, also inside `batch` JSON | `ArgumentGuard.check_value` |
| Raw XML | `raw-set --xml` may not contain `file:` URIs, `TargetMode` (external relationships) or DTDs | `_check_xml` |
| Network | `http(s)://` values refused unless `OFFICE_ALLOW_REMOTE_RESOURCES=true` (officecli itself then still refuses private / loopback / metadata addresses) | same |
| Batch items | Field names matched case-insensitively and `props` checked whether given as `{"k": "v"}` or `["k=v"]`, as officecli parses them | `_check_batch_item` |
| Diagrams | `add --type diagram/flowchart` must use `render=native`: other modes render attacker text in a headless browser | `_check_diagram` |
| Runner | Own process group (kills browser/mmdc children), per-run `TMPDIR` inside the workspace, cross-process `flock`, document snapshot restored if a run is killed | `cli.py`, `facade.py` |
| Attachments | `file_ids` from the client are filtered to the user's own uploads before they are linked or copied into the workspace | `AgentSession._owned_file_ids` |
| Output | Absolute server paths redacted, output truncated to `OFFICE_MAX_OUTPUT_CHARS` | `OfficeService._format` |
| Concurrency | One command at a time per workspace (no resident mode, so each command rewrites the file). Previews render from a snapshot outside that lock, one per document version, two at a time | `OfficeService._lock`, `render_preview` |
| Preview | `officecli view html`, cached by mtime; a workspace `.html` (Archify viewer) is served as is. Served with `Content-Security-Policy: sandbox allow-scripts; connect-src 'none'; img-src data: blob: …` and framed in `<iframe sandbox="allow-scripts">` → opaque origin, no cookies, no API access | `facade.py`, `next.config.ts`, `office-catalog.tsx` |
| Access | Workspace endpoints check that the user owns the conversation or it is shared with them; the agent writes only to conversations the user may write | `services/workspace.py` |

`backend/tests/test_office_guard.py` lists the refused cases.

The guard is an allow-list of options and a deny-list of reference patterns;
it can only know the property keys officecli reads today. For untrusted users
in production, also run officecli where only the workspace is visible and
there is no network — a separate container or a `bwrap`/`nsjail` wrapper
around `OFFICECLI_BIN` — so an unknown bypass fails closed.

### Agent-built UI policy

The schema alone allows UI that leaks or deceives, so `check_ui_policy`
(backend, model gets the error) and `sanitizeA2uiMessages` (frontend, also for
stored results) add:

| Rule | Why |
|---|---|
| Image/Video/AudioPlayer URLs and markdown images: literal `data:` URIs or same-origin paths only (`A2UI_ALLOW_REMOTE_MEDIA=true` allows https) | a remote or data-bound URL loads on render and can carry conversation or form data off-site |
| `openUrl` removed from the catalog | buttons opening arbitrary sites are a phishing primitive |
| No `obscured` (password) TextFields | fake login forms |
| Surfaces framed and labelled "Built by the assistant" | agent UI cannot pass for the app's own |
| Only `show_ui` / `show_document` / `diagram` results render as UI | other tool output (e.g. document text) that looks like A2UI stays text |
| Action context shown in the user's bubble and marked as UI data for the model | hidden instructions cannot be sent in the user's name |
| Payloads over 200k characters refused | stored in `tool_calls.result` |

The chat's markdown renderer also stops loading remote images in ordinary
assistant replies.

### Workspaces

`{OFFICE_WORKSPACE_DIR}/{conversation_id}/` — flat folder per conversation.
Office attachments the user uploads are copied in (and their text is extracted
with `officecli view text`, so the model can read them before editing).
Diagrams add `<name>.html`, `<name>.svg` and `<name>.archify.json`. Rendered
previews are cached in a hidden `.preview/` folder. The app holds each new turn’s
PII mapping in memory and releases it at the end of the turn. Deleting a conversation
deletes its folder. Archived conversations keep theirs.

## Archify diagrams

Archify's upstream form is an agent skill that drives a CLI and a browser. Here it
is split into three layers, so it costs nothing until a diagram is wanted:

| Layer | What | Loaded |
|---|---|---|
| Switch | `ARCHIFY_ENABLED` + is Node/Archify installed | Off or missing → tools, prompt section and skill all disappear (the prompt says diagrams are unavailable) |
| Prompt | `DIAGRAM_GUIDANCE` (~250 tokens): when to draw, the reference → render → repair loop | Every turn with a workspace |
| Tools | `diagram_reference(type)` → schema + rules + example (~1.5–3.5k tokens, only the requested type). `diagram(type, spec, name, title?, summary?)` → renders and shows. `diagram_source(name)` → saved spec for revisions | Called on demand |
| Skill | `backend/skills/archify/SKILL.md`: type choice, composition and label rules, repair, embedding into documents | `load_capability` when the model wants it |

`diagram` runs `node archify.mjs deliver` (schema + composition checks, then the
self-contained HTML viewer) and `export-svg` (static light-theme SVG). On a
failure the model gets Archify's diagnostics — JSON path, allowed values,
suggested fix — and retries; nothing is written. On success the workspace gets
`<name>.html`, `<name>.svg` and `<name>.archify.json` (the spec, so a later turn
can revise it), and the chat gets a `Diagram` card: the viewer in a sandboxed
iframe, open-in-tab, SVG and HTML downloads. The SVG embeds into Office files
with `office add … --type picture --prop src=<name>.svg`.

Archify's browser gates (`finalize`, `browser-check`, captures), code analysis,
stories, explainers and PR diagrams are not exposed.

**Security.** Same stance as officecli — hostile arguments assumed:

| Concern | Handling | Code |
|---|---|---|
| Process | `create_subprocess_exec` (no shell), per-render temp dir inside the workspace, own process group killed on timeout/cancel, env reduced to `PATH/LANG/LC_ALL/TZ` + private `HOME`/`TMPDIR`, `NODE_OPTIONS=--max-old-space-size=512`, two renders at a time per worker | `services/diagram/runner.py`, `facade.py` |
| Network | Rendering never fetches, except brand marks given as URLs: those (and object forms) are removed; bundled mark ids such as `postgresql` stay. `ARCHIFY_UPDATE_CHECK_DISABLED=1`, `ARCHIFY_CHROME=/nonexistent` | `spec.py` |
| Paths | `name` is a plain stem (`[A-Za-z0-9_-]`, ≤ 64); `meta.output` is always overwritten with `<name>.html`; files are moved into the workspace with `os.replace` | `diagram_name`, `prepare_spec` |
| Links | `sources`, `repository`, `href`, `drilldowns`, `parentHref` removed (they point the viewer at other files); `feedback_links` forced off | `prepare_spec` |
| Size | Spec ≤ 150k characters | `MAX_SPEC_CHARS` |
| Viewer | Served by the preview endpoint under `PREVIEW_CSP` (`sandbox allow-scripts`, `connect-src 'none'`, `img-src data: blob:`) in `<iframe sandbox="allow-scripts">`. Archify's HTML is self-contained (inline scripts, styles, fonts); verified to render with zero CSP errors | `OfficeService.render_preview`, `office-catalog.tsx` |
| Skills | Bundled skill files are instructions only. The Windows agent reads them through a read-only Windows workspace. The POSIX path uses `SkillsCapability(..., scripts=False)`. | `assistant.py` |

**Cost.** Measured on an M2 Pro: one render ≈ 0.3–0.5 s and ≈ 105–125 MB peak
for the Node process, gone when it exits; the package is 22 MB on disk. Archify
shares the backend image's Node.js runtime with kordoc. The model pays for the
reference only when it draws.

### Local CLI agents

In a source checkout, run `make archify` and `uv sync --directory backend --extra archify-mcp`.
Create a dedicated directory for each active CLI session's diagrams. Configure
the CLI's MCP client with this stdio command and replace both paths with absolute paths.

```bash
uv run --locked --directory /path/to/pooka/backend --extra archify-mcp \
  pooka cmd archify-mcp --workspace /path/to/diagram-workspace
```

The server exposes `diagram_reference`, `diagram`, `diagram_source` and the
`archify://skill` resource. It uses the same renderer and spec validation as the
chat tools. The render result reports file names relative to the chosen
directory. Open the HTML viewer there or use the SVG for a static image.
The app's built-in agent shows its diagrams in A2UI cards.

The stdio command starts with `ENVIRONMENT=local` or `development`,
`ARCHIFY_ENABLED=true`, Archify installed, and `PII_MODE=off`. Use it for public
or synthetic inputs. For PII-protected work, use the app's built-in diagram
tools. The external CLI controls its own model requests and account. Starting
that CLI from the app's chat and streaming its output are part of the
[desktop CLI plan](../agent-work/2611-desktop-first/progress/261125_007_cli-agent-runtime.md).

## Personal-data protection (optional)

The built-in web agent replaces detected personal data with tokens such as
`[PII_PHONE_1]` before model requests when `PII_MODE` is enabled. `PII_MODE=local`
adds a local model for detection. Ordinary chat uses the signed-in CLI selected in the composer.
The current pipeline is implemented in `backend/app/services/pii/` and
`app/agents/pii_capability.py`.

| Step | Where | What happens |
|---|---|---|
| Detect | `AgentSession._protect_input` | Rules always; the local model too in `local` mode, on the message and attachment text |
| Store | `PiiVault` | Token ↔ value in RAM for the duration of the current turn |
| Mask | `PiiCapability.before_model_request` | Every request copy: message, history, earlier replies, tool output (e.g. a document read back). Stored history keeps real values |
| Restore for tools | `PiiCapability.before_tool_execute` | The local Office, document-preview and diagram tools receive restored values |
| Restore for the user | `AgentSession` stream | Text/thinking deltas (tokens split across chunks are buffered), final output, stored message, tool-call args |
| Tell the user | `pii_masked` event | Toast: how many items were masked, images withheld, degraded tier |

Images cannot be masked and are withheld while the mode is on
(`PII_BLOCK_IMAGES`). Unknown or altered tokens are never guessed.

### Tiers and what they cost

| `PII_MODE` | Finds | Extra resources | Measured / expected |
|---|---|---|---|
| `off` | — | none | — |
| `rules` | phone, e-mail, resident/foreigner number, card (Luhn), business number (checksum), account and passport (next to a keyword), IPv4 | none (no model) | measured: 1.4 ms per 10 KB, 140 ms per 1 MB, < 4 MB RAM |
| `local` | + names, addresses, organisations | a local model server | estimate: 3–4B model ≈ 3 GB RAM, 7–8B ≈ 5–6 GB, 20B ≈ 13–16 GB; seconds per message on Apple Silicon, much slower on CPU-only servers |

For comparison, the rest of the stack measured on an M2 Pro: backend process
≈ 210 MB, each officecli call ≈ 26 MB and 0.1–0.2 s, each Archify render
≈ 120 MB and 0.3–0.5 s. The agent's heavy lifting
runs at the cloud model provider, so `local` is the only tier that changes the
hardware you need.

## Running it

```bash
make officecli                 # pinned officecli → backend/.bin/ (sha256 verified)
make archify                   # pinned Archify → backend/.bin/archify (sha256 verified, Node 18+)
make kordoc                    # HWP/HWPX extraction → backend/.bin/kordoc (Node 20+, npm)
make install                   # backend deps
make run-demo                  # local scripted WebSocket for developer integration tests
```

`AI_MODEL=demo` is a scripted `FunctionModel` (`app/agents/demo_model.py`) that
builds a report, shows it, offers buttons, builds a deck when you press
"Make slides" and draws an architecture diagram for "Show how this works". It
runs only in `local` or `development`. To exercise the scripted chat in your
browser, keep `make run-demo` running and start the frontend in a second
terminal with `POOKA_SMOKE_DEMO=1 npm --prefix frontend run dev`. Sign in to the
local app and open `/chat?demo=1`.

For ordinary chat, sign in using Claude Code or Codex and choose an effort
level in pooka. [Model configuration](../ENV_VARS.md#llm--ai)

The backend Docker image includes the pinned OfficeCLI binary with ICU, the
pinned Archify package and kordoc from its npm lockfile. Archify and kordoc share
Node.js 22 from the kordoc build stage. The build checks OfficeCLI and kordoc
versions, checks the syntax of the kordoc runner and renders an Archify sample.

## Tests

| Test | Covers |
|---|---|
| `backend/tests/test_office_guard.py` | Allowed and refused officecli argument lists |
| `backend/tests/test_a2ui.py` | Negotiation, Express/JSON compile, validation errors, document surfaces, action formatting, catalog id sync |
| `backend/tests/test_office_agent.py` | Real officecli binary: scripted agent run through `AgentSession` streaming, guard refusal, A2UI results, preview CSP, upload text extraction, demo model (skipped without the binary) |
| `backend/tests/test_diagram.py` | Name/spec sanitising, diagnostics formatting, references, real renders (files, failure, timeout), HTML preview CSP, agent tool loop with A2UI `Diagram` card, switch-off and missing-renderer behaviour, demo diagram (render tests skip without Archify) |
| `backend/tests/test_archify_mcp.py` | Optional stdio MCP server, environment gates and a real render when Archify is installed |
| `backend/tests/api/test_hancom_files.py` | Hancom upload, parser errors and original download, with the extractor mocked in the API tests |
| `frontend/src/lib/a2ui-protocol.test.ts` | Result parsing, capability parity with a real `MessageProcessor` |
| `frontend/src/components/a2ui/a2ui-surfaces.test.tsx` | Rendering backend-shaped surfaces, OfficeDocument and Diagram URLs + sandbox, action round-trip, busy state, re-render stability |

## Staying current with upstream

* **Template** — `.fastapi-fullstack.json` records the generator version and
  options; `make upgrade-dry-run` / `make upgrade` use the upstream
  three-way-merge upgrader. Expect conflicts in `agents/assistant.py`,
  `services/agent_session.py`, `agents/prompts.py`, `message-item.tsx`,
  `use-chat.ts`, `chat-container.tsx` — the files this kit extends.
* **A2UI** — bump `a2ui-agent-sdk` (backend) and `@a2ui/react` /
  `@a2ui/web_core` (frontend) together; run both test suites.
* **OfficeCLI** — change `OFFICECLI_VERSION` in
  `backend/scripts/install-officecli.sh` and `backend/Dockerfile`, re-copy the
  skills (`backend/skills/README.md`), run `backend/tests/test_office_agent.py`.
