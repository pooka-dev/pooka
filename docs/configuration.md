# Configuration Reference

All configuration is managed via environment variables, loaded from
`backend/.env` using [pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/).

Settings are defined in `app/core/config.py` and accessed via the global
`settings` object:

```python
from app.core.config import settings

print(settings.AI_MODEL)
print(settings.DEBUG)
```

## Getting Started

```bash
cd backend

# Copy the example file
cp .env.example .env

# Generate a secure secret key
openssl rand -hex 32
# Paste the output as SECRET_KEY in .env
```

## Project Settings

| Variable | Default | Description |
|----------|---------|-------------|
| `PROJECT_NAME` | `pooka` | Display name for the project |
| `API_V1_STR` | `/api/v1` | API version prefix |
| `DEBUG` | `false` | Enable debug mode (verbose errors, auto-reload) |
| `ENVIRONMENT` | `local` | Use `local` or `development`. Both enable `/docs` and `AI_MODEL=demo`. The desktop app sets `local` |
| `TIMEZONE` | `UTC` | IANA timezone (e.g. `UTC`, `Asia/Seoul`, `America/New_York`) |
| `MODELS_CACHE_DIR` | `./models_cache` | Directory for cached ML models |
| `MEDIA_DIR` | `./media` | Directory for uploaded files |

The chat upload API uses a separate 10 MiB limit. See
[chat file size limits](file-processing.md#size-limits).

## Authentication

### JWT

| Variable | Default | Description |
|----------|---------|-------------|
| `SECRET_KEY` | (insecure default) | JWT signing key, at least 32 characters. Generate with: `openssl rand -hex 32`. The desktop app supplies its own key |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | Access token lifetime |
| `REFRESH_TOKEN_EXPIRE_MINUTES` | `10080` | Refresh token lifetime (7 days) |
| `ALGORITHM` | `HS256` | JWT signing algorithm |

### API Key

| Variable | Default | Description |
|----------|---------|-------------|
| `API_KEY` | `change-me-in-production` | Shared key checked by the `ValidAPIKey` dependency. The desktop app uses it only for the API-key runner routes |
| `API_KEY_HEADER` | `X-API-Key` | HTTP header name for API key |


## Database (SQLite)

| Variable | Default | Description |
|----------|---------|-------------|
| `SQLITE_DB_PATH` | `<MEDIA_DIR>/pooka.sqlite3` | Path to the local SQLite file |

Relative paths resolve from the backend working directory. The application
uses aiosqlite and Alembic uses Python's sqlite3 driver. Both use the same
file. Initialize it with `make db-upgrade`.

## AI Agent

Ordinary chat uses Claude Code, Codex or Antigravity CLI with its signed-in account, or a provider API key connected in the desktop app. Pick a runner, a model and an effort level the runner reports in the composer. **Settings → Runtime** lets you choose a default model per runner; otherwise the newest or release-selected model is used. `AI_MODEL` defaults to `cli`. The explicit `demo` option enables the scripted developer WebSocket in local or development mode. [Chat model policy](specs/protected-runtime.md) · [Environment variables](../ENV_VARS.md#llm--ai)

## CORS

| Variable | Default | Description |
|----------|---------|-------------|
| `CORS_ORIGINS` | `["http://localhost:3000","http://127.0.0.1:3000","http://localhost:8080"]` | Allowed origins (JSON array). The WebSocket cookie check also uses this list |
| `CORS_ALLOW_CREDENTIALS` | `true` | Allow credentials (cookies) |
| `CORS_ALLOW_METHODS` | `["*"]` | Allowed HTTP methods |
| `CORS_ALLOW_HEADERS` | `["*"]` | Allowed HTTP headers |

Keep explicit loopback origins. Do not use `"*"` with credentials.

## Local run

Use the [local operation guide](deploy.md) for current commands and data paths.
Set app-specific signing and API keys, keep the frontend and backend on loopback,
and sign in using your preferred CLI.
