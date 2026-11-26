# Code Patterns

## Dependency Injection

Inject dependencies through the `Annotated` aliases in `app/api/deps.py`. Route
signatures do not call `Depends()` directly:

```python
from typing import Any

from fastapi import Query

from app.api.deps import ConversationSvc, CurrentUser
from app.schemas.conversation import ConversationList


@router.get("", response_model=ConversationList)
async def list_conversations(
    conversation_service: ConversationSvc,
    current_user: CurrentUser,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
) -> Any:
    items, total = await conversation_service.list_conversations(
        user_id=current_user.id, skip=skip, limit=limit
    )
    return ConversationList(items=items, total=total)
```

> **Important:** Routes never contain direct database calls. All data access
> goes through a service, which in turn calls repository functions.

Common aliases in `app/api/deps.py`:
- `DBSession` - Database session from `get_db_session`
- `CurrentUser` - Authenticated user (raises 401 if the token is missing or invalid)
- `CurrentAdmin` - Authenticated user with the admin role
- `CurrentUserWS` - Authenticated user for WebSocket routes
- `ValidAPIKey` - API key from the configured header
- Service aliases such as `UserSvc`, `ConversationSvc`, `FileUploadSvc` and `WorkspaceSvc`

See [permissions.md](permissions.md) for the auth dependencies.

## Service Layer Pattern

A service class receives a DB session and calls repository functions. Services
are the **only** layer that raises domain exceptions.

```python
from app.repositories import conversation_repo


class ConversationService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_conversation(self, data: ConversationCreate) -> Conversation:
        return await conversation_repo.create_conversation(
            self.db, user_id=data.user_id, title=data.title
        )

    async def get_conversation(self, conversation_id: UUID) -> Conversation:
        conversation = await conversation_repo.get_conversation_by_id(
            self.db, conversation_id
        )
        if not conversation:
            raise NotFoundError(
                message="Conversation not found",
                details={"conversation_id": str(conversation_id)},
            )
        return conversation
```

Examples: `UserService`, `ConversationService`, `FileUploadService` and
`MessageRatingService`. File bytes go through a storage backend
(`LocalFileStorage` from `get_file_storage()` in `app/services/file_storage.py`),
which is not a DB service.

## Repository Layer Pattern

Repositories are modules of stateless async functions in `app/repositories/`.
They contain **no** business logic and use `flush()` instead of `commit()`.
The session dependency commits the transaction:

```python
async def get_conversation_by_id(
    db: AsyncSession, conversation_id: UUID
) -> Conversation | None:
    return await db.get(Conversation, conversation_id)


async def create_conversation(
    db: AsyncSession, *, user_id: UUID | None = None, title: str | None = None
) -> Conversation:
    conversation = Conversation(user_id=user_id, title=title)
    db.add(conversation)
    await db.flush()  # Not commit. The session dependency owns the transaction.
    await db.refresh(conversation)
    return conversation
```

Services import them as modules: `from app.repositories import conversation_repo`.

## Exception Handling

Use domain exceptions in services:

```python
from app.core.exceptions import AlreadyExistsError, NotFoundError

if not conversation:
    raise NotFoundError(
        message="Conversation not found",
        details={"conversation_id": str(conversation_id)},
    )

if await user_repo.get_by_email(self.db, email):
    raise AlreadyExistsError(
        message="Email already registered",
        details={"email": email},
    )
```

Exception handlers convert these to HTTP responses automatically.

## Schema Patterns

Schemas inherit `BaseSchema` from `app/schemas/base.py` and use separate
models per operation:

```python
# Base with shared fields
class UserBase(BaseSchema):
    email: EmailStr = Field(max_length=255)
    full_name: str | None = Field(default=None, max_length=255)


# For creation (input)
class UserCreate(UserBase):
    password: str = Field(min_length=8, max_length=128)


# For updates (all optional)
class UserUpdate(BaseSchema):
    email: EmailStr | None = Field(default=None, max_length=255)
    full_name: str | None = Field(default=None, max_length=255)


# For responses (with DB fields)
class UserRead(UserBase, TimestampSchema):
    id: UUID
```

## Frontend Patterns

### Authentication (HTTP-only cookies)

```typescript
import { useAuth } from '@/hooks/use-auth';

function Component() {
    const { user, isAuthenticated, login, logout } = useAuth();
}
```

### State Management (Zustand)

```typescript
import { useAuthStore } from '@/stores/auth-store';

const { user, setUser, logout } = useAuthStore();
```

### WebSocket Chat

```typescript
import { useChat } from '@/hooks/use-chat';

function ChatPage() {
    const { messages, sendMessage, isProcessing } = useChat();
}
```
