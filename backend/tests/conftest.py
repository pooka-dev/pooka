"""Test configuration and fixtures.

Uses anyio for async testing instead of pytest-asyncio.
This allows using the same async primitives that Starlette uses internally.
See: https://anyio.readthedocs.io/en/stable/testing.html
"""

import io
import os
import subprocess
import sys
from collections.abc import AsyncGenerator, Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock
from zipfile import ZipFile

import lxml.etree as etree
import pytest
from httpx import ASGITransport, AsyncClient


def pytest_configure(config: pytest.Config) -> None:
    """Keep import-time settings and SQLite engine creation inside this test session."""
    profile = TemporaryDirectory(prefix="pooka-pytest-")
    config.add_cleanup(profile.cleanup)
    env = pytest.MonkeyPatch()
    config.add_cleanup(env.undo)
    env.setenv("ORT_DISABLE_TELEMETRY", "1")
    env.setenv("MEDIA_DIR", profile.name)
    env.setenv("SQLITE_DB_PATH", str(Path(profile.name) / "pooka.sqlite3"))


@pytest.fixture
def workbook_with_empty_core_authors() -> bytes:
    path = Path(__file__).parent / "fixtures" / "documents" / "master.xlsx"
    output = io.BytesIO()
    with ZipFile(path) as source, ZipFile(output, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name == "docProps/core.xml":
                root = etree.fromstring(data)
                for node in root.iter(
                    "{http://purl.org/dc/elements/1.1/}creator",
                    "{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}lastModifiedBy",
                ):
                    node.text = None
                data = etree.tostring(root, encoding="UTF-8")
            target.writestr(name, data)
    return output.getvalue()


@pytest.fixture
def anyio_backend() -> str:
    """Specify the async backend for anyio tests.

    Options: "asyncio" or "trio". We use asyncio since that's what uvicorn uses.
    """
    return "asyncio"


@pytest.fixture
def sqlite_db_path(tmp_path: Path) -> Path:
    return tmp_path / "runtime" / "pooka.sqlite3"


@pytest.fixture
def run_alembic(sqlite_db_path: Path) -> Callable[..., str]:
    """Run migrations against a temporary file, even if the app has a configured DB."""
    backend_dir = Path(__file__).resolve().parents[1]
    env = {**os.environ, "SQLITE_DB_PATH": str(sqlite_db_path)}

    def run(*args: str) -> str:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=backend_dir,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 0, f"alembic {' '.join(args)} failed:\n{result.stderr}"
        return result.stdout

    return run


@pytest.fixture
async def mock_db_session() -> AsyncGenerator[AsyncMock, None]:
    """Create a mock database session for testing."""
    mock = AsyncMock()
    mock.execute = AsyncMock()
    mock.commit = AsyncMock()
    mock.rollback = AsyncMock()
    mock.close = AsyncMock()
    yield mock


@pytest.fixture
async def client(
    mock_db_session,
) -> AsyncGenerator[AsyncClient, None]:
    """Async HTTP client for testing.

    Uses HTTPX AsyncClient with ASGITransport instead of Starlette's TestClient.
    This allows proper async testing without thread pool overhead.
    """
    from app.api.deps import get_db_session
    from app.main import app

    # Override dependencies for testing
    app.dependency_overrides[get_db_session] = lambda: mock_db_session

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as ac:
        yield ac

    # Clear overrides after test
    app.dependency_overrides.clear()


@pytest.fixture
def api_key_headers() -> dict[str, str]:
    """Headers with valid API key."""
    from app.core.config import settings

    return {settings.API_KEY_HEADER: settings.API_KEY}


# Note: For integration tests requiring authenticated users,
# use dependency overrides with mock users instead of test_user fixture.
# See tests/api/test_auth.py and tests/api/test_users.py for examples.


@pytest.fixture(autouse=True)
def _isolated_office_workspaces(tmp_path_factory, monkeypatch):
    """Keep document workspaces created during tests out of ./media."""
    from app.core.config import settings
    from app.services.diagram import facade as diagram_facade
    from app.services.office import facade

    monkeypatch.setattr(settings, "OFFICE_WORKSPACE_DIR", tmp_path_factory.mktemp("workspaces"))
    facade.get_office_service.cache_clear()
    diagram_facade.get_diagram_service.cache_clear()
    yield
    facade.get_office_service.cache_clear()
    diagram_facade.get_diagram_service.cache_clear()


@pytest.fixture(autouse=True)
def _isolated_home(tmp_path_factory, monkeypatch):
    """Keep chat workspaces (`~/pooka`) and CLI config discovery off the developer's home."""
    # Only Path.home(): runtime lookups that read $HOME directly (browsers, tools) stay intact.
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))


@pytest.fixture(autouse=True)
def _fixed_cli_search_path(monkeypatch):
    """A missing CLI must not make tests read the developer's login shell or change PATH."""
    from pipeline.runtime import executables

    monkeypatch.setattr(executables, "refresh_search_path", lambda: False)
