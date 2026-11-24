# Environment variables

Reference for `agent_kit` runtime configuration. The
authoritative source is `backend/.env.example` — this doc explains what each
group is for and which are required vs optional.

> Quick start: copy `backend/.env.example` to `backend/.env` and fill in the
> blanks marked **Required**. Defaults are sensible for local development.

## Project

| Variable | Required | Default | Description |
|---|---|---|---|
| `PROJECT_NAME` | optional | `agent_kit` | Used in logs, OpenAPI title, email templates |
| `DEBUG` | optional | `true` | When `true`, FastAPI returns full tracebacks |
| `ENVIRONMENT` | optional | `local` | Free-form tag: `local` / `staging` / `production` |
| `TIMEZONE` | optional | `UTC` | IANA TZ name (e.g. `Europe/Warsaw`) |
| `BACKEND_URL` | optional | `http://localhost:8000` | Used by frontend BFF + email link generation |
| `FRONTEND_URL` | optional | `http://localhost:3000` | Used by password-reset / magic-link emails |

## Auth & secrets

| Variable | Required | Default | Description |
|---|---|---|---|
| `SECRET_KEY` | **required in prod** | (generated) | JWT signing key. Rotating invalidates all tokens |
| `API_KEY` | **required in prod** | (generated) | Static admin/service-to-service key for `X-API-Key` header |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | optional | `30` | JWT access token lifetime |
| `REFRESH_TOKEN_EXPIRE_MINUTES` | optional | `10080` | JWT refresh token lifetime (7 days) |

## Database
| Variable | Required | Default | Description |
|---|---|---|---|
| `DATABASE_URL` | **required** | `postgresql+asyncpg://...` | Full async connection string |
| `DB_POOL_SIZE` | optional | `5` | Number of long-lived connections |
| `DB_MAX_OVERFLOW` | optional | `10` | Burst capacity above pool size |

## LLM / AI

| Variable | Required | Default | Description |
|---|---|---|---|
| `OPENAI_API_KEY` | **required** | — | From platform.openai.com |
| `AI_MODEL` | optional | `anthropic/claude-opus-5-5` | Default model, `<provider>/<model>` |
| `ANTHROPIC_API_KEY` | **required** | — | From console.anthropic.com |
| `GOOGLE_API_KEY` | **required** | — | From aistudio.google.com |
| `OPENROUTER_API_KEY` | **required** | — | From openrouter.ai |

## OfficeCLI document tools

| Variable | Required | Default | Description |
|---|---|---|---|
| `OFFICE_TOOLS_ENABLED` | optional | `true` | `false` removes the document tools, their prompt section and every officecli process |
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
| `ARCHIFY_ENABLED` | optional | `true` | `false` removes the diagram tools, their prompt section, the `archify` skill and every Node process |
| `ARCHIFY_DIR` | optional | *(empty)* | Archify package directory (holds `bin/archify.mjs`). Empty: `backend/.bin/archify` (`make archify`); Docker sets `/opt/archify` |
| `NODE_BIN` | optional | `node` | Node.js 18+ binary name or path |
| `ARCHIFY_TIMEOUT_SECONDS` | optional | `60` | Per-render timeout (a render normally takes well under a second) |
| `ARCHIFY_QUALITY` | optional | `standard` | Archify quality profile: `standard`, or `showcase` for stricter composition checks (more model retries) |

## Personal-data protection

| Variable | Required | Default | Description |
|---|---|---|---|
| `PII_MODE` | optional | `off` | `off`, `rules` (regex + checksums, no model) or `local` (rules + a local model for names, addresses, organisations) |
| `PII_LOCAL_BASE_URL` | for `local` | `http://localhost:11434/v1` | OpenAI-compatible endpoint on this machine (Ollama, LM Studio, vLLM) |
| `PII_LOCAL_MODEL` | for `local` | — | Model name at that endpoint |
| `PII_LOCAL_TIMEOUT_SECONDS` | optional | `30` | Per request to the local model |
| `PII_STRICT` | optional | `false` | `true` refuses a turn when the configured tier cannot run; `false` falls back to rules and tells the user |
| `PII_BLOCK_IMAGES` | optional | `true` | Withhold attached images from the model while PII mode is on (they cannot be masked) |

## Frontend (`frontend/.env.local`)

Separate from the backend `.env` above — `frontend/README.md` has the full table.
The two that decide whether a deployment works at all:

| Variable | Read by | Description |
|---|---|---|
| `NEXT_PUBLIC_WS_URL` | browser | WebSocket origin for chat. Inlined at **build** time, so it needs a rebuild to change, and it must be an address the browser can reach — not a Docker service name |
| `COOKIE_SECURE` | server | `Secure` flag on the auth cookies. Unset follows `NODE_ENV`. A browser drops a `Secure` cookie served over plain `http://`, which makes every request after login return 401 — set `false` only for `http://` on a trusted network |

## Validation

```bash
# Confirm settings load without errors:
cd backend && uv run python -c "from app.core.config import settings; print(settings.model_dump_json(indent=2))"
```

If any **Required** var is missing, FastAPI raises `pydantic_settings.SettingsError` on startup — check the message for which field.
