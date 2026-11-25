# Commands Reference

This project provides commands via two interfaces: **Make** targets for common
workflows and a **project CLI** for fine-grained control.

## Make Commands

Run these from the project root directory.

### Quick Start

| Command | Description |
|---------|-------------|
| `make bootstrap` | Start the optional backend container and create the development admin |
| `make install` | Install backend dependencies with uv + pre-commit hooks |

### Development

| Command | Description |
|---------|-------------|
| `make run` | Apply SQLite migrations and start the loopback server with hot reload |
| `make routes` | Show all registered API routes |
| `make test` | Run tests with verbose output |
| `make test-cov` | Run tests with coverage report (HTML + terminal) |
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
| `make db-init` | Create or upgrade the local SQLite file |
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

### Docker (Development)

| Command | Description |
|---------|-------------|
| `make docker-up` | Start all backend services |
| `make docker-down` | Stop all services |
| `make docker-logs` | Follow backend logs |
| `make docker-build` | Build backend images |
| `make docker-shell` | Open shell in app container |
| `make docker-frontend` | Build and start the local frontend in the same stack |
| `make docker-frontend-down` | Stop frontend |
| `make docker-frontend-logs` | Follow frontend logs |
| `make docker-frontend-build` | Build frontend image |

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

## Adding Custom Commands

Commands are auto-discovered from `app/commands/`. Create a new file:

```python
# app/commands/my_command.py
import click
from app.commands import command, success, error

@command("my-command", help="Description of what this does")
@click.option("--name", "-n", required=True, help="Name parameter")
def my_command(name: str):
    """Your command logic here."""
    success(f"Done: {name}")
```

Run it:

```bash
uv run pooka cmd my-command --name test
```

For more details, see `docs/adding_features.md`.
