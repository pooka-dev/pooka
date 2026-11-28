# Local operation

pooka runs on the user's device. The current source checkout starts a
Next.js UI and FastAPI on loopback. `make desktop` builds the frontend and
starts the Electron app. Desktop build, launch and tray instructions are in the [desktop guide](specs/desktop-runtime.md). Installer verification is tracked in
the [현재 사양](specs/README.md).

## Start from source

From the repository root, copy `backend/.env.example` to `backend/.env` if
needed, then run:

```bash
make install
make db-upgrade
make create-admin
make run
```

Start the frontend in a second terminal with `cd frontend && bun install && bun dev`.
Open the [local UI](http://127.0.0.1:3000) or check
[backend readiness](http://127.0.0.1:8000/api/v1/health/ready).
For chat, sign in to Claude Code or Codex on the same computer. For a local production frontend
build over HTTP, set `COOKIE_SECURE=false` when starting it on loopback.

## Data and updates

SQLite defaults to `backend/media/pooka.sqlite3`. To use another file,
set `SQLITE_DB_PATH` before running the app, migration commands and user
management commands. Uploaded originals and conversation workspaces use the
local media directory. Stop the app before copying the database and its
companion files together with the media directory. Run `make db-upgrade` after
updating and before reopening the app. See [configuration](configuration.md#database-sqlite).

## Optional local containers

With Docker Compose, `make dev` starts the backend and applies migrations at
startup. Use `make seed` once to create the development admin, and
`make dev-frontend` to start the UI in the same stack. Both published ports
are bound to loopback. The backend stores SQLite and files in the
`media_data` volume. `make dev-down` stops the stack and retains data.
`make docker-clean` deletes that volume. The `docker-*` targets are aliases and
single-service helpers for the same stack. See
[commands](commands.md#local-containers-optional).

The local Compose backend uses the `development-archify` build target for
diagram testing. The default Docker build and CI use the `release` target,
which excludes the Archify renderer and its artwork.

The frontend container uses Node.js and the checked-in npm lockfile. The source-run frontend is available with Bun
or npm. See the
[현재 사양](specs/README.md).
