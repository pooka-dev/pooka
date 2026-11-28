# How to: Add a New API Endpoint

This example adds a "Notification" endpoint following the repository + service
pattern. Routes **never** contain direct database calls. All data access goes
through a service, which calls repository functions. See
[Code Patterns](../patterns.md) and the
[architecture rules](../../.claude/rules/architecture.md).

## Step-by-Step

### 1. Create the schema (`app/schemas/`)

```python
# app/schemas/notification.py
from uuid import UUID

from pydantic import Field

from app.schemas.base import BaseSchema, TimestampSchema


class NotificationCreate(BaseSchema):
    title: str = Field(max_length=255)
    body: str
    channel: str = Field(default="email", max_length=50)


class NotificationRead(BaseSchema, TimestampSchema):
    id: UUID
    title: str
    body: str
    channel: str
    is_read: bool
```

### 2. Create the database model (`app/db/models/`)

```python
# app/db/models/notification.py
from uuid import UUID, uuid4

from sqlalchemy import Boolean, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class Notification(Base, TimestampMixin):
    __tablename__ = "notifications"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    title: Mapped[str] = mapped_column(String(255))
    body: Mapped[str] = mapped_column(Text)
    channel: Mapped[str] = mapped_column(String(50), default="email")
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)

    def __repr__(self) -> str:
        return f"<Notification(id={self.id}, title={self.title})>"
```

Don't forget to import it in `app/db/models/__init__.py`.

### 3. Create the repository (`app/repositories/`)

Repositories are modules of async functions, not classes. They flush and
refresh. The session dependency commits.

```python
# app/repositories/notification.py
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.notification import Notification


async def create(
    db: AsyncSession, *, title: str, body: str, channel: str
) -> Notification:
    notification = Notification(title=title, body=body, channel=channel)
    db.add(notification)
    await db.flush()
    await db.refresh(notification)
    return notification


async def get_by_id(db: AsyncSession, notification_id: UUID) -> Notification | None:
    return await db.get(Notification, notification_id)


async def list_unread(db: AsyncSession, *, limit: int = 50) -> list[Notification]:
    result = await db.execute(
        select(Notification)
        .where(Notification.is_read.is_(False))
        .order_by(Notification.created_at.desc())
        .limit(limit)
    )
    return list(result.scalars().all())
```

### 4. Create the service (`app/services/`)

```python
# app/services/notification.py
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.db.models.notification import Notification
from app.repositories import notification as notification_repo
from app.schemas.notification import NotificationCreate


class NotificationService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, data: NotificationCreate) -> Notification:
        return await notification_repo.create(
            self.db, title=data.title, body=data.body, channel=data.channel
        )

    async def get_by_id(self, notification_id: UUID) -> Notification:
        notification = await notification_repo.get_by_id(self.db, notification_id)
        if not notification:
            raise NotFoundError(
                message="Notification not found",
                details={"notification_id": str(notification_id)},
            )
        return notification

    async def list_unread(self) -> list[Notification]:
        return await notification_repo.list_unread(self.db)
```

### 5. Register dependency (`app/api/deps.py`)

```python
from app.services.notification import NotificationService


def get_notification_service(db: DBSession) -> NotificationService:
    """Create NotificationService instance with database session."""
    return NotificationService(db)


NotificationSvc = Annotated[NotificationService, Depends(get_notification_service)]
```

### 6. Create the route (`app/api/routes/v1/`)

```python
# app/api/routes/v1/notifications.py
from typing import Any

from fastapi import APIRouter, status

from app.api.deps import CurrentUser, NotificationSvc
from app.schemas.notification import NotificationCreate, NotificationRead

router = APIRouter()


@router.post("", response_model=NotificationRead, status_code=status.HTTP_201_CREATED)
async def create_notification(
    data: NotificationCreate,
    service: NotificationSvc,
    current_user: CurrentUser,
) -> Any:
    return await service.create(data)


@router.get("", response_model=list[NotificationRead])
async def list_unread(
    service: NotificationSvc,
    current_user: CurrentUser,
) -> Any:
    return await service.list_unread()
```

### 7. Register the route

In `app/api/routes/v1/__init__.py`:

```python
from app.api.routes.v1 import notifications

v1_router.include_router(
    notifications.router, prefix="/notifications", tags=["notifications"]
)
```

### 8. Create and apply migration

```bash
make db-migrate    # Enter message: "Add notifications table"
make db-upgrade
```

### 9. Test it

Visit `http://localhost:8000/docs` and try the new endpoint.
