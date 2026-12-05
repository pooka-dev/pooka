# Environment variables

Reference for `pooka` runtime configuration. The Default column shows code
defaults. The tracked [`backend/.env.example`](backend/.env.example) supplies
starting values for local development.

> Quick start: copy `backend/.env.example` to `backend/.env` and fill in the
> blanks marked **Required**. Defaults are sensible for local development.

## Project

| Variable | Required | Default | Description |
|---|---|---|---|
| `PROJECT_NAME` | optional | `pooka` | OpenAPI title and the `service` field of `/api/v1/health/live` and `/health/ready` |
| `DEBUG` | optional | `false` | Enables debug responses. The example file sets `true` for local development. |
| `ENVIRONMENT` | optional | `local` | Accepts `local`, `development`, `staging` or `production`. |
| `TIMEZONE` | optional | `UTC` | IANA TZ name (e.g. `Europe/Warsaw`) |
| `FRONTEND_URL` | optional | `http://localhost:3000` | Allowed in addition to `CORS_ORIGINS` when checking the origin of cookie-authenticated WebSockets |
| `MEDIA_DIR` | optional | `./media` | Root directory for uploaded originals and the default SQLite file |
| `STORAGE_SOFT_LIMIT_BYTES` | optional | `5368709120` (5 GiB) | Default app data limit before new writes are blocked. A saved storage policy overrides it. |
| `MAX_UPLOAD_SIZE_MB` | optional | `50` | Reported by `/api/v1/health` only. Uploads are capped at 10 MiB by `MAX_UPLOAD_SIZE` in `backend/app/services/file_storage.py`. |

## Auth & secrets

| Variable | Required | Default | Description |
|---|---|---|---|
| `SECRET_KEY` | **required in production build** | (local placeholder) | JWT signing key. Rotating invalidates all tokens |
| `API_KEY` | **required in production build** | (local placeholder) | Shared key checked by `ValidAPIKey` through the `X-API-Key` header. The desktop main process uses it to pass connected provider API keys to `PUT`/`DELETE /runtime/api-keys/{engine}`. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | optional | `30` | JWT access token lifetime |
| `REFRESH_TOKEN_EXPIRE_MINUTES` | optional | `10080` | JWT refresh token lifetime (7 days) |

## Database

| Variable | Required | Default | Description |
|---|---|---|---|
| `SQLITE_DB_PATH` | optional | `<MEDIA_DIR>/pooka.sqlite3` | Local database file. Relative paths resolve from the backend working directory. |
| `DB_ECHO` | optional | `false` | Logs every SQL statement. Use only for local debugging. |

The async application and the Alembic CLI open the same SQLite file. Set this
variable to a fresh path when testing migrations or running a second instance.

## LLM / AI

| Variable | Default | Use |
|---|---|---|
| `AI_MODEL` | `cli` | Account-based desktop chat. Developers can explicitly enable the scripted WebSocket demo with `demo` in a local or development environment. |

Sign in to Claude Code, Codex or Antigravity CLI on this computer, or connect an Anthropic, OpenAI or Google API key in the desktop app. API keys are kept in the OS keychain and are not environment variables. The chat composer sends the selected effort to the CLI. Optional document processing endpoints have separate settings below. [Supported chat models](docs/specs/protected-runtime.md)

## OfficeCLI document tools

| Variable | Required | Default | Description |
|---|---|---|---|
| `OFFICE_TOOLS_ENABLED` | optional | `true` | `false` hides the agent's document tools and instructions. Attachment text extraction can still use OfficeCLI. |
| `OFFICECLI_BIN` | optional | `officecli` | Binary name or path. Falls back to `backend/.bin/officecli` (`make officecli`) |
| `OFFICECLI_TIMEOUT_SECONDS` | optional | `120` | Per-command timeout |
| `OFFICE_WORKSPACE_DIR` | optional | `./media/workspaces` | Root of per-conversation document workspaces |
| `OFFICE_MAX_FILE_MB` | optional | `50` | Largest workspace file the API serves or imports |
| `OFFICE_MAX_OUTPUT_CHARS` | optional | `20000` | Command output returned to the model per call |
| `OFFICE_ALLOW_REMOTE_RESOURCES` | optional | `false` | Allow `http(s)://` values in document properties (server fetches them) |

## A2UI generative UI

| Variable | Required | Default | Description |
|---|---|---|---|
| `A2UI_ENABLED` | optional | `true` | Offer the `show_ui` tool when the client sends renderer capabilities |
| `A2UI_INFERENCE_FORMAT` | optional | `express` | Notation the model writes UI in: `express` (compact DSL) or `json` |
| `A2UI_ALLOW_REMOTE_MEDIA` | optional | `false` | Allow `https://` images/video/audio in agent-built UI. Off: only `data:` URIs and same-origin paths |

## Archify diagrams

| Variable | Required | Default | Description |
|---|---|---|---|
| `ARCHIFY_ENABLED` | optional | `true` | `false` hides the diagram tools and instructions and disables the Archify MCP command. kordoc is independent. |
| `ARCHIFY_DIR` | optional | *(empty)* | Archify package directory (holds `bin/archify.mjs`). Empty: `backend/.bin/archify` (`make archify`); Docker sets `/opt/archify` |
| `NODE_BIN` | optional | `node` | Node binary name or path. Archify requires 18+ and kordoc requires 20+. |
| `ARCHIFY_TIMEOUT_SECONDS` | optional | `60` | Per-render timeout (a render normally takes well under a second) |
| `ARCHIFY_QUALITY` | optional | `standard` | Archify quality profile: `standard`, or `showcase` for stricter composition checks (more model retries) |

