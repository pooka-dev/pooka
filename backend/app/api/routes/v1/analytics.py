from typing import Any

from fastapi import APIRouter, status

from app.api.deps import CurrentUser
from app.services.analytics import (
    AnalyticsConsentUpdate,
    AnalyticsService,
    AnalyticsStatus,
    PageViewInput,
)

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("", response_model=AnalyticsStatus)
async def analytics_status(user: CurrentUser) -> Any:
    return AnalyticsService().status()


@router.put("", response_model=AnalyticsStatus)
async def set_analytics_consent(body: AnalyticsConsentUpdate, user: CurrentUser) -> Any:
    return AnalyticsService().set_consent(body.granted)


@router.post("/scope-notice", response_model=AnalyticsStatus)
async def acknowledge_scope_notice(user: CurrentUser) -> Any:
    return AnalyticsService().acknowledge_scope_notice()


@router.post("/page-views", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
async def page_view(body: PageViewInput, user: CurrentUser) -> None:
    AnalyticsService().page_view(body.path)
