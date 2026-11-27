# Testing Guide

## Phase 1·Phase 2 독립 목업

저장소 루트에서 `make test-phase1` 또는 `make test-phase2`를 실행한다. `make test-phase-mocks`는 두 페이즈의 백엔드와 화면 테스트를 모두 실행한다. 백엔드 개발 의존성(`uv sync --directory backend --dev`)과 프런트엔드 의존성(`npm ci --prefix frontend`)을 한 번 설치하면 실제 API 서버, CLI 계정, OCR 모델 없이 실행할 수 있다.

| 페이즈 | 직접 검사하는 경로 | 테스트에서 공급하는 앞뒤 단계 |
| --- | --- | --- |
| Phase 1 | 예약 의도 → 미리보기 → 확정, 회차 게시, 놓친 예약 승인·건너뛰기. 문서 근거 검증·XLSX 변경, 보호 요청 전송·복원과 웹 변경 범위. | 단계마다 작성한 제안·실행 중 회차를 개별 주입한다. 시계와 워커, CLI·HTTP 응답은 고정하고 예약 저장에는 임시 SQLite를 사용한다. |
| Phase 2 | 이미지 정규화와 가림, 가린 이미지 재검사, 문서 근거용 텍스트 생성. 불확실한 판독·취소·재검사 실패 시 저장 여부. | PNG·JPEG·WebP와 OCR 글줄을 주입하고 파일 저장·DB 쓰기 요청을 기록한다. |
| 페이즈 간 인계 | Phase 2의 결과 텍스트와 Phase 1의 근거 읽기·변경 검증. | 같은 [UTF-8 예제](../test-fixtures/phase-mocks/api/files/evidence.txt)를 쓴다. 금액 15000은 근거로 쓸 수 있고 `[IMAGE_VALUE_1]`을 그대로 셀 값으로 쓰면 거절한다. |

데스크톱이 읽는 [예약 제안·확정·가림 응답](../test-fixtures/phase-mocks/wire.json)은 실제 API 응답 스키마로 읽을 수 있어야 한다. 이미지의 크기와 근거 텍스트의 가림 줄 수도 검사한다.

**화면에서 재현하기.** `npm --prefix frontend run mock:phases`를 실행한 뒤 [Phase 1 예약·파일 보호](http://127.0.0.1:4175/?phase=1) 또는 [Phase 2 이미지 근거](http://127.0.0.1:4175/?phase=2)를 연다. 화면과 Vitest는 같은 제품 컴포넌트와 메모리 작업방을 사용한다. Phase 1 목업 워커는 예약을 확정하면 첫 회차를 곧바로 게시한다. 그 회차의 항목을 체크하거나 예제 TXT로 가명 사본을 만든다. Phase 2에서는 예제 PNG 또는 판독 보류 PNG를 내려받아 이미지 선택란에 넣고 **글 읽고 가리기**를 누른다. 새로 고치면 새 작업방이 열린다. 이전 작업방에서 발급한 TXT 사본을 검사하면 거절되고, 복원하면 가린 값이 남고 미해결 1건이 표시된다.

백엔드 목업 테스트는 DNS 조회, 소켓 연결 및 외부 프로그램 실행을 감시한다. 시도가 있으면 제품이 오류를 처리했더라도 테스트가 실패한다. 브라우저 목업은 지원하는 합성 파일과 가짜 API를 사용한다. 기본 `make test` 및 `npm --prefix frontend run test:run`에서도 해당 페이즈가 자동 수집된다. 실제 로컬 API 연결·앱 재기동은 [설치본 회차 스모크](../desktop/checklist-smoke.cjs)로 검사한다. OCR 인식률과 실제 계정 로그인은 별도 검증 항목이다.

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

The backend pytest session uses a disposable SQLite path and media directory before collecting product modules. A test may still create its own temporary database or override a dependency. The `client` fixture in `tests/conftest.py` overrides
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
