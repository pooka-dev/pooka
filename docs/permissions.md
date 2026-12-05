# Permissions & Access Control

Multi-user JWT authentication, admin tools, and the public demo gallery are
available through their web routes. Desktop navigation omits those entries.
[ADR 0007](adr/0007-keep-template-surfaces.md)

## Roles

Two roles are defined in `app/db/models/user.py`:

- **admin** -- Full access. Can manage users, view all conversations and
  ratings, read admin statistics and export data.
- **user** -- Standard access. Can chat, manage their own profile, view their
  own conversations and upload files to chat. New users get this role.

Admins implicitly have all user permissions. The `User.has_role()` method
returns `True` for any role if the user is an admin.

## Dependency Aliases

These are defined in `app/api/deps.py` and used throughout the route layer:

| Alias | Resolves To | Access Level |
|-------|------------|--------------|
| `CurrentUser` | `Depends(get_current_user)` | Any authenticated user |
| `CurrentAdmin` | `Depends(RoleChecker(UserRole.ADMIN))` | Admin role required |
| `CurrentSuperuser` | `Depends(get_current_active_superuser)` | Admin role required (legacy alias, unused) |
| `CurrentAppAdmin` | `Depends(_require_app_admin)` | `is_app_admin` flag required (unused) |
| `CurrentUserWS` | `Depends(get_current_user_ws)` | Authenticated WebSocket user |
| `ValidAPIKey` | `Depends(verify_api_key)` | Valid `X-API-Key` header (`/runtime/api-keys/{engine}`) |

## Endpoint Access Matrix

