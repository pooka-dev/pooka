.PHONY: install format lint test run clean help officecli archify kordoc run-demo db-init dev seed bootstrap dev-down dev-logs dev-rebuild dev-frontend docker-clean upgrade upgrade-dry-run upgrade-new-features upgrade-finalize

# The containers are optional local development tools. SQLite migrations run
# before the backend starts and the data volume survives container restarts.
LOCAL_COMPOSE = docker compose -f docker-compose.yml -f docker-compose.frontend.yml

dev:
	$(LOCAL_COMPOSE) up -d --build --wait app
	@echo "API: http://127.0.0.1:8000"
	@echo "First time? Run 'make seed' to create the development admin."

seed:
	@if $(LOCAL_COMPOSE) exec -T app pooka user list | grep -q "admin@example.com"; then \
		echo "Admin already exists"; \
	else \
		$(LOCAL_COMPOSE) exec -T app pooka user create \
			--email admin@example.com --password admin123 --superuser; \
	fi

bootstrap: dev seed

dev-down:
	$(LOCAL_COMPOSE) down

docker-clean:
	@echo "Removing development containers and the local database and media volume."
	$(LOCAL_COMPOSE) down -v --remove-orphans

dev-logs:
	$(LOCAL_COMPOSE) logs -f

dev-rebuild:
	$(LOCAL_COMPOSE) build --no-cache app
	$(LOCAL_COMPOSE) up -d --force-recreate --wait app

dev-frontend:
	$(LOCAL_COMPOSE) up -d --build --wait frontend
	@echo "Frontend: http://127.0.0.1:3000"

quickstart: dev

# === OfficeCLI (document tools) ===
# Pinned, sha256-verified binary into backend/.bin/ (picked up automatically).
# Docker images install their own copy (see backend/Dockerfile).
officecli:
	backend/scripts/install-officecli.sh

# === Archify (diagram tools) ===
# Pinned, sha256-verified package into backend/.bin/archify (needs Node.js 18+).
archify:
	backend/scripts/install-archify.sh

# === kordoc (HWP / HWPX text extraction) ===
kordoc:
	mkdir -p backend/.bin
	@set -e; \
		stage=$$(mktemp -d backend/.bin/kordoc.XXXXXX); \
		trap 'rm -rf "$$stage"' EXIT; \
		cp backend/kordoc/package.json backend/kordoc/package-lock.json backend/kordoc/extract.mjs "$$stage/"; \
		npm ci --prefix "$$stage" --omit=optional --ignore-scripts; \
		"$$stage/node_modules/.bin/kordoc" --version; \
		node --check "$$stage/extract.mjs"; \
		rm -rf backend/.bin/kordoc; \
		mv "$$stage" backend/.bin/kordoc

# Key-free scripted walkthrough of the document + A2UI tools (dev only).
run-demo: db-upgrade
	AI_MODEL=demo uv run --directory backend pooka server run --reload

# === Setup ===
install:
	uv sync --directory backend --dev
	@if git rev-parse --git-dir > /dev/null 2>&1; then \
		uv run --directory backend pre-commit install; \
	else \
		echo "⚠️  Not a git repository - skipping pre-commit install"; \
		echo "   Run 'git init && make install' to set up pre-commit hooks"; \
	fi
	@echo ""
	@echo "✅ Installation complete!"
	@echo ""
	@echo "Next steps:"
	@echo "  • make db-upgrade       # Apply migrations"
	@echo "  • make run              # Start development server"
	@echo ""
	@echo "Note: backend/.env is pre-configured for development"

# === Template upgrade ===
# Pull latest template changes via 3-way merge. `make help` lists the targets.
upgrade:
	uvx fastapi-fullstack@latest upgrade $(ARGS)

upgrade-dry-run:
	uvx fastapi-fullstack@latest upgrade --dry-run $(ARGS)

upgrade-new-features:
	uvx fastapi-fullstack@latest upgrade --with-new-features $(ARGS)

upgrade-finalize:
	uvx fastapi-fullstack@latest upgrade finalize $(ARGS)

# === Code Quality ===
format:
	uv run --directory backend ruff format app tests cli pipeline evals
	uv run --directory backend ruff check app tests cli pipeline evals --fix

lint:
	uv run --directory backend ruff check app tests cli pipeline evals
	uv run --directory backend ruff format app tests cli pipeline evals --check
	uv run --directory backend ty check

# === Testing ===
test:
	uv run --directory backend pytest tests/ -v

# These run the same scenarios as the default pytest/Vitest discovery, one phase at a time.
.PHONY: test-phase-mocks test-phase1 test-phase2
test-phase-mocks: test-phase1 test-phase2

test-phase1 test-phase2: PHASE = $(patsubst test-%,%,$@)
test-phase1 test-phase2:
	cd backend && DEBUG=false uv run pytest -q tests/phase_mocks/test_$(PHASE)*.py
	npm --prefix frontend run test:run -- phase-mocks/$(PHASE).test.tsx

test-cov:
	uv run --directory backend pytest tests/ -v --cov=app --cov=pipeline --cov-report=html --cov-report=term-missing


