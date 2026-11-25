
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


# Archify stage — pinned, checksum-verified package (Apache-2.0,
# https://github.com/tt-a1i/archify). Runs on Node.js; no browser needed.
FROM python:3.12-slim AS archify
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY scripts/install-archify.sh /tmp/install-archify.sh
RUN sh /tmp/install-archify.sh /opt


# kordoc stage — pin the HWP/HWPX parser and its dependencies with the npm lockfile.
# Share this Node runtime with Archify. Text extraction needs no OCR dependencies.
FROM node:22-bookworm-slim AS kordoc
WORKDIR /opt/kordoc
COPY kordoc/package.json kordoc/package-lock.json ./
RUN npm ci --omit=optional --ignore-scripts
COPY kordoc/extract.mjs ./


# Runtime stage
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

# Copy virtual environment from builder
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app /app

# ICU for OfficeCLI globalization and libatomic for the copied Node runtime.
RUN apt-get update \
    && ICU_PKG="$(apt-cache search --names-only '^libicu[0-9]+$' | cut -d' ' -f1 | head -n1)" \
    && test -n "$ICU_PKG" || { echo "No libicu package found" >&2; exit 1; } \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "$ICU_PKG" libatomic1 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=officecli /opt/officecli/officecli /usr/local/bin/officecli
# Fail the build, not the first request, if the binary cannot start here.
RUN OFFICECLI_SKIP_UPDATE=1 OFFICECLI_NO_AUTO_INSTALL=1 officecli --version
ENV OFFICECLI_BIN=/usr/local/bin/officecli \
    OFFICECLI_SKIP_UPDATE=1 \
    OFFICECLI_NO_AUTO_INSTALL=1

# Run Archify and kordoc on the same Node.js runtime.
COPY --from=kordoc /usr/local/bin/node /usr/local/bin/node
COPY --from=kordoc /usr/local/LICENSE /usr/local/share/licenses/node/LICENSE
COPY --from=kordoc /opt/kordoc /opt/kordoc
ENV KORDOC_DIR=/opt/kordoc
RUN "$KORDOC_DIR/node_modules/.bin/kordoc" --version && node --check "$KORDOC_DIR/extract.mjs"
COPY --from=archify /opt/archify /opt/archify
# Fail the build, not the first request, if Node cannot render a diagram here.
RUN node -e 'process.exit(+process.versions.node.split(".")[0] >= 20 ? 0 : 1)' \
    && cd /tmp && ARCHIFY_UPDATE_CHECK_DISABLED=1 node /opt/archify/bin/archify.mjs deliver architecture \
       /opt/archify/examples/web-app.architecture.json /tmp/archify-check.html --json --quality standard >/dev/null \
    && rm -f /tmp/archify-check.*
ENV ARCHIFY_DIR=/opt/archify \
    ARCHIFY_UPDATE_CHECK_DISABLED=1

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
    CMD python -c "import httpx; httpx.get('http://127.0.0.1:8000/api/v1/health/ready').raise_for_status()" || exit 1

CMD ["sh", "-c", "pooka db upgrade && exec pooka server run --host 0.0.0.0"]
