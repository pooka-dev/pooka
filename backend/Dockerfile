
# Build stage
FROM python:3.12-slim AS builder

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

# Install uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy

# Install dependencies
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-install-project --no-dev

# Copy application
COPY . /app

# Install project
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev


# OfficeCLI stage — pinned, checksum-verified Linux binary (Apache-2.0,
# https://github.com/iOfficeAI/OfficeCLI). Override with --build-arg.
FROM python:3.12-slim AS officecli
ARG OFFICECLI_VERSION=v1.0.163
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY scripts/install-officecli.sh /tmp/install-officecli.sh
RUN OFFICECLI_VERSION=$OFFICECLI_VERSION sh /tmp/install-officecli.sh /opt/officecli


# Runtime stage
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

# Copy virtual environment from builder
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app /app

# OfficeCLI is a self-contained .NET binary; it needs ICU for globalization.
RUN apt-get update \
    && ICU_PKG="$(apt-cache search --names-only '^libicu[0-9]+$' | cut -d' ' -f1 | head -n1)" \
    && test -n "$ICU_PKG" || { echo "No libicu package found" >&2; exit 1; } \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "$ICU_PKG" \
    && rm -rf /var/lib/apt/lists/*
COPY --from=officecli /opt/officecli/officecli /usr/local/bin/officecli
# Fail the build, not the first request, if the binary cannot start here.
RUN OFFICECLI_SKIP_UPDATE=1 OFFICECLI_NO_AUTO_INSTALL=1 officecli --version
ENV OFFICECLI_BIN=/usr/local/bin/officecli \
    OFFICECLI_SKIP_UPDATE=1 \
    OFFICECLI_NO_AUTO_INSTALL=1

# Add venv to path
ENV PATH="/app/.venv/bin:$PATH"

# Create non-root user and writable directories
RUN adduser --disabled-password --gecos "" appuser && \
    mkdir -p /app/media/workspaces /app/data /app/chroma_data /app/models_cache && \
    chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import httpx; httpx.get('http://localhost:8000/api/v1/health')" || exit 1

CMD ["python", "-m", "cli.commands", "server", "run", "--host", "0.0.0.0", "--port", "8000"]