## kordoc for HWP and HWPX uploads

| Variable | Required | Default | Description |
|---|---|---|---|
| `KORDOC_ENABLED` | optional | `true` | Accept `.hwp` and `.hwpx` uploads when kordoc is available. Disabled or unavailable extraction returns `503`. |
| `KORDOC_DIR` | optional | *(empty)* | Directory with the extraction runner and installed kordoc package. Empty uses `backend/.bin/kordoc` from `make kordoc`. Docker sets `/opt/kordoc`. |
| `KORDOC_TIMEOUT_SECONDS` | optional | `30` | Time limit for extracting a single document. |

## Personal-data protection

| Variable | Required | Default | Description |
|---|---|---|---|
| `PII_MODE` | optional | `off` | `off`, `rules` (regex + checksums, no model) or `local` (rules + a local model for names, addresses, organisations) |
| `PII_LOCAL_BASE_URL` | for `local` | `http://localhost:11434/v1` | OpenAI-compatible endpoint on this machine (Ollama, LM Studio, vLLM) |
| `PII_LOCAL_MODEL` | for `local` | — | Model name at that endpoint |
| `PII_LOCAL_TIMEOUT_SECONDS` | optional | `30` | Per request to the local model |
| `PII_STRICT` | optional | `false` | `true` refuses a turn when the configured tier cannot run; `false` falls back to rules and tells the user |
| `PII_BLOCK_IMAGES` | optional | `true` | Withhold attached images from the model while PII mode is on (they cannot be masked) |
| `FILE_PSEUDONYMS_REMOVE_XLSX_PRINTER_SETTINGS` | optional | `true` | Remove printer-settings parts from XLSX pseudonym copies instead of blocking the copy |
| `DOCUMENT_TEXT_REVIEW_EXPERIMENT` | optional | `off` | Opt-in VeilKit text review for protected documents: `off`, `manual` or `candidates` |

`PII_MODE=local` uses a local detection model. In ordinary chat, the selected runner
(a CLI or a connected API key) supplies the model list.

## Usage statistics

Opt-in per installation ([ADR 0022](docs/adr/0022-opt-in-usage-statistics.md)). Release builds set these from `runtime/analytics.json`, which `desktop/stage.cjs` writes from `POOKA_ANALYTICS_MEASUREMENT_ID` and `POOKA_ANALYTICS_API_SECRET`. Unset means no consent prompt and nothing is sent.

| Variable | Required | Default | Description |
|---|---|---|---|
| `ANALYTICS_MEASUREMENT_ID` | optional | — | GA4 measurement ID (`G-…`) |
| `ANALYTICS_API_SECRET` | optional | — | GA4 Measurement Protocol secret |
| `ANALYTICS_DEBUG` | optional | `false` | Send to the GA4 validation endpoint instead |

## Frontend (`frontend/.env.local`)

See the [frontend configuration](frontend/README.md) for the full list.

| Variable | Read by | Description |
|---|---|---|
| `BACKEND_URL` | server | Backend origin for Next.js API requests. Defaults to `http://localhost:8000`. |
| `NEXT_PUBLIC_WS_URL` | browser | WebSocket origin for chat. Inlined at **build** time, so it needs a rebuild to change, and it must be an address the browser can reach — not a Docker service name |
| `COOKIE_SECURE` | server | `Secure` flag on the auth cookies. Unset follows `NODE_ENV`. Set `false` when running a local production frontend build over HTTP on loopback |

## Validation

```bash
cd backend && uv run python -c 'from app.core.config import settings; print(f"{settings.PROJECT_NAME} configuration loaded ({settings.ENVIRONMENT})")'
```

This checks settings validation without printing credentials. Database connectivity
and provider credentials are checked when those services are used.

### Document proposal runtime

| Variable | Default | Effect |
| --- | --- | --- |
| `DOCUMENT_LOCAL_BASE_URL` | `http://127.0.0.1:11434/v1` | Loopback OpenAI-compatible model service. Proxy environment variables and redirects are disabled. |
| `DOCUMENT_LOCAL_MODEL` | empty | Model ID reported by the local service’s models endpoint. |
| `DOCUMENT_EXTERNAL_MODEL` | empty | Optional protected document inference. Set to `gpt-6.2-astra`. Requires `OPENAI_API_KEY` and the user’s explicit approval for each selected document request. |
| `DOCUMENT_NER_MANIFEST` | empty | Path to the optional offline token-classifier manifest. Install with `uv sync --directory backend --extra korean-ner`. |
| `DOCUMENT_NER_MANIFEST_SHA256` | empty | Expected SHA-256 of the manifest. Missing dependencies, mismatched hashes and timeouts block the configured NER path. |

The model bundle directory contains `model.onnx`, `tokenizer.json` and a JSON manifest with `model_sha256`, `tokenizer_sha256` and `labels`. Labels are an ordered list of `O` and BIO labels using the local entity types. Supply a licensed self-contained ONNX graph and its matching tokenizer. The CPU session uses a 256-token window with 32-token overlap and expires after five idle minutes. The application does not ship trained weights.


`DOCUMENT_COMPANY_BASE_URL`, `DOCUMENT_COMPANY_MODEL` and optional `DOCUMENT_COMPANY_API_KEY` enable a separate HTTPS company inference endpoint with per-run consent. `PII_PROXY_TOKEN` protects the optional terminal `pii-proxy` listener. The app supports a pinned Korean CPU model installer, local model selection and a native Claude compatibility profile. [Protected runtime and evaluation](docs/specs/protected-runtime.md)
