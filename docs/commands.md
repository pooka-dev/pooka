# Commands Reference

This project provides commands via two interfaces: **Make** targets for common
workflows and a **project CLI** for fine-grained control.

## Make Commands

Run these from the project root directory.

### Quick Start

| Command | Description |
|---------|-------------|
| `make install` | Install backend dependencies with uv + pre-commit hooks |
| `make bootstrap` | `make dev` + `make seed`: start the optional backend container and create the development admin |
| `make quickstart` | Alias for `make dev` (does not create the admin) |
| `make help` | Print a categorized list of targets |

### Desktop app

| Command | Description |
|---------|-------------|
| `make desktop` | Build the Next.js frontend with npm, then start the Electron app |
| `make desktop-package` | Build the frontend and package the Electron app with electron-builder |

See [desktop behavior](specs/desktop-runtime.md) for launch, tray and data paths.

### Development

| Command | Description |
|---------|-------------|
| `make run` | Apply SQLite migrations and start the loopback server with hot reload |
| `make routes` | Show all registered API routes |
| `make test` | Run tests with verbose output |
| `make test-cov` | Run tests with coverage report (HTML + terminal) |
| `make test-phase1` / `make test-phase2` | Run one phase of the offline backend and frontend phase-mock scenarios |
| `make test-phase-mocks` | Run both phase-mock suites |
| `make format` | Auto-format code with ruff |
| `make lint` | Lint and type-check code (ruff + ty) |
| `make clean` | Remove cache files (__pycache__, .pytest_cache, etc.) |

### Documents and diagrams

| Command | Description |
|---------|-------------|
| `make officecli` | Install the pinned OfficeCLI binary for Office documents |
| `make kordoc` | Install the pinned HWP/HWPX text extractor (Node.js 20+ and npm) |
| `make archify` | Install the pinned Archify diagram renderer (Node.js 18+) |
| `make run-demo` | Run the backend with a scripted, key-free model in `local` or `development` |

For `pooka cmd archify-mcp` and the optional MCP dependency, see
[Local CLI agents](integration.md#local-cli-agents).

### Database

| Command | Description |
|---------|-------------|
| `make db-init` | Alias for `make db-upgrade`: create or upgrade the local SQLite file |
| `make db-migrate` | Create new migration (prompts for message) |
| `make db-upgrade` | Apply pending migrations |
| `make db-downgrade` | Rollback last migration |
| `make db-current` | Show current migration revision |
| `make db-history` | Show full migration history |

### Users

| Command | Description |
|---------|-------------|
| `make create-admin` | Create admin user (interactive) |
| `make user-create` | Create new user (interactive) |
| `make user-list` | List all users |

### Local containers (optional)

The `dev*` targets are the primary names. The `docker-*` targets are aliases
or single-service helpers on the same Compose stack
(`docker-compose.yml` + `docker-compose.frontend.yml`).

| Command | Description |
|---------|-------------|
| `make dev` | Build and start the backend container and wait until it is healthy. Migrations run at startup |
| `make seed` | Create the development admin (`admin@example.com` / `admin123`) if it does not exist |
| `make dev-frontend` | Build and start the frontend container |
| `make dev-logs` | Follow logs for the stack |
| `make dev-rebuild` | Rebuild the backend image without cache and recreate the container |
| `make dev-down` | Stop the stack and keep the data volume |
| `make docker-clean` | Stop the stack and **delete** the database and media volume |

| Alias / helper | Same as / Description |
|----------------|-----------------------|
| `make docker-up` | `make dev` |
| `make docker-down` | `make dev-down` |
| `make docker-logs` | `make dev-logs` |
| `make docker-frontend` | `make dev-frontend` |
| `make docker-build` | Build the backend image |
| `make docker-shell` | Open a shell in the backend container |
| `make docker-frontend-down` | Stop the frontend container |
| `make docker-frontend-logs` | Follow frontend logs |
| `make docker-frontend-build` | Build the frontend image |

## Project CLI

All project CLI commands are invoked via:

```bash
cd backend
uv run pooka <group> <command> [options]
```

### Server Commands

```bash
uv run pooka server run              # Start the migrated loopback backend
uv run pooka server run --reload     # With hot reload
uv run pooka server run --port 9000  # Custom port
uv run pooka server routes           # Show all registered routes
```


### Database Commands

```bash
uv run pooka db init                  # Run all migrations
uv run pooka db migrate -m "message"  # Create new migration
uv run pooka db upgrade               # Apply pending migrations
uv run pooka db upgrade --revision e3f  # Upgrade to specific revision
uv run pooka db downgrade             # Rollback last migration
uv run pooka db downgrade --revision base  # Rollback to start
uv run pooka db current               # Show current revision
uv run pooka db history               # Show migration history
```

### User Commands

```bash
# Create user (interactive prompts for email/password)
uv run pooka user create

# Create user non-interactively
uv run pooka user create --email user@example.com --password secret

# Create user with specific role
uv run pooka user create --email admin@example.com --password secret --role admin

# Create user with superuser flag
uv run pooka user create --email admin@example.com --password secret --superuser

# Create admin (shortcut)
uv run pooka user create-admin --email admin@example.com --password secret

# Change user role
uv run pooka user set-role user@example.com --role admin

# List all users
uv run pooka user list
```

### Custom Commands

Custom commands are auto-discovered from `app/commands/`. Run them via:

```bash
uv run pooka cmd <command-name> [options]
```

| Command | Purpose |
| --- | --- |
| `archify-mcp` | Serve the local Archify tools over MCP stdio for a CLI agent |
| `cleanup` | Delete records older than `--days` (default 90); `--dry-run` previews, `--force` skips the prompt |
| `hello` | Example command used by the guide below |
| `install-korean-ner` | Install and verify the optional pinned KoELECTRA Korean PII model (`--destination`) |
| `pii-proxy` | Serve the protected text-only terminal proxy on loopback (`--port`, default 8893) |
| `seed` | Create sample data (`--count`, `--clear`, `--dry-run`, `--users/--no-users`) (unrelated to `make seed`, which creates the development admin in the container) |

## Adding Custom Commands

Commands are auto-discovered from `app/commands/`. Create a new file:

```python
# app/commands/my_command.py
import click

from app.commands import command, success


@command("my-command", help="Description of what this does")
@click.option("--name", "-n", required=True, help="Name parameter")
def my_command(name: str) -> None:
    """Your command logic here."""
    success(f"Done: {name}")
```

Run it:

```bash
uv run pooka cmd my-command --name test
```

`app/commands/example.py` is a working example. `success()` and `error()` in
`app/commands/__init__.py` print colored status lines.
