# Testing Guide

## Running Tests

```bash
cd backend

# Run all tests
pytest

# Run with coverage
pytest --cov=app --cov-report=term-missing

# Run specific test file
pytest tests/api/test_health.py -v

# Run specific test
pytest tests/api/test_health.py::test_health_check -v

# Run only unit tests
pytest tests/unit/

# Run only integration tests
pytest tests/integration/

# Run with verbose output
pytest -v

# Stop on first failure
pytest -x
```

## Test Structure

```
tests/
├── conftest.py          # Shared fixtures
├── api/                 # API endpoint tests
│   ├── test_health.py
│   └── test_auth.py
├── unit/                # Unit tests (services, utils)
│   └── test_services.py
└── integration/         # Integration tests
    └── test_db.py
```

## Key Fixtures (`conftest.py`)

```python
# Database session for tests
@pytest.fixture
async def db_session():
    async with async_session() as session:
        yield session
        await session.rollback()

# Test client
@pytest.fixture
def client():
    return TestClient(app)

# Authenticated client
@pytest.fixture
async def auth_client(client, test_user):
    token = create_access_token(test_user.id)
    client.headers["Authorization"] = f"Bearer {token}"
    return client
```

## Writing Tests

### API Endpoint Test
```python
def test_health_check(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"
```

### Service Test
```python
async def test_create_item(db_session):
    service = ItemService(db_session)
    item = await service.create(ItemCreate(name="Test"))
    assert item.name == "Test"
```

### Test with Authentication
```python
def test_protected_endpoint(auth_client):
    response = auth_client.get("/api/v1/users/me")
    assert response.status_code == 200
```

## Frontend Tests

```bash
cd frontend

# Run unit tests
bun test

# Run with watch mode
bun test --watch

# Run E2E tests
bun test:e2e

# Run E2E in headed mode (see browser)
bun test:e2e --headed
```

## Product Workbench E2E

The `test-frontend` CI job runs the product workbench scenarios in Chromium.
It starts FastAPI and a production Next.js build on loopback with a disposable
SQLite database, media directory and demo model. The tests create their own
users and run `e2e/workbench.spec.ts` without the shared browser login setup.

## Test Database

Tests don't hit a real database. The `client` fixture in `tests/conftest.py` overrides
`get_db_session` with a mocked async session (`AsyncMock`) via FastAPI's
`app.dependency_overrides`, to isolate route and service logic:

- `mock_db_session` — an `AsyncMock` standing in for `AsyncSession` (`execute`, `commit`, `rollback`, `close`)
- Overrides are registered before each test and cleared afterwards
- Assert against the mock's calls, or stub `execute(...)` return values for the path under test

For tests that need to exercise real SQL, instantiate your own async engine/session
inside the test rather than relying on a shared fixture.

## Desktop process-tree memory

Run the sampler from a second terminal with Node.js. Supply the PID of the main Electron process from Activity Monitor on macOS or Task Manager on Windows. To sample startup, launch the executable directly and use its PID as soon as it starts. Keep the terminal performing the measurement outside the app's process tree.

```sh
node desktop/sample-memory.cjs --pid 12345 --label cold --seconds 15 --interval 1
node desktop/sample-memory.cjs --pid 12345 --label idle --seconds 60 --interval 1
node desktop/sample-memory.cjs --pid 12345 --label workload --seconds 60 --interval 0.5
```

Each command prints one JSON object. The sampler reads macOS RSS in KiB from `ps` or Windows working-set bytes from PowerShell's `Get-CimInstance Win32_Process`. It sums the root and observed descendants from each process-table snapshot, then reports the first, last, median and highest sampled total in bytes. The JSON includes hardware, OS, actual elapsed time, sample count, process count and memory bytes of individual components at the first, last and peak observations. Components use role labels. Process command lines and paths stay out of the report. A missing or replaced root stops measurement. Use `npm test --prefix desktop` to test both parsers and tree aggregation.

The label describes the operator's scenario. Record the app build, open window or tray state, document size, model and number of concurrent jobs alongside the JSON. For the idle measurement, wait for the renderer and sidecars to be ready. For the workload measurement, start sampling before initiating the document run and continue through approval. Short-lived processes and peaks between observations can be missed. RSS and working-set totals can count a shared page in multiple processes. Independently launched browser or model servers are outside the app tree and require a separate measurement.

### Packaged macOS measurement

On 2026-11-25 the unsigned Agent Kit 0.1.0 arm64 build ran on an Apple M2 Pro (10 logical CPUs, 32 GiB, macOS 26.5.2). Playwright opened the packaged executable with an empty temporary profile. Sampling started after connecting to Electron. The first window then loaded the chat, returned an authenticated profile and hid in the tray. The idle samples started five seconds after hiding the window. No document, local model, browser collection or CLI job was active.

| Window | Interval / observations | Median aggregate RSS | Peak aggregate RSS | Processes at peak |
|---|---|---:|---:|---:|
| First 10.05 s, before the workbench was ready | 1 s / 11 | 363.3 MiB | 467.2 MiB | 4 |
| Hidden in tray for 15.06 s | 1 s / 16 | 937.3 MiB | 974.2 MiB | 6 |

The startup slice ends before the renderer becomes ready. The idle median exceeds the 300 MB planning target on this Mac. Windows 8 GB idle working set and the 700 MB document workload target still require measurements on the intended hardware.

A second launch used the same hardware, another empty profile and the same authenticated readiness and tray checks. Its 15.08-second idle window (16 observations) peaked at 933.5 MiB. In that single observation the Python sidecar used 261.5 MiB, Node 193.4 MiB, Electron main 170.3 MiB, the renderer 152.7 MiB and the two other Electron helpers 55.9 and 99.8 MiB. The sampler returned these component sizes from the same observation.

With the new **화면 메모리 해제** tray action, the packaged chat and account were first verified in another empty temporary profile. The native menu confirmation released the renderer and Node service. The sampler confirmed that Python stayed alive, then took 16 observations at one-second intervals across 15.05 seconds. Median RSS was **561.4 MiB**, peak **577.3 MiB**, and the last sample was 476.0 MiB. At the peak, Python used 261.6 MiB, Electron main used 165.4 MiB and two helpers used 93.9 and 56.4 MiB. Both this reduced mode and the normal hidden-window measurements exceeded the 300 MB target on this Mac.