# === Database ===
db-init: db-upgrade

db-migrate:
	@read -p "Migration message: " msg; \
	uv run --directory backend pooka db migrate -m "$$msg"

db-upgrade:
	uv run --directory backend pooka db upgrade

db-downgrade:
	uv run --directory backend pooka db downgrade

db-current:
	uv run --directory backend pooka db current

db-history:
	uv run --directory backend pooka db history

# === Server ===
run: db-upgrade
	uv run --directory backend pooka server run --reload

routes:
	uv run --directory backend pooka server routes

# === Users ===
create-admin:
	@echo "Creating admin user..."
	uv run --directory backend pooka user create-admin

user-create:
	uv run --directory backend pooka user create

user-list:
	uv run --directory backend pooka user list

# === Docker: Local development aliases ===
docker-up: dev

docker-down: dev-down

docker-logs: dev-logs

docker-build:
	$(LOCAL_COMPOSE) build app

docker-shell:
	$(LOCAL_COMPOSE) exec app /bin/bash

docker-frontend: dev-frontend

docker-frontend-down:
	$(LOCAL_COMPOSE) stop frontend

docker-frontend-logs:
	$(LOCAL_COMPOSE) logs -f frontend

docker-frontend-build:
	$(LOCAL_COMPOSE) build frontend

# === Cleanup ===
clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .ruff_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .ty_cache -exec rm -rf {} + 2>/dev/null || true
	rm -rf htmlcov/ .coverage coverage.xml

# === Help ===
help:
	@echo ""
	@echo "pooka - Available Commands"
	@echo "======================================"
	@echo ""
	@echo "📄 Documents + generative UI:"
	@echo "  make officecli     Install the pinned OfficeCLI binary into backend/.bin/"
	@echo "  make archify       Install the pinned Archify package into backend/.bin/ (Node 18+)"
	@echo "  make kordoc        Install the pinned HWP / HWPX parser into backend/.bin/ (Node 20+)"
	@echo "  make run-demo      Run the backend with the key-free scripted demo model"
	@echo ""
	@echo "🚀 Bootstrap (first-time setup):"
	@echo "  make bootstrap      'make dev' + 'make seed' — full setup from a fresh clone"
	@echo ""
	@echo "  make test-phase-mocks   Run both offline phase suites (test-phase1 or test-phase2 individually)"
	@echo "  npm --prefix frontend run mock:phases  Open the local desktop phase mockups"
	@echo ""
	@echo "Day-to-day dev:"
	@echo "  make dev            Build + start dev stack + apply migrations (idempotent)"
	@echo "  make seed           One-shot admin seed (admin@example.com / admin123)"
	@echo "  make dev-down       Stop dev stack"
	@echo "  make dev-logs       Tail dev container logs"
	@echo "  make dev-rebuild    Force-rebuild backend image"
	@echo "  make docker-clean   Wipe containers + networks + volumes (DESTROYS data)"
	@echo "  make dev-frontend   Start frontend container (after 'make dev')"
	@echo ""
	@echo "Setup (without Docker):"
	@echo "  make install       Install Python deps + pre-commit hooks"
	@echo ""
	@echo "Development:"
	@echo "  make run           Start dev server (with hot reload)"
	@echo "  make test          Run tests"
	@echo "  make lint          Check code quality"
	@echo "  make format        Auto-format code"
	@echo ""
	@echo "Database:"
	@echo "  make db-init       Create or upgrade the local SQLite database"
	@echo "  make db-migrate    Create new migration"
	@echo "  make db-upgrade    Apply migrations"
	@echo "  make db-downgrade  Rollback last migration"
	@echo "  make db-current    Show current migration"
	@echo ""
	@echo "Users:"
	@echo "  make create-admin  Create admin user (for SQLAdmin access)"
	@echo "  make user-create   Create new user (interactive)"
	@echo "  make user-list     List all users"
	@echo ""
	@echo "Docker (Development):"
	@echo "  make docker-up            Start backend services"
	@echo "  make docker-down          Stop all services"
	@echo "  make docker-logs          View backend logs"
	@echo "  make docker-build         Build backend images"
	@echo "  make docker-frontend      Start frontend (separate)"
	@echo "  make docker-frontend-down Stop frontend"
	@echo ""
	@echo "Template upgrade:"
	@echo "  make upgrade-dry-run       Preview template updates (no changes)"
	@echo "  make upgrade               Pull latest template changes (3-way merge)"
	@echo "  make upgrade-new-features  Upgrade + opt into newly added features"
	@echo "  make upgrade-finalize      Bump manifest after resolving conflicts"
	@echo ""
	@echo "Other:"
	@echo "  make routes        Show all API routes"
	@echo "  make clean         Clean cache files"
	@echo ""

.PHONY: desktop desktop-package
desktop:
	cd frontend && npm ci && npm run build
	cd desktop && npm ci && npm start

desktop-package:
	cd frontend && npm ci && npm run build
	cd desktop && npm ci && npm run package
