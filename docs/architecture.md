# Architecture Guide

The desktop app owns the workflow, its privacy policy and its local records. The [agent runtime proposal](adr/0003-agent-runtime-contract.md) describes the boundary with interchangeable execution engines. [Current runtime behavior](specs/protected-runtime.md) covers the CLI and document paths available today.

This project follows a **Repository + Service** layered architecture.
Every feature — users, conversations, files, document runs, monitors — uses
the same pattern: **Models → Schemas → Repositories → Services → Endpoints**.

## Request Flow

```
HTTP Request → API Route → Service → Repository → Database
                  ↓
              Response ← Service ← Repository ←
```

Routes never contain direct database calls. All data access goes through
services, which in turn delegate to repositories.

## Directory Structure (`backend/app/`)

| Directory / File | Purpose |
|-----------|---------|
| `api/routes/v1/` | HTTP endpoints, request validation, auth |
| `api/deps.py` | Dependency injection (db session, current user, service aliases) |
| **`services/`** | **Business logic, orchestration** |
| ↳ `user.py` | User CRUD, profile updates |
| ↳ `conversation.py` | Conversation & message management |
| ↳ `message_rating.py` | Message rating CRUD, statistics, export |
| ↳ `file_upload.py` | Chat file upload handling |
| ↳ `file_storage.py` | Local attachment storage (`LocalFileStorage`) |
| ↳ `workspace.py` | Conversation workspace files |
| ↳ `agent_session.py` | Demo PydanticAI WebSocket session (`AI_MODEL=demo`) |
| ↳ `documents/` | Document review runs |
| ↳ `protected_runtime/` | CLI chat, local model and privacy runtime |
| ↳ `monitoring/` | Page monitors and schedules |
| ↳ `office/`, `diagram/` | OfficeCLI and Archify |
| ↳ `pii/` | PII detection and masking, run vaults, file pseudonym copies and VeilKit keysets |
| **`repositories/`** | **Data access layer, database queries** |
| ↳ `user.py` | User queries |
| ↳ `conversation.py` | Conversation queries |
| ↳ `chat_file.py` | Chat file queries |
| ↳ `message_rating.py` | Message rating queries |
| ↳ `document.py`, `monitor.py` | Document run and monitor queries |
| ↳ `file_pseudonym.py` | Room file pseudonym vault queries |
| **`schemas/`** | **Pydantic request/response models** |
| ↳ `user.py` | User schemas |
| ↳ `conversation.py` | Conversation & message schemas |
| ↳ `file.py` | File upload schemas |
| ↳ `message_rating.py` | Message rating schemas |
| **`db/models/`** | **SQLAlchemy 2.0 models** |
| ↳ `user.py` | User model |
| ↳ `conversation.py` | Conversation & message models |
| ↳ `chat_file.py` | Chat file model |
| ↳ `message_rating.py` | Message rating model |
| ↳ `document.py`, `monitor.py` | Document run and monitor models |
| ↳ `file_pseudonym.py` | Encrypted room file pseudonym vault |
| `core/config.py` | Settings via pydantic-settings |
| `core/security.py` | JWT / API key utilities |
| `agents/` | Demo PydanticAI agent and tools |
| `commands/` | Django-style CLI commands |

## Layer Responsibilities

### API Routes (`api/routes/v1/`)
- HTTP request/response handling
- Input validation via Pydantic schemas
- Authentication and authorization checks
- **Never** contains direct DB calls — always delegates to a service

### Services (`services/`)
- Business logic and validation
- Orchestrates one or more repository calls
- Raises domain exceptions (`NotFoundError`, `AlreadyExistsError`, etc.)
- Never commits. The session dependency (`get_db_session`) commits at the end of the request

### Repositories (`repositories/`)
- Database operations only
- No business logic
- Uses `db.flush()` not `commit()` (the dependency-injected session manages transactions)
- Returns domain models

### Schemas (`schemas/`)
- Separate `Create`, `Update`, and `Read` models per entity
- Schemas inherit `BaseSchema` (`from_attributes=True`) for ORM conversion

### Models (`db/models/`)
- SQLAlchemy 2.0 model definitions
- Relationships, indexes, and column defaults live here

## Key Files

- Entry point: `app/main.py`
- Configuration: `app/core/config.py`
- Dependencies: `app/api/deps.py`
- Auth utilities: `app/core/security.py`
- Exception handlers: `app/api/exception_handlers.py`

## Authentication & Authorization

### Authentication Methods

1. **JWT (JSON Web Tokens)** -- Used by the frontend and API clients.
   - Login via `POST /api/v1/auth/login` returns `access_token` + `refresh_token`.
   - Access tokens expire after `ACCESS_TOKEN_EXPIRE_MINUTES` (default 30 min).
   - Refresh tokens expire after `REFRESH_TOKEN_EXPIRE_MINUTES` (default 7 days).
   - The frontend stores tokens as HTTP-only cookies.
   - WebSocket auth uses the `access_token.<JWT>` subprotocol or a cookie from an allowed app origin.

2. **Desktop app session** -- The Electron app signs in a single local user
   and adds a per-launch secret to every request. See
   [Desktop app session](permissions.md#desktop-app-session).

3. **API Key** -- `ValidAPIKey` checks the `X-API-Key` header with
   `secrets.compare_digest`. Only the desktop main process calls the API-key runner routes with it.

### Roles and access

`UserRole` defines `admin` and `user`. Admins pass every role check.
`CurrentUser`, `CurrentAdmin` and `RoleChecker` are described in
[Permissions & Access Control](permissions.md#role-checking), together with the
endpoint access matrix.

The multi-user JWT, admin and demo gallery screens are kept template surfaces.
The desktop navigation does not expose them. See
[ADR 0007](adr/0007-keep-template-surfaces.md).

### IDOR Protection

Conversation and file endpoints enforce ownership at the service layer:
- Conversations pass `user_id=current_user.id` to the service, which filters queries by owner.
- File downloads verify `chat_file.user_id == current_user.id` before returning the file.
- This prevents users from accessing resources belonging to other users.

## File Processing in Chat

`POST /api/v1/files/upload` validates and parses attachments before storing the
original on disk and recording its metadata in `ChatFile`. The chat links that
record to a message when it is sent. The pipeline uses OfficeCLI for Office
text extraction and kordoc for HWP and HWPX. See the
[chat file specification](file-processing.md#chat-file-uploads) for formats,
size limits, failure responses, storage and owner-only downloads.