Paths are relative to `/api/v1`. Routers are registered in
`app/api/routes/v1/__init__.py`. In the desktop app every request also needs the
per-launch session header. See [Desktop app session](#desktop-app-session).

### Router summary

| Router file | Prefix | Auth dependency |
|-------------|--------|-----------------|
| `health.py` | `/health`, `/ready` | None |
| `auth.py` | `/auth` | None, except `GET /auth/me` (`CurrentUser`) |
| `users.py` | `/users` | `CurrentUser` for `/me`, `CurrentAdmin` for others, none for avatars |
| `admin_users.py` | `/admin/users` | `CurrentAdmin` |
| `admin_conversations.py` | `/admin/conversations` | `CurrentAdmin` |
| `admin_ratings.py` | `/admin/ratings` | `CurrentAdmin` |
| `admin_stats.py` | `/admin` | `CurrentAdmin` |
| `conversations.py` | `/conversations` | `CurrentUser`, `CurrentAdmin` for export and admin list, none for share tokens |
| `public_demos.py` | `/demos` | None |
| `agent.py` | `/agent/models`, `/ws/agent` | None for models, `CurrentUserWS` for the WebSocket |
| `files.py` | `/files` | `CurrentUser` |
| `workspace.py` | `/conversations/{id}/workspace` | `CurrentUser` |
| `documents.py` | `/conversations/{id}/documents` | `CurrentUser` plus conversation ownership |
| `file_pseudonyms.py` | `/conversations/{room}/file-pseudonyms` | `CurrentUser` plus conversation ownership |
| `monitors.py` | `/conversations/{room}/monitors`, `/attention`, `/schedules/missed` | `CurrentUser` |
| `runtime.py` | `/runtime` | `CurrentUser`; `ValidAPIKey` for `PUT`/`DELETE /runtime/api-keys/{engine}` |
| `analytics.py` | `/analytics` | `CurrentUser` |
| `storage.py` | `/storage` | `CurrentUser` |
| `pages.py` | `/pages` | `CurrentUser` |
| `me_slash_commands.py` | `/me/slash-commands` | `CurrentUser` |

### Authentication

| Endpoint | Method | Admin | User | Unauthenticated | Notes |
|----------|--------|-------|------|-----------------|-------|
| `/auth/login` | POST | Y | Y | Y | Returns JWT tokens |
| `/auth/register` | POST | Y | Y | Y | Creates new user account |
| `/auth/refresh` | POST | Y | Y | Y | Requires valid refresh token in the body |
| `/auth/logout` | POST | Y | Y | Y | No-op. Clients drop their tokens |
| `/auth/me` | GET | Y | Y | -- | Current user |

### Users

| Endpoint | Method | Admin | User | Notes |
|----------|--------|-------|------|-------|
| `/users/me` | GET | Y | Y | Own profile |
| `/users/me` | PATCH | Y | Y | Own profile; non-admins cannot change role |
| `/users/me/avatar` | POST | Y | Y | Upload own avatar image |
| `/users/avatar/{user_id}` | GET | Y | Y | Public avatar access (no auth) |
| `/users` | GET | Y | -- | List all users (admin only) |
| `/users/{id}` | GET | Y | -- | View any user (admin only) |
| `/users/{id}` | PATCH | Y | -- | Update any user including role (admin only) |
| `/users/{id}` | DELETE | Y | -- | Delete any user (admin only) |
| `/admin/users` | GET | Y | -- | Admin user list |
| `/admin/users/{id}` | GET, PATCH, DELETE | Y | -- | Admin user management |
| `/admin/users/{id}/impersonate` | POST | Y | -- | Sign in as another user |

### AI Agent

| Endpoint | Method | Admin | User | Notes |
|----------|--------|-------|------|-------|
| `/agent/models` | GET | Y | Y | Lists the CLI chat models (no auth) |
| `/ws/agent` | WS | Y | Y | Demo PydanticAI agent. Closes with 1008 unless `AI_MODEL=demo` in `local` or `development` |

### Conversations

| Endpoint | Method | Admin | User | Notes |
|----------|--------|-------|------|-------|
| `/conversations` | GET | Y | Y | Own conversations only (filtered by user_id) |
| `/conversations` | POST | Y | Y | Create new conversation |
| `/conversations/{id}` | GET | Y | Y | Own or shared conversations only (IDOR protection) |
| `/conversations/{id}` | PATCH | Y | Y | Update title / archived status |
| `/conversations/{id}` | DELETE | Y | Y | Delete own conversation |
| `/conversations/{id}/archive` | POST | Y | Y | Archive own conversation |
| `/conversations/{id}/messages` | GET | Y | Y | List messages in own conversation |
| `/conversations/{id}/messages` | POST | Y | Y | Add message to own conversation |
| `/conversations/{id}/shares` | GET, POST | Y | Y | List or create shares of own conversation |
| `/conversations/{id}/shares/{share_id}` | DELETE | Y | Y | Revoke a share |
| `/conversations/shared-with-me` | GET | Y | Y | Conversations shared with the current user |
| `/conversations/shared/{token}` | GET | Y | Y | Public share token (no auth) |
| `/conversations/export` | GET | Y | -- | Export all conversations (admin only) |
| `/conversations/admin-list` | GET | Y | -- | List all conversations (admin only) |
| `/demos`, `/demos/{id}` | GET | Y | Y | Public demo gallery (no auth) |

### Message Ratings

| Endpoint | Method | Admin | User | Notes |
|----------|--------|-------|------|-------|
| `/conversations/{id}/messages/{msg_id}/rate` | POST | Y | Y | Rate/update a message (like/dislike) |
| `/conversations/{id}/messages/{msg_id}/rate` | DELETE | Y | Y | Remove own rating |
| `/admin/ratings` | GET | Y | -- | List all ratings with filters (admin only) |
| `/admin/ratings/summary` | GET | Y | -- | Aggregated statistics (admin only) |
| `/admin/ratings/export` | GET | Y | -- | Export ratings JSON/CSV (admin only) |
| `/admin/conversations` | GET | Y | -- | List all conversations (admin only) |
| `/admin/conversations/{id}` | GET | Y | -- | Read any conversation (admin only) |
| `/admin/conversations/{id}/demo` | PATCH | Y | -- | Add or remove a conversation from the demo gallery |
| `/admin/stats`, `/admin/stripe-events` | GET | Y | -- | Admin statistics (admin only) |

### Files and workspace

| Endpoint | Method | Admin | User | Notes |
|----------|--------|-------|------|-------|
| `/files/upload` | POST | Y | Y | Upload file for chat |
| `/files/{id}` | GET | Y | Y | Download own files only (ownership check) |
| `/files/{id}/info` | GET | Y | Y | File metadata for own files only |
| `/conversations/{id}/workspace` | GET | Y | Y | List workspace files |
| `/conversations/{id}/workspace/{name}` | GET | Y | Y | Download a workspace file |
| `/conversations/{id}/workspace/{name}/preview` | GET | Y | Y | Preview a workspace file |

### Desktop features

All of these require `CurrentUser`. Room-scoped routes check that the
conversation belongs to the user.

| Endpoint prefix | Purpose |
|-----------------|---------|
| `/conversations/{id}/documents/...` | Document review runs and image redactions. [Document review](specs/document-review.md) |
| `/conversations/{room}/file-pseudonyms/...` | Pseudonymized file copies and restore. [Protected execution](specs/protected-runtime.md#파일-가명-사본과-복원) |
| `/conversations/{room}/monitors/...` | Page monitors and schedules |
| `/attention`, `/schedules/missed` | Rooms that need attention and schedules missed while the app was closed |
| `/runtime/...` | CLI chat, API-key runners, runner installers, default models, runtime doctor, aliases and the local model. [Protected execution](specs/protected-runtime.md) |
| `/storage` | Storage usage and limit |
| `/pages` | Saved pages |
| `/me/slash-commands/...` | The user's slash commands |

### Health

| Endpoint | Method | Admin | User | Unauthenticated | Notes |
|----------|--------|-------|------|-----------------|-------|
| `/health`, `/health/live`, `/health/ready`, `/ready` | GET | Y | Y | Y | No auth required |

## How It Works

### JWT Flow

1. User sends credentials to `POST /auth/login`.
2. Server validates credentials, returns `access_token` + `refresh_token`.
3. Client includes `Authorization: Bearer <access_token>` on subsequent requests.
   The Next.js frontend keeps the tokens in HTTP-only cookies and adds the
   header from its server-side route handlers.
4. `get_current_user` dependency extracts the JWT, verifies it, loads the user.
5. If the token is expired, the client uses `POST /auth/refresh` to get a new one.

WebSockets use `get_current_user_ws`. It reads the token from an
`access_token.<JWT>` subprotocol, or from the `access_token` cookie when the
origin is in `CORS_ORIGINS` or `FRONTEND_URL`.

### Desktop app session

The Electron app (`desktop/main.cjs`) starts the backend through
`desktop/sidecar.py` on a random loopback port. It generates a per-launch secret
and passes it as `AGENT_KIT_SESSION`.

- The sidecar runs migrations, then finds or creates the single local user
  `desktop@pooka.example` with the `user` role. It issues an access and refresh
  JWT for that user and reports them to Electron.
- The sidecar wraps the app in an ASGI guard. Any HTTP request without a
  matching `x-agent-kit-session` header gets 403. A WebSocket closes with 1008.
- Electron stores the two JWTs as HTTP-only, `SameSite=Strict` cookies in a
  launch-only session partition. No login screen is involved.
- The Next.js server adds the secret to its backend calls through
  `frontend/src/lib/desktop-backend-fetch.ts`. Electron adds a separate
  per-launch token for the UI server (`desktop/web.cjs`) and the backend secret
  for `/api/v1/ws/agent`. It cancels requests to other origins.

`SECRET_KEY` is the random `signing-key` file in the app data directory, and
`API_KEY` is derived from it. Tokens signed on one device do not verify on
another. See [desktop behavior](specs/desktop-runtime.md).

### Role Checking

`RoleChecker` is a callable class that wraps `get_current_user`:

```python
class RoleChecker:
    def __init__(self, required_role: UserRole) -> None:
        self.required_role = required_role

    async def __call__(self, user: Annotated[User, Depends(get_current_user)]) -> User:
        if not user.has_role(self.required_role):
            raise AuthorizationError(
                message=f"Role '{self.required_role.value}' required for this action"
            )
        return user
```

Routes use the aliases, not `RoleChecker` directly:

```python
# Any authenticated user
@router.get("/profile")
async def profile(current_user: CurrentUser) -> Any: ...


# Admin only
@router.get("/all-users")
async def list_users(current_user: CurrentAdmin) -> Any: ...
```

`User.has_role()` returns `True` if:
- The user's role matches the required role, OR
- The user is an admin (admin has all permissions).

### IDOR Protection

Resources owned by users (conversations, files) are protected at the service
layer. The service receives the current user's ID from the route and uses it
to filter queries:

```python
# In conversation route
items, total = await service.list_conversations(user_id=current_user.id, ...)

# In file route
chat_file = await file_upload_svc.get_user_file(file_id, current_user.id)
# Raises NotFoundError if user_id doesn't match
```

### API Key Authentication

`verify_api_key` (alias `ValidAPIKey`) validates the `X-API-Key` header
(configurable via `API_KEY_HEADER`) against `API_KEY` with constant-time
comparison. Only the API-key runner routes depend on it.

## Creating Users

### Via CLI

```bash
# Create a regular user
uv run pooka user create --email user@example.com --password secret

# Create an admin user
uv run pooka user create-admin --email admin@example.com --password secret

# Change user role
uv run pooka user set-role user@example.com --role admin
```

### Via Make

```bash
make create-admin    # Interactive admin creation
make user-create     # Interactive user creation
make user-list       # List all users
```

### Via Bootstrap

```bash
make bootstrap       # Starts the backend container and creates admin@example.com / admin123
```
