---
description: Testing standards, fixtures, async test patterns
globs: ["backend/tests/**/*.py", "tests/**/*.py", "**/test_*.py", "**/conftest.py"]
---

# Testing

## Running Tests

```bash
cd backend
uv run pytest                              # all tests
uv run pytest tests/test_file.py -v        # single file
uv run pytest -k "test_name" -v            # by name
uv run pytest --cov=app                    # with coverage
```

## Structure

- Route tests go in `tests/api/test_<router>.py`; other tests sit flat as `tests/test_<area>.py`
- Offline phase suites: backend in `tests/phase_mocks/`, frontend in `frontend/phase-mocks/` (both run by `make test-phase1` / `test-phase2`); synthetic inputs in `tests/fixtures/`
- Shared fixtures in `tests/conftest.py`: `mock_db_session`, `client` (httpx `AsyncClient`), `api_key_headers`, `sqlite_db_path`, `run_alembic`

## Naming

```python
# test_<action>_<scenario>_<expected_result>
def test_create_user_with_duplicate_email_raises_already_exists_error
def test_get_conversation_not_found_raises_not_found_error
def test_list_conversations_returns_only_user_owned
```

## Fixtures

```python
@pytest.fixture
def user_service(mock_db_session: AsyncMock) -> UserService:
    return UserService(mock_db_session)


@pytest.fixture
def test_user() -> User:
    return User(id=uuid4(), email="test@example.com", hashed_password="hashed")
```

## Async Tests

Async tests use anyio (`@pytest.mark.anyio`), not pytest-asyncio. Patch the repository module the service imports:

```python
@pytest.mark.anyio
async def test_get_user_by_id(user_service: UserService, test_user: User):
    with patch("app.services.user.user_repo") as repo:
        repo.get_by_id = AsyncMock(return_value=test_user)
        result = await user_service.get_by_id(test_user.id)
    assert result.email == test_user.email
```

## API Tests

Use the `client` fixture (`httpx.AsyncClient` over `ASGITransport`), not `TestClient`:

```python
@pytest.mark.anyio
async def test_health_check(client: AsyncClient):
    response = await client.get(f"{settings.API_V1_STR}/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"
```

## Exception Testing

```python
@pytest.mark.anyio
async def test_get_user_not_found(user_service: UserService):
    with patch("app.services.user.user_repo") as repo:
        repo.get_by_id = AsyncMock(return_value=None)
        with pytest.raises(NotFoundError):
            await user_service.get_by_id(uuid4())
```

## Rules

- Each test is independent — no shared mutable state
- Use plain `assert` (pytest rewrites for detailed output)
- One logical assertion per test (multiple asserts are fine if testing one behavior)
- Use factory fixtures for test data, not raw dicts
