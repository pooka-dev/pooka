"""Workspace preview/download routes: headers that keep previews sandboxed."""

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from httpx import AsyncClient

from app.api.deps import get_current_user, get_workspace_service
from app.main import app


@pytest.fixture
def workspace_service():
    service = MagicMock()
    service.preview = AsyncMock(return_value="<html><head></head><body>doc</body></html>")
    service.office = MagicMock(available=True)
    app.dependency_overrides[get_workspace_service] = lambda: service
    app.dependency_overrides[get_current_user] = lambda: MagicMock(id=uuid4())
    yield service
    app.dependency_overrides.pop(get_workspace_service, None)
    app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.anyio
async def test_preview_is_served_in_an_opaque_origin_sandbox(
    client: AsyncClient, workspace_service
) -> None:
    response = await client.get(f"/api/v1/conversations/{uuid4()}/workspace/report.docx/preview")
    assert response.status_code == 200
    csp = response.headers["content-security-policy"]
    assert csp.startswith("sandbox allow-scripts")
    assert "connect-src 'none'" in csp
    assert "allow-same-origin" not in csp
    assert "jsdelivr" not in csp
    assert response.headers["x-frame-options"] == "SAMEORIGIN"
