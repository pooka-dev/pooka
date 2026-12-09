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

# Run with verbose output
pytest -v

# Stop on first failure
pytest -x
```

## Test Structure

```
tests/
├── conftest.py          # Shared fixtures (mock DB session, httpx client, SQLite path, Alembic runner)
├── api/                 # Route tests (health, auth, users, workspace, Hancom files, OpenAPI)
├── phase_mocks/         # Backend half of `make test-phase1` / `test-phase2` (frontend half: `frontend/phase-mocks/`)
├── fixtures/            # Synthetic documents and corpus inputs
└── test_*.py            # Services, pipeline stages, protected runtime, corpus regressions
```

## Key Fixtures (`conftest.py`)

| Fixture | What it provides |
| --- | --- |
| `mock_db_session` | `AsyncMock` session with `execute`, `commit`, `rollback` and `close` |
| `client` | `httpx.AsyncClient` over `ASGITransport(app)` with `get_db_session` overridden by `mock_db_session` |
| `api_key_headers` | `X-API-Key` header for the configured `API_KEY` |
| `sqlite_db_path`, `run_alembic` | A disposable SQLite file and a helper that runs Alembic against it |

Office workspaces are isolated per test by an autouse fixture.

## Writing Tests

### API Endpoint Test
```python
@pytest.mark.anyio
async def test_health_check(client: AsyncClient):
    response = await client.get(f"{settings.API_V1_STR}/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"
```

### Service Test
```python
@pytest.mark.anyio
async def test_get_user_not_found(mock_db_session):
    with patch("app.services.user.user_repo") as repo:
        repo.get_by_id = AsyncMock(return_value=None)
        with pytest.raises(NotFoundError):
            await UserService(mock_db_session).get_by_id(uuid4())
```

## Frontend Tests

```bash
cd frontend

# Run unit tests once (Vitest)
bun run test:run

# Run Vitest in watch mode
bun run test

# Run E2E tests (Playwright)
bun run test:e2e

# Run E2E in headed mode (see browser)
bun run test:e2e:headed
```

## Product Workbench E2E

The `test-frontend` job in the manually run CI workflow runs the product workbench scenarios in Chromium.
It starts FastAPI and a production Next.js build on loopback with a disposable
SQLite database, media directory and demo model. The CI command selects
`e2e/workbench.spec.ts`. To include the other Chromium suites, omit the file
filter. Scenarios that need an account create a synthetic user in the test
database and sign in within their own browser context. For local E2E runs,
point `SQLITE_DB_PATH` at a fresh disposable database and apply the migrations
before starting FastAPI. The first synthetic user registered in an empty
database is promoted to app admin.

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

### Windows x64 with 8 GB RAM

Use the candidate NSIS installer and a dedicated Windows test account. Verify the tag or full commit against the release record and hash the installer before installing. Check that the host is x64 with 8 GB of installed memory. Close other POOKA instances and keep the device awake. Use a fresh synthetic profile, an empty room and the [synthetic master workbook](../backend/tests/fixtures/documents/master.xlsx). Use the installed executable and Node.js 24 from a PowerShell terminal at the repository root.

```powershell
$installer = (Resolve-Path '.\pooka-candidate.exe').Path
$installerSha256 = (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash.ToLowerInvariant()
$exe = (Resolve-Path 'C:\path\to\installed\pooka.exe').Path
$workbook = (Resolve-Path 'backend\tests\fixtures\documents\master.xlsx').Path
$testProfile = Join-Path $env:LOCALAPPDATA ('pooka-memory-' + [guid]::NewGuid())
$evidence = Join-Path (Get-Location) 'desktop\dist\windows-memory-physical'
$collector = 'desktop/collect-windows-memory.cjs'

node $collector capture --output "$evidence" --scenario cold --executable "$exe" --profile "$testProfile"
```

The collector launches the app and prints the Electron main PID before starting the external sampler. Record the time the workbench becomes usable in UTC, even if it opens after the 15-second cold window. Use the printed PID for the remaining captures in this launch. Record timestamps in a second terminal with `[DateTime]::UtcNow.ToString('o')`.

| Capture | When to start | Requested duration / interval |
| --- | --- | --- |
| `cold` | The collector starts the installed app from a stopped state and immediately samples the main PID and its descendants. | 15 s / 1 s |
| `tray-hidden` | Close the window to the tray. Wait for the hidden state to settle with the workspace service and Python still running. | 60 s / 1 s |
| `workspace-unloaded` | Open the workspace, then select **Release workspace memory…** and confirm. Wait for the workspace service to exit while Python remains active. | 60 s / 1 s |
| `xlsx-workload` | Reopen the workspace. Start sampling before opening the synthetic workbook. In **Room work → Edit workbook**, change `Sheet1!B4` from `12000` to `15000`, save and review the draft, accept it and reopen the approved copy in POOKA. Record UTC times for each observed stage, including the reopen. | 180 s by default / 0.5 s |

Run each command separately, after preparing its state in the table.

```powershell
$mainPid = 12345  # Replace with the main PID printed during cold capture.
node $collector capture --output "$evidence" --scenario tray-hidden --pid $mainPid
node $collector capture --output "$evidence" --scenario workspace-unloaded --pid $mainPid
node $collector capture --output "$evidence" --scenario xlsx-workload --pid $mainPid --seconds 180
```

Keep both idle windows free of scheduled runs. For the XLSX window, use only the local editor and approval flow. Record any independently launched browser, model server or other work as counts in `outsideTreeJobs`. Leave time for the sampler to start before opening the workbook. If the window ends before a stage is observed, record the actual outcome, keep that evidence directory and repeat the measurement in a new one with a longer window.

Outside the memory windows, schedule a synthetic checklist in the same room and record the expected due time. Close to the tray before one occurrence and reopen using **Open chat**. Confirm one new checklist post and zero duplicates in the same room. Repeat for **Release workspace memory…**, checking that Python kept running and the previous approved workbook still reopens. Disable or delete the synthetic schedule before logging out. Enable **Start at login** using the installed app under the Windows test account, then sign out and back in. Verify that the tray icon appears after login and disable the test login item when finished. Exit the app via the tray and remove the disposable profile.

Create UTF-8 `run.json` in the evidence directory with the hash in `$installerSha256` and the actual synthetic data size. Use a `sourceCommit` with the full commit hash or a release `tag`. `rooms`, `messages` and `schedules` count the synthetic profile records used in the run. The example values below describe one edited cell in one small workbook. Use the actual file length from `(Get-Item -LiteralPath $workbook).Length`.

```json
{
  "tag": "v0.1.0-rc.2",
  "installerSha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "profile": { "kind": "synthetic", "rooms": 1, "messages": 0, "schedules": 1 },
  "document": { "xlsxFiles": 1, "bytes": 4096, "sheets": 1, "editedCells": 1 },
  "concurrentJobs": { "cold": 0, "tray-hidden": 0, "workspace-unloaded": 0, "xlsx-workload": 1 },
  "outsideTreeJobs": { "browser": 0, "model": 0, "other": 0 }
}
```

Create UTF-8 `checks.json` in the same directory. Set booleans and counts from what you observed. Use `null` for unobserved checks or stages. The times below illustrate the format. Each XLSX timestamp must land in the sampler's recorded window and follow the previous stage.

```json
{
  "run": { "startAtLogin": true, "approvedWorkbookReopened": true },
  "cold": { "workspaceReadyUtc": "2026-11-30T01:02:20.000Z" },
  "tray-hidden": {
    "windowHidden": true,
    "workspaceServiceAlive": true,
    "pythonServiceAlive": true,
    "sameProfile": true,
    "occurrencesPosted": 1,
    "duplicatePosts": 0
  },
  "workspace-unloaded": {
    "workspaceReleased": true,
    "pythonServiceAlive": true,
    "sameProfile": true,
    "occurrencesPosted": 1,
    "duplicatePosts": 0
  },
  "xlsx-workload": {
    "openedUtc": "2026-11-30T01:16:04.000Z",
    "editedUtc": "2026-11-30T01:16:12.000Z",
    "reviewedUtc": "2026-11-30T01:16:24.000Z",
    "approvedUtc": "2026-11-30T01:16:30.000Z",
    "reopenedUtc": "2026-11-30T01:16:36.000Z"
  }
}
```

```powershell
node $collector summarize --environment physical --output "$evidence"
```

The directory contains one raw sampler JSON per scenario and one `summary.json`. The shareable summary includes the Windows build, architecture, CPU and RAM visible to the OS, the build and installer identifiers, the sample count, actual elapsed time, stop reason, median and peak bytes, roles at the peak and the observed checks. Evidence references use fixed artifact names. The summary selects known fields and leaves paths, tokens and process command lines out. If the sampler times out, the collector saves the latest completed observations as `sampler_timeout` evidence. The median is available only when the sampler returns its result. An incomplete run still writes `summary.json` and exits with code 1. Review `issues` and each scenario's `validity` for missing evidence, main PID exit or replacement, or a window that ended early.

The physical summary requires the same positive main PID in all four raw files and non-overlapping windows in capture order. It checks x64 and 7–8 GiB inclusive of OS-visible RAM to allow for hardware-reserved memory. Verify the installed 8 GB on the test device.

For a valid physical run, divide bytes by 1,000,000 to report MB or by 1,048,576 to report MiB. Compare the two idle medians with 300 MB and the XLSX peak with 700 MB. Record Windows x64 8 GB hardware, candidate hash, exceptions, reproducible steps and any interruption to the user's work. Use physical evidence for these target comparisons.

### Windows installer CI

The Windows job in [Local desktop installers](../.github/workflows/desktop-package.yml) builds the NSIS installer, installs it silently into a temporary folder and checks the installed version and source commit. It does not launch the app. Since 2026-12-06 the installed smoke, the tray smoke and the CIM memory summary run only on a real device, because hosted runners failed them repeatedly. Run them with `npm --prefix desktop run test:smoke` and `node desktop/windows-tray-smoke.cjs <evidence-dir> <pooka.exe>` against the installed app. [Device checklist](desktop-acceptance.md)

The tray smoke requests 10 seconds of CIM working-set samples per state at one-second intervals. The window gives a slow PowerShell/CIM startup time to complete and requires at least two observations before the scheduled occurrence. Set `POOKA_WINDOWS_TRAY_SAMPLE_SECONDS` to 1–30 for a manual smoke run. The physical procedure uses 60 seconds per idle state.

The smoke verifies two successive occurrences from one synthetic schedule with a two-minute interval. After the second post, it disables the rule as soon as the workspace reloads and before the third occurrence is due. It then rechecks the same room and the database for exactly two posts and zero duplicates. Runner cleanup gives installed processes time to exit and marks forced termination or leftover profiles as a failure.

On a device, summarize the samples with `node desktop/collect-windows-memory.cjs summarize --environment physical --output <evidence-dir>` and confirm `valid: true`. In CI the installer checksum file is written after the silent install check passes. Actions are pinned by tag. Pinning to commit SHAs is a repository-wide follow-up.

Run `node --test desktop/sample-memory.test.cjs desktop/windows-tray-smoke.test.cjs` for mocked CIM snapshots, partial results, summary validation and occurrence counting. The live sampler test also runs when the test host is Windows.

### Packaged macOS measurement

On 2026-11-25 the unsigned Agent Kit 0.1.0 arm64 build ran on an Apple M2 Pro (10 logical CPUs, 32 GiB, macOS 26.5.2). Playwright opened the packaged executable with an empty temporary profile. Sampling started after connecting to Electron. The first window then loaded the chat, returned an authenticated profile and hid in the tray. The idle samples started five seconds after hiding the window. No document, local model, browser collection or CLI job was active.

| Window | Interval / observations | Median aggregate RSS | Peak aggregate RSS | Processes at peak |
|---|---|---:|---:|---:|
| First 10.05 s, before the workbench was ready | 1 s / 11 | 363.3 MiB | 467.2 MiB | 4 |
| Hidden in tray for 15.06 s | 1 s / 16 | 937.3 MiB | 974.2 MiB | 6 |

The startup slice ends before the renderer becomes ready. The idle median exceeds the 300 MB planning target on this Mac. Windows 8 GB idle working set and the 700 MB document workload target still require measurements on the intended hardware.

A second launch used the same hardware, another empty profile and the same authenticated readiness and tray checks. Its 15.08-second idle window (16 observations) peaked at 933.5 MiB. In that single observation the Python sidecar used 261.5 MiB, Node 193.4 MiB, Electron main 170.3 MiB, the renderer 152.7 MiB and the two other Electron helpers 55.9 and 99.8 MiB. The sampler returned these component sizes from the same observation.

With the new **화면 메모리 해제** tray action, the packaged chat and account were first verified in another empty temporary profile. The native menu confirmation released the renderer and Node service. The sampler confirmed that Python stayed alive, then took 16 observations at one-second intervals across 15.05 seconds. Median RSS was **561.4 MiB**, peak **577.3 MiB**, and the last sample was 476.0 MiB. At the peak, Python used 261.6 MiB, Electron main used 165.4 MiB and two helpers used 93.9 and 56.4 MiB. Both this reduced mode and the normal hidden-window measurements exceeded the 300 MB target on this Mac.

Subsequent memory-hardening changes (lazy imports verified by `backend/tests/test_startup_imports.py`, one-shot out-of-process Alembic migrations, isolated idle-exiting CPU NER worker `ner_worker.py`, `NODE_OPTIONS=--max-old-space-size=192` for Next.js, session cache clearing on hide/unload, and an opt-in 15-minute auto-unload tray toggle) reduced backend `import app.main` RSS from **258.52 MiB (5,944 modules)** to **122.94 MiB (1,048 modules)** (-52.4%). Re-measuring the full packaged Electron process tree on macOS and Windows 8 GB remains part of the next release-candidate sign-off.

## 에이전트 파이프라인 검증

[파이프라인 사양](specs/agent-pipeline.md)의 경계는 합성 입력, 권한이 분리된 평가 앱과 제품 경로에서 확인한다. `[RED]`는 코퍼스 또는 pytest·담당 작업에 연결하는 우선 검증 항목이고, `[회귀]`는 기존 동작을 보호하는 사례다. 표의 ID는 테스트에서 직접 읽는다. 실제 입력 파일과 명령은 [v1 코퍼스](../backend/evals/corpus/README.md)에 있다.

제품 인수에서는 HWP/HWPX 근거, 기준표와 변경 대상의 일치부터 실제 직렬화 발신, 초안과 버전 승인·복원까지 같은 실행으로 대조한다. 합성 표시값을 사용해 승인한 정상 발신 1회, 조건 미충족 발신 0회, 보호 원문 노출 0건을 확인한다. 승인 전 포인터와 원본·수식·서식·병합을 보존하고, 저장 한도·중복·늦은 응답·재연결·재시작·취소에도 직전 성공본과 웹 기준을 조회한다. 예약 결과 또는 중단 사유는 원래 방에서 한 번 읽힌다. 실계정·실포털·실기기 인수는 합성 단계 시험과 따로 기록한다.

### v1 사례가 없는 우선 후보

v1 사례의 `tdd_ids`는 재생 입력과 기대 결과가 준비됐음을 나타낸다. 실제 실행 범위는 [테스트셋 실행 기록](../backend/evals/corpus/README.md)에서 확인한다. 사례가 없는 후보는 아래에 기존 제품 테스트의 pytest node ID 또는 구현을 맡을 작업과 보류 이유를 적는다. [추적 검사](../backend/tests/test_corpus_io.py)는 설계 표와 v1 사례를 양방향으로 대조하고 여기에 적은 테스트가 수집되는지 검사한다.

| 우선 후보 | 제품 테스트 (`backend/` 기준) | 현재 검증 범위와 남은 조건 |
| --- | --- | --- |
| API-01 | `tests/test_eval_stage_app.py::test_api01_run_is_bound_to_its_case_and_returns_the_stage_envelope` | 평가 앱이 케이스에 묶인 실행을 발급하고 `/replay` 응답에 버전·실행 ID·단계·결과·이유·관측값과 정답 일치 여부를 담는다. v1 106건 중 실행기 사례 60건을 실행하고, pytest로 비교하는 46건은 501과 해당 테스트를 반환한다. 보류 사례는 0건이다. [평가 앱](../backend/evals/eval_app.py) · 검증 가이드 |
| API-02 | `tests/test_eval_stage_app.py::test_api02_status_codes_do_not_leak_inputs` | 토큰 없음·불일치 401, 미등록 케이스·실행 404, 다른 단계 경로·재호출 409, 형태 오류 422를 확인하고 오류 본문에 제출 값이 없다. 다른 방·실행의 참조 격리는 [025](specs/agent-pipeline.md#단계별-http-계약)의 참조 저장소에서 추가한다. |
| CTR-01 | `tests/test_pipeline_contracts.py::test_samples_cover_every_published_model` · `tests/test_pipeline_contracts.py::test_ctr01_typed_token_stays_an_object_only_in_model_proposals` | 공개 모델 8개의 샘플이 JSON Schema 스냅샷과 같은 집합이고, 같은 파일의 매개변수 테스트가 값 타입·생략·`null` 규칙을 왕복으로 확인한다. [공용 계약](../backend/pipeline/contracts/__init__.py) · 검증 가이드 |
| CTR-04 | `tests/test_document_workflow.py::test_protected_local_run_and_version_history` | 다른 실행의 셀·근거 참조는 422, 다른 방과 소유자의 실행 조회는 404다. [025 공통 계약](specs/agent-pipeline.md#단계별-http-계약)에서 평가 참조의 시도 격리와 거부 시 조회·복원·발신·저장 횟수를 추가한다. |
| OUT-01 | `tests/test_document_workflow.py::test_external_approval_sends_exactly_the_selected_one_use_preview[off]` · `tests/test_document_workflow.py::test_external_approval_sends_exactly_the_selected_one_use_preview[manual]` | 미리보기 응답에 만료 시간이 있고 HTTP 전송은 0회다. [025 준비 단계](specs/agent-pipeline.md#단계별-http-계약)에서 CLI 시작·초안 게시도 직접 계수한다. |
| PII-07 | `tests/test_protected_runtime.py::test_alias_review_only_and_vault_scope_collision_ttl_cleanup` | 실제 금고가 예약 토큰의 원문 입력을 거부한다. [025 준비 단계](specs/agent-pipeline.md#단계별-http-계약)에서 잘못된 구간·탐지기 예외를 주입하고 준비 참조와 발신 0건을 함께 확인한다. |
| PUB-01 | `tests/test_document_workflow.py::test_protected_local_run_and_version_history` | 승인 전 `DRAFT_READY`와 미확정 상태를 읽는다. [025 게시 단계](specs/agent-pipeline.md#단계별-http-계약)에서 승인 직전 다운로드 해시와 고정 D1을 대조한다. |
| PUB-02 | `tests/test_document_workflow.py::test_protected_local_run_and_version_history` | 승인된 현재본·원본 바이트·다음 실행의 기준 및 경합 시 409를 확인한다. [025 게시 단계](specs/agent-pipeline.md#단계별-http-계약)에서 승인 직후 D1의 단일 현재 포인터와 고정 해시를 함께 확인한다. |
| SCH-01 | `tests/test_monitoring.py::test_recovery_coalesces_and_requires_a_decision[confirm]` | 첫 예정 직전 실행 0건, 00:12 UTC에 놓친 3회와 다음 예정 00:15 UTC를 실제 예약 서비스에서 확인한다. |
| SCH-04 | `tests/test_monitoring.py::test_recovery_coalesces_and_requires_a_decision[confirm]` · `tests/test_monitoring.py::test_recovery_coalesces_and_requires_a_decision[skip]` | 결정 전 수집 작업 0건, 확인 후 현재 URL 작업 인수 1건, 건너뛰면 `SKIPPED_MISSED` 1건과 인수 0건이다. 두 결정 모두 다음 정규 일정을 유지한다. |
| XLS-01 | `tests/test_document_workflow.py::test_copy_preserves_formulas_format_merges_and_other_parts` · `tests/test_document_workflow.py::test_protected_local_run_and_version_history` | 숫자·표시값·변경 셀·수식·병합을 사본에서 확인하고 제품 경로에서 업로드 원본과 다운로드 바이트가 같은지 비교한다. |

## 공유 픽스처와 관찰 지점

| 픽스처 | 값과 준비 | 비교 지점 |
| --- | --- | --- |
| **문서 기준 쌍** | `notice.hwp`와 `notice.hwpx`, `master.xlsx`. 근거 `15000`은 표 2행 2열, 대상 `Sheet1!B4`의 기존 값은 숫자 `12000`이다. `C4` 수식은 `B4*1.1`, `A1:C1`은 병합 영역이다. | 맨 처음 정답은 사람이 읽은 위치·값에 근거한다. 산출물은 구현 반환값과 별개로 ZIP·OOXML을 읽고 입력 원본은 SHA-256을 비교한다. |
| **권한·버전** | `owner_a/room_a/run_a`, 같은 소유자의 `room_b`, `owner_b/room_c`, 같은 방의 다음 실행 `run_a2`. `head_v1`, 변경 후 `head_v2`, 준비된 `draft_a`를 각각 고정한다. | 같은 소유자의 다른 방, 같은 방의 다른 실행, 다른 소유자, 오래된 기준을 각각 분리해 검증한다. DB 재조회는 새 세션을 사용한다. |
| **가명화·응답 재생** | 합성 번호 `010-0000-0001`, 공개 품목 코드 `TEST-ITEM-003`, 반복되는 보호값, 변형된 토큰과 다른 실행에서 발급한 토큰을 사용한다. 응답 템플릿은 대상·근거 ID 및 현재 실행의 가명 토큰 자리만 서버에서 치환한다. | 원문은 오프셋과 타입을 비교한다. 생성되는 참조는 문자 자체와 별개로 같은 실행 내 일치·다른 실행 간 차이·재사용 여부를 확인한다. |
| **시간·실패 주입** | 가변 시계, 독립 SQLite 연결 두 개, 동시 호출을 멈추는 장벽, 파일 준비·DB 반영·송신 전후 실패 지점을 둔다. CLI NDJSON과 브라우저 응답은 케이스 단위로 버전을 붙인다. | 재시도와 타이밍 경쟁은 고정 시계와 장벽으로 재현한다. 외부 호출 횟수와 DB 상태·현재 파일 참조·파일 디렉터리를 함께 확인한다. |

공용 케이스 레코드는 `case_id`, `schema_version`, `input`, `upstream_fixture`, `expected`, `effects`를 가진다. `effects`에는 발신 호출 수, 파일 수 변화, 확정본 또는 비교 기준 갱신 횟수를 적는다. 정상 모델 응답 예제는 아래와 같다. `$target_b4`와 `$evidence_quote`만 해당 실행에서 발급된 참조로 대입한다. 응답 문자열 속 임의 위치를 바꾸는 처리는 사용 범위 밖이다. [기존 문서 픽스처](../backend/tests/fixtures/documents) · [문서 행렬](../backend/evals/document_matrix.py) · [PII 정답](../backend/evals/protected_document_cases.json)

```json
{
  "schema_version": 1,
  "changes": [
    {
      "op": "set_cell_value",
      "target_ref": "$target_b4",
      "evidence_refs": ["$evidence_quote"],
      "basis": "direct",
      "value": 15000
    }
  ]
}
```

## 공통 계약과 교체

| ID | 입력·상황 | 합격 조건 |
| --- | --- | --- |
| `CTR-01` [RED] | `SourceIR`, `ModelProposal`, `Proposal` 및 각 신규 단계 요청·결과를 JSON 왕복 | 숫자·`"0012"`·`false`·빈 문자열·`null`의 타입이 보존된다. 생략 가능한 필드에서 생략과 명시적 `null`이 의도한 기본값 규칙을 따른다. |
| `CTR-02` | 국문·전각·결합 문자와 셀의 기존 값·표시값이 공존하는 입력 | 원문과 위치가 왕복 후 동일하다. 정규화 값은 비교 필드에만 있다. 제품 `Evidence.location` 변환은 기존 API 형식과 호환된다. |
| `CTR-03` [RED] | 미지원 `schema_version`, 추가 필드, 잘못된 상태·유형, 수신 범위 초과 | 계약 검증 단계에서 거절하고 하위 단계 호출 0회. 생성된 JSON Schema와 타입 검증의 수용 여부가 일치한다. |
| `CTR-04` [RED] | 동일한 논리 ID를 사용하는 방·실행 두 개의 참조를 교환 | 요청한 방·실행·시도에 종속된 참조만 수용한다. 잘못된 참조는 자료 조회·복원·모델 발신·저장에 도달하지 않는다. |
| `CTR-05` | 공급자 민감 값, 복원 인터페이스, 작업별 금고, 로컬 파일 경로를 외부 DTO에 담는 입력 | 외부·이벤트 DTO 검증 또는 명시적 변환에서 제외한다. 인증 헤더·금고·원본 경로가 직렬화 바이트에 0건이다. |
| `CTR-06` | 정상·거절·충돌 픽스처에 같은 포트의 기준 구현과 테스트 대체 구현을 한 번에 하나씩 연결 | 타입, 의미, 실패 구분, 권한, 허용된 효과가 계약과 일치한다. 일부 단계가 다른 라이브러리 구현으로 바뀌어도 다른 단계 테스트는 같은 픽스처를 쓴다. |
| `CTR-07` | 깨끗한 환경에서 한 단계와 선언된 의존성만 설치해 테스트 호출 | FastAPI, 전역 앱 설정, 제품 SQLite 초기화 또는 다른 단계 구현 import 없이 동작한다. 배포 후보에는 앱 설치본에서 필요한 네이티브 자산도 확인한다. |
| `CTR-08` | 테스트 구현이 미지원 계약 버전 또는 잘못된 결과 형태 반환 | 제품 상태로 변환하기 전에 유효성 검사가 실패한다. 모델 재호출, 확정본 교체 및 이전 결과 덮어쓰기는 0회다. |

## 평가 API와 보고서

아래 경로는 평가 앱의 `/api/v1/eval` 기준이다. `/cases/{case_id}/runs`로 실행을 만든 뒤 `/runs/{run_id}` 아래의 단계 경로를 호출한다. 계약·HTTP·제품 통합 테스트는 같은 케이스 ID와 정답을 사용한다. HTTP 검사는 `httpx.AsyncClient`와 `ASGITransport`, 실제 연결 끊김 검사는 별도 로컬 소켓 또는 ASGI disconnect 메시지를 사용한다. 스키마가 유효한 도메인 판단은 단계 결과에서 검사한다. HTTP 오류에는 401·404·409·422를 적용하고, 현재 제품 API의 오류 형식은 제품 테스트에서 별도로 고정한다. [단계별 API 계획](specs/agent-pipeline.md#단계별-http-계약)

| ID | 입력·상황 | 합격 조건 |
| --- | --- | --- |
| `API-01` [RED] | 인증 후 `POST /cases/{case_id}/runs`, 이어 하나의 정상 단계 호출 | 케이스에 묶인 실행 참조를 받고, 단계 응답에 버전·실행 ID·단계·결과·이유·단계별 데이터가 있다. 현재 단계의 합성 입력을 재현한다. |
| `API-02` [RED] | 인증 없음 401, 존재하지 않거나 권한 없는 케이스·실행·참조 404, 권한이 있는 만료·소비·버전 충돌 409, 요청 형태 오류 422 | 오류 본문은 안정된 이유를 제공하고 다른 방의 존재 여부·원문·토큰을 노출하지 않는다. 실패 후 모델 호출·파일 게시 0회다. |
| `API-03` | 같은 사례를 독립 단계의 고정 입력과 연결 실행 결과로 각각 호출 | 참조 이름을 의미 단위로 맞췄을 때 타입·결과·효과가 일치한다. 기록 재생은 전송 0회다. |
| `API-04` | 앱 프로세스를 별도로 시작해 평가 루프백과 제품 API를 호출 | 평가 앱은 임시 SQLite·미디어만 변경한다. 제품 앱에서 평가 경로는 404이며, 제품 경로에 평가 참조를 주입해도 작업에 사용할 수 없다. |
| `API-05` | 임의 모델 응답, 파일 경로, URL 또는 등록되지 않은 응답 ID를 평가 요청에 추가 | 허용된 합성 케이스와 참조만 사용한다. 실제 자격 증명, 제품 파일, 네트워크로의 접근 0회다. |
| `API-06` | 단계별 정상·검토·차단·실패의 고정 결과 | 각각 `OK`, `REVIEW_REQUIRED`, `BLOCKED`, `FAILED`와 예상 이유를 비교한다. 도메인 차단이 기대 정답인 경우 평가 결과는 통과한다. |
| `API-07` | 출처 위치만 또는 부작용 카운터만 다른 관측값을 의도적으로 생성 | 보고서는 사례·단계·차이 유형·분모·시간·실행/건너뜀을 기록하고 필수 불일치에서는 종료 코드가 0이 아니다. 원문·복원 값·금고·키는 보고서나 로그에 0건이다. |
| `API-08` | 평가 라우트 등록 목록과 케이스 레지스트리를 대조하고 필수 케이스 누락을 주입 | `/extract`, `/resolve`, `/prepare`, `/consent`, `/replay`, `/validate`, `/draft`, `/publication/transition`, `/workflow/replay`, `/cli/prepare`, `/cli/replay`, `/web/capture`, `/web/compare`, `/web/prepare`, `/web/validate`, `/schedule/plan`, `/schedule/finish` 각각에 정상 및 해당하는 차단·실패·건너뜀 케이스가 등록돼 있다. 필수 보고 대상이 빠지면 CI가 실패한다. |

## 단계별 단독 테스트

### L1 문서 추출과 출처

기존 제품 ABI의 `SourceIR`와 위치 문자열은 계속 검증한다. 구조화된 위치가 추가되는 단계 계약에서는 섹션·표·행·열을 별도 필드로 검사하고, 제품 API는 같은 위치를 기존 문자열로 노출하는지 확인한다. [파이프라인 사양](specs/agent-pipeline.md) · [추출 구현](../backend/app/services/documents/sources.py) · [기존 업로드 검사](../backend/tests/api/test_hancom_files.py)

| ID | 입력과 실행 | 기대 결과와 관찰 지점 |
| --- | --- | --- |
| `SRC-01` [RED] | `notice.hwpx`로 `/extract`를 호출한다. Excel 검사기는 고정 결과를 반환한다. | HWPX IR의 자료 버전과 SHA-256이 원본 바이트와 일치한다. `15000` 위치는 표 2행 2열이며 `exact=true`다. `가상거래처`와 `010-0000-0000`은 각각 거래처·연락처 열이다. |
| `SRC-02` [회귀] | `notice.hwp`를 실제 kordoc 경로에 넣고, 같은 HWP의 Markdown만 반환하는 어댑터도 실행한다. | 구조 변환 결과가 있으면 표 위치를 복원한다. Markdown만 있으면 `partial`, `KORDOC_MARKDOWN_ONLY`, `exact=false`다. 해시는 HWP 원본 바이트에서 계산한다. |
| `SRC-03` | 열 위치를 바꾼 HWPX, 2개 섹션의 표, 병합 셀과 중첩표를 각각 읽는다. | 행·열과 헤더가 새 위치를 따른다. 병합 범위와 중첩표의 부모 셀 위치가 남고 같은 문단이 중복 발행되지 않는다. |
| `SRC-04` | UTF-8 BOM, CRLF, 같은 숫자가 두 줄에 반복되는 텍스트를 읽는다. | 디코딩한 원문의 코드 포인트 기준 반열림 구간 `[start,end)`을 다시 잘라 각 줄을 얻는다. 반복된 값의 위치가 다르고 원본 바이트의 해시는 보존한다. |
| `SRC-05` | 서식과 텍스트는 그대로 두고 원본 바이트 한 곳을 바꾼 사본을 읽는다. | 내용이 같아 보여도 버전·해시를 느슨하게 비교하지 않는다. 이전 실행의 근거 참조는 새 실행의 유효 근거가 되지 않는다. |
| `SRC-06` | 그림·수식 객체와 텍스트가 함께 있는 HWPX 또는 위치가 확인되지 않는 변환 결과를 읽는다. | 추출 한계를 진단에 남긴다. 확인된 발췌와 불확실한 발췌의 `exact`가 구분된다. |
| `SRC-07` | 지원하지 않는 확장자, 깨진 UTF-8·ZIP·XML, 내용이 빈 자료, 레코드·바이트 상한 초과를 각각 주입한다. | 정규화된 실패를 반환하며 성공 IR 참조·근거·초안 게시가 0건이다. 에러 응답과 로그에 파일 내용이 남지 않는다. |
| `SRC-08` [회귀] | kordoc 미설치·파서 오류 시 업로드하고 정상 업로드 원본은 다시 내려받는다. | 실패한 업로드는 저장하지 않는다. 성공한 업로드의 원본 다운로드 바이트는 입력과 일치한다. |

### Excel 읽기·사본 적용

XLSX 비교는 실제 사본을 별도로 열어 확인한다. 시트 XML은 허용 변경만 되돌려 정규화한 뒤 비교하고, 수정 시트 외 ZIP 항목은 바이트를 대조한다. [OOXML 구현](../backend/app/services/documents/ooxml.py) · [기존 문서 회귀](../backend/tests/test_document_workflow.py) · [형식별 기준 자료](../backend/evals/document_matrix.py)

| ID | 입력과 실행 | 기대 결과와 관찰 지점 |
| --- | --- | --- |
| `XLS-01` [RED] | `master.xlsx`의 `Sheet1!B4`를 검사하고 숫자 `15000`을 사본에 적용한다. | 읽기 값은 정수 `12000`, 표시값은 `12,000`이다. 사본의 값만 숫자 `15000`으로 바뀐다. 업로드 원본 바이트·SHA-256은 동일하다. |
| `XLS-02` [회귀] | XLS-01 사본의 ZIP과 시트 XML을 비교한다. | `C4` 수식 `B4*1.1`, 셀 서식, `A1:C1` 병합, 변경하지 않은 모든 값과 구조가 보존된다. 수정 시트 외 ZIP 항목은 바이트가 일치한다. |
| `XLS-03` [회귀] | 텍스트 셀에 `"0012"`, `""`, `null`, `"=SUM(B4:C4)"`를 각각 적용하고 정수·소수·불리언 셀도 읽는다. | 값의 타입이 유지된다. 빈 문자열과 빈 셀이 구분되고 수식 모양 텍스트에 `<f>`가 생기지 않는다. 불리언 값과 숫자 `0`·`1`도 구분한다. |
| `XLS-04` [회귀] | `C4` 수식 셀, `B1` 병합 비기준 셀, `B999` 미존재 셀, `XFE1`, `A1048577`, 반복 주소, 범위 문자열을 각각 선택한다. | 선택을 거절하고 대상 참조가 발급되지 않는다. |
| `XLS-05` | 보호 시트, 매크로·서명, 외부 워크시트 관계, 배열 수식 범위, 메타데이터·개별 글꼴 서식 값을 각각 선택하거나 적용한다. | 미지원 작업을 거절하고 사본이 없다. 정상 병합 기준 셀을 읽는 대조 사례는 통과한다. |
| `XLS-06` [회귀] | 숫자 셀의 예상값을 문자열 `"12000"`로 주거나 비유한 수를 요청한다. 숫자 쓰기는 `123456789012345`, `1000000000000000`, `1234567890123456`을 각각 시험한다. | 예상 타입 불일치와 비유한 수는 거절한다. 앞의 두 정수는 그대로 다시 읽히고, 유효숫자 16자리인 마지막 정수는 거절한다. 문자열 식별자 보존은 XLS-03에서 검사한다. |
| `XLS-07` | 이미 검증된 두 변경 중 둘째만 잘못된 전제조건을 사용한다. | 사본 전체 생성과 게시가 0건이다. 유효한 첫 셀만 바뀐 부분 사본도 남지 않는다. |
| `XLS-08` [회귀] | 테스트 적용기가 허용 셀과 함께 `C4` 수식을 바꾸도록 한다. 다른 셀 서식·병합·별도 ZIP 항목 변경도 각각 주입한다. | 독립 보존 검사에서 위반을 잡고 초안으로 게시할 사본을 반환하지 않는다. |
| `XLS-09` | 읽을 수 있는 숫자 셀에 지원 범위 밖 표시 형식을 넣는다. | 원시 값은 정확한 타입으로 유지되고 `formatted_value=null` 및 부분 진단으로 드러난다. 표시값 부재를 값 부재로 해석하지 않는다. |
| `XLS-10` | 편집 가능한 값 셀 33개가 들어 있는 합성 XLSX에서 제품 실행 생성에 32개와 33개를 각각 지정한다. | 32개는 고정된 선택 집합으로 제공한다. 33개 요청은 입력 오류이며 실행·대상 참조가 생성되지 않는다. |

### L2 정규화·엔티티 연결

파서나 NER 없이 고정 `SourceIR`, 기준표 행·식별자, 방별 승인 스냅샷을 소비한다. 후보 배열과 자동 연결 판단을 각각 검증한다. 제품 회귀에서는 SQLite에 저장된 방별 규칙을 별도로 대조한다. [별칭 회귀와 금고 격리](../backend/tests/test_protected_runtime.py) · [현행 정규화](../backend/app/services/protected_runtime/privacy.py)

| ID | 입력과 실행 | 기대 결과와 관찰 지점 |
| --- | --- | --- |
| `ENT-01` [RED] | 승인 식별자가 동일한 `㈜ 가상거래처`와 기준표 행을 `/resolve`에 넣는다. | 동일 기준 행·검증된 식별자 근거로 자동 연결한다. 원문 표기와 위치는 그대로 유지하고 기준표 표시값은 별도 필드에 둔다. |
| `ENT-02` | 전각·공백·법인 표기 및 한글 자모 차이가 있는 세 예제를 정규화·검색한다. | 비교용 표현은 동등하거나 의도한 후보를 찾는다. 원문이 바뀌지 않고, 정규화 구간을 원문의 정확한 구간으로 되돌린다. |
| `ENT-03` [RED] | 식별자 확인이 없는 같은 이름의 서로 다른 기준 행 또는 고유값이 충돌하는 행을 넣는다. | 후보를 제시하거나 충돌로 검토를 요청한다. 정확 문자열이나 높은 유사도만으로 자동 합치지 않고 엔티티를 별도로 유지한다. |
| `ENT-04` [회귀] | 현재 방의 유효한 승인 별칭과 다른 방·다른 기준 버전의 동일 별칭을 비교한다. | 현재 방의 유효 승인만 자동 연결에 사용한다. 다른 스냅샷의 결정은 후보 점수에 관계없이 연결 권한을 부여하지 않는다. |
| `ENT-05` | 이번 실행에만 적용하는 별칭과 방에 명시적으로 저장하는 별칭을 각각 사용한 뒤 다음 실행을 연다. | 이번 실행용 결정은 규칙 저장 0건이다. 저장을 확인한 규칙만 다음 실행의 해당 방에서 재사용한다. |
| `ENT-06` | 기준표 행의 입력 순서를 바꾸고 동점 후보와 후보 없음 예제를 평가한다. | 동점 순서 기준과 개수 제한이 재실행마다 같고, 후보 없는 엔티티도 별개로 남는다. 후보 순위와 자동 연결 결과를 따로 집계한다. |
| `ENT-07` | 두 원문 표기가 같은 엔티티로 승인된 상태에서 원문 인용·Excel 표시를 생성한다. | 인용은 각각의 원래 표기를 사용한다. 기준표 표기 대체는 지정된 Excel 열의 검증된 대상에만 적용한다. |
| `ENT-08` | 품목 식별자 `"0012"`와 숫자 `12`, 모양만 비슷한 법인명 두 개를 넣는다. | 정규화가 식별자 타입이나 선행 0을 없애지 않는다. 각각의 승인·근거 없이 자동 연결되지 않는다. |

### L3 개인정보 처리와 작업 금고

탐지기는 합성 구간을 주는 테스트 구현으로 시작한다. 가명화에 사용하는 정답은 문자열 검색 결과와 독립된 원문 오프셋으로 둔다. 금고는 테스트 시계로 만료시키고, 각 요청 후 생명주기 관찰자와 임시 파일·DB를 확인한다. 실제 규칙·NER 성능은 같은 평가 포맷의 별도 자료로 측정한다. [현재 보호 사양](specs/protected-runtime.md) · [기존 규칙·금고·청크 테스트](../backend/tests/test_protected_runtime.py) · [합성 개인정보 자료](../backend/evals/protected_document_cases.json)

| ID | 입력과 동작 | 기대 결과 |
| --- | --- | --- |
| `PII-01` [RED] | 정형 전화번호, 헤더가 지정한 값, 사전 용어, NER가 반환한 구간과 공개 품목코드를 한 문장·표에 넣어 준비한다. | 각 보호 구간을 전부 가리고 공개 값은 원래 위치와 내용으로 유지한다. 승인되지 않은 발췌는 투영에 들어가지 않는다. |
| `PII-02` | 전각 숫자, 줄바꿈·공백·제로폭 문자, 같은 이름의 반복, 정규화로 길이가 바뀌는 문자열을 개별 케이스로 준비한다. | 각 탐지 구간이 정답 원문 위치와 매칭되고, 반복된 항목을 발생 위치별로 채점한다. 구간 밖 문자와 줄바꿈은 유지한다. |
| `PII-03` | 규칙·사전·헤더·NER의 겹치는 구간과 한 칸 차이로 붙어 있는 독립 구간을 넣는다. | 겹친 보호 구간의 합집합이 마스킹된다. 독립 구간의 사이 값이 그대로이며 분류 우선순위가 일정하다. |
| `PII-04` | 승인된 열 규칙에서 헤더 위치·내용·버전 중 하나를 바꾸거나 초기 준비 뒤 규칙을 해제한다. | 이전 미리보기를 폐기한다. 헤더를 재확인하거나 유효한 규칙으로 준비하기 전에는 해당 발신이 차단된다. |
| `PII-05` | 선택한 셀의 원시값과 표시값이 각각 근거 본문에 나오고, 공개 식별자가 옆 셀에 존재한다. | 규칙이 보호하는 값의 두 표기를 모두 가린다. 허용된 공개 식별자 표기를 가리지 않고 로컬 IR의 원시 타입도 유지한다. |
| `PII-06` | 이 실행에서 승인한 별칭과 유사도만 높은 다른 표기, 다른 방에서 승인한 별칭을 함께 처리한다. | 첫 경우에만 같은 대상으로 복원한다. 미승인 표기는 개별적으로 보호하며 출처 인용에서 실제 표기를 보존한다. |
| `PII-07` [RED] | 합성 예약 토큰 표기, 범위를 벗어난 탐지 구간, 탐지기 예외를 각각 주입한다. | 개인정보 검사 단계에서 `PROTECTION_BLOCKED`. 준비물·외부 호출은 둘 다 0건이다. |
| `PII-08` | 필수 NER 프로필의 모델 해시 불일치·로딩 실패·시간 제한 초과를 재생한다. | 이 프로필의 검사를 통과하지 않은 실행은 발신하지 않는다. 타임아웃 뒤 작업자가 반환한 금고도 닫힌다. |
| `PII-09` [RED] | 같은 값으로 작업 A·B에 각각 토큰을 만든 뒤 A의 토큰을 B에서 사용한다. | 자기 작업의 유효한 토큰만 복원된다. 교차 작업·형식 손상·등록되지 않은 토큰은 실패하며 복원 값이 출력되지 않는다. |
| `PII-10` | 등록 토큰으로 `"0012"`를 문자열·숫자로, `"true"`를 불리언으로, `"1e999"`를 숫자로 복원한다. | 첫 값의 선행 0과 타입을 보존하고 숫자 강제 변환은 거절한다. 불리언이 일치하며 비유한 숫자는 차단한다. |
| `PII-11` | 유효 토큰과 여러 글자의 한국어 문자열을 모든 단일 청크 경계와 여러 청크 조합으로 분할한다. 예약 토큰 접두부가 확인된 뒤 EOF도 별도 재생한다. | 성공의 결합 문자열이 정확히 일치한다. 미완 토큰 조각은 표시되지 않고 복원 실패를 반환한다. |
| `PII-12` | 완료·예외·명시 취소·시간 만료·백엔드 재시작을 각각 재현한 뒤 보관 참조를 재사용한다. 별도로 일반 CLI의 인가된 방에서 합성 토큰이 든 정상 답을 받는다. | 참조가 무효이며 금고 대응표는 SQLite·임시 파일에 남지 않는다. 외부 발신·CLI 입력·진단 이벤트·평가 보고서에 보호 원문 0건. 정상 채팅의 소유자용 `text`와 저장된 답변에는 기대한 원문이 정확히 복원되고 다른 방에서는 조회되지 않는다. |
| `PII-13` | 완성된 웹 요약의 조사 바로 앞에 토큰을 넣고, 동일 문자열을 원문 인용·코드·CLI 스트림·Excel에도 넣는다. | 웹 생성 문장의 조사만 복원한 이름에 맞고, 인용·코드·CLI·셀에는 동일한 조사 보정을 적용하지 않는다. |

파일 사본용 영속 금고는 `uv run --directory backend pytest -q tests/test_file_pseudonyms.py`로 검증한다. 합성 자료로 이전 Fernet 대응표의 읽기와 갱신, 토큰의 동일성, 방·리비전 인증, 동시 쓰기의 `409`와 재시도, 방 삭제 후 대응표 제거를 확인한다. 잠금 검증은 별도 SQLite 연결이 쓰기 트랜잭션을 열고 있는 동안 실행한다. [파일 사본 검증](../backend/tests/test_file_pseudonyms.py)

같은 테스트의 Office 사례는 DOCX·XLSX·HWPX 왕복과 개인정보가 있는 메타데이터의 가림·차단을 실제 정형 탐지기로 확인한다. CPU NER까지 검증하려면 고정 프로필을 선택하고 `uv run --directory backend --extra korean-ner pytest -q tests/test_file_pseudonyms.py`를 실행한다. NER 프로필이 없으면 해당 사례를 건너뛴다. [로컬 NER 프로필](specs/protected-runtime.md#선택형-한국어-cpu-ner)

### L3–L4 발신 미리보기와 앱 관리 전송

`/prepare → /consent → /replay`의 `transport` 경로는 합성 목적지에 `httpx.MockTransport`를 주입한다. JSON 객체 비교에 더해 `Request.content`의 바이트와 목적지를 캡처한다. 보호 외부 추론의 동의는 미리보기의 본문 해시와 목적지에 묶인다. 일반 구독 CLI는 아래 표준 입출력 경계에서 평가한다. [준비·전송 코드](../backend/app/services/protected_runtime/engines.py) · [현행 미리보기](../backend/app/services/protected_runtime/preview.py) · [기존 제품 문서 회귀](../backend/tests/test_document_workflow.py)

macOS 설치 후보에서는 같은 문서 미리보기와 실행 API를 루프백 HTTPS로 검증했다. 합성 정답으로 선택 발췌·편집 셀의 전체 가림과 부분·전체 누락, 공개 값 과탐, 동의와 범위 변경에 따른 수신 횟수를 대조한다. [설치본 재현 명령과 결과](../backend/evals/document_detection_replay/README.md)

Apple Silicon macOS 26.5.2에서 Seatbelt 정책을 적용해 직접 BSD 소켓 `connect`·`sendto`를 검증했다. 지정 TCP 포트는 로컬 호스트의 루프백 및 인터페이스 IPv4에서 허용됐고 다른 TCP 포트·IPv6·UDP는 거절됐다. 사이드카 내부의 정책 검사로 지정한 Mach 서비스 네 곳의 조회 거절을 확인한다. 이 정책으로 `managed`·`company`의 005 결과를 재현했다. 보호 Claude 릴레이와 OfficeCLI 하위 샌드박스의 정상 경로 재현은 제한됐다. [014 격리 검증과 005 대조](../backend/evals/document_detection_replay/README.md#014-seatbelt-격리-재현)

| ID | 입력과 동작 | 기대 결과 |
| --- | --- | --- |
| `OUT-01` [RED] | 합성 문서의 선택 발췌와 가명 요청을 준비만 한다. | 미리보기 1건과 만료 정보가 나온다. 전송·CLI 실행·초안 게시는 각각 0건이다. |
| `OUT-02` [RED] | 같은 준비물·동의로 외부 전송을 한 번 요청한다. | 승인한 바이트와 실제 본문의 바이트가 동일하고 목적지가 일치한다. 발신은 1회다. 선택 밖 근거·파일명·경로·원본 해시·보호 원문이 본문에 없다. |
| `OUT-03` | 사용자 입력을 추가한 어댑터의 최종 시스템 지시·메타데이터에 합성 개인정보를 심는다. | 최종 본문의 추가 필드까지 보호하거나 발신을 차단한다. 승인 이후 본문을 수정하려는 호출의 실제 송신은 0건이다. |
| `OUT-04` [RED] | 동의 없음, 미리보기 없음, 만료, 동일 토큰 재사용, 이전 미리보기 대체를 각각 재현한다. | 유효한 첫 소비만 허용한다. 나머지 호출의 전송기 증가분은 0건이고 새 준비가 필요하다는 결과를 반환한다. |
| `OUT-05` | 승인 후 대상·모델·목적지·정책·열 규칙·근거 버전·원본 기준 버전을 하나씩 바꾼다. | 기존 미리보기의 동의가 적용되지 않는다. 전송이 0회이며 새 범위의 미리보기를 요구한다. |
| `OUT-06` | 같은 방의 다른 실행, 같은 사용자의 다른 방, 다른 사용자가 가진 유효 참조를 현재 실행에 넣는다. | 참조 조회와 전송을 거절한다. 보호 컨텍스트와 발신 횟수 모두 변화가 없다. |
| `OUT-07` | 동시 호출 2건을 전송 직전 장벽에서 경쟁시킨다. | 실행권·미리보기 소비 성공은 1건, 실제 발신은 1건이다. 뒤 요청에는 응답·초안·동의를 다시 발급하지 않는다. |
| `OUT-08` | 루프백 모델에 외부 주소, 사내 모델에 잘못된 스킴·인증정보 포함 URL, 외부 목적지에 전송 미동의, 미적격 보호 CLI를 넣는다. | 경로별 정책에 맞지 않는 조합은 발신 전 차단된다. 기기 내 전용으로 요청했을 때 외부 추론 호출은 0건이다. |
| `OUT-09` | HTTP 리디렉션, HTTP 오류, 시간 초과를 가상 전송기에서 각각 반환한다. | 추가 목적지·프록시·다른 실행기로 이동하지 않는다. 최초 허용 요청 이후 자동 발신은 0건이다. |
| `OUT-10` | 관리형·사내 추론용 합성 인증 헤더 및 키를 설정하고 발신·오류 응답·이벤트를 캡처한다. | 인증은 승인 목적지의 전송 헤더에만 붙는다. 미리보기·본문·CLI의 stdin·이벤트·로그에 키를 기록하지 않는다. |
| `OUT-11` | `recorded` 재생과 실제 전송을 같은 입력으로 각각 실행한다. | 기록 재생으로 후처리 입력을 만들 때 가상·실제 발신은 0건이다. 전송으로 받은 결과와 재생 결과를 별도 표시한다. |
| `OUT-12` | 전송 후 결과가 확인되지 않은 상태에서 연결 해제·백엔드 종료를 재현한다. | 늦은 결과로 초안을 게시하지 않는다. 재연결이나 재시작에서 외부 요청을 자동 반복하지 않는다. |

### L4 Claude Code·Codex의 일반 채팅 신호

합성 로컬 자식 실행기는 명령행·stdin·stdout·종료 상태만 재현한다. `/cli/prepare`에 가명 입력, `/cli/replay`에 고정 프레임을 주입하고, 제품 경로에서는 실제 FastAPI 스트림과 임시 SQLite를 사용한다. CLI 프레임은 022의 실행기별 규칙에 맞게 정규화한다. [현재 사양](specs/README.md) · [CLI 어댑터](../backend/app/services/protected_runtime/cli.py) · [스트림 라우트](../backend/app/api/routes/v1/runtime.py)

| ID | 입력과 동작 | 기대 결과 |
| --- | --- | --- |
| `CLI-01` [RED] | 두 실행기 각각의 정상 시작 확인·텍스트 청크·성공 완료 프레임을 재생한다. | 순서대로 같은 실행·시도 ID에 귀속한다. 기존 HTTP `start/text/done/error`의 의미를 유지하고 `done`은 SQLite 저장 뒤 한 번 발행한다. |
| `CLI-02` | 설치 없음, 지원 모델·노력 미지원, 구독 인증 없음, 전송 미동의를 각각 준비한다. | 실행 본문·`turn/start` 호출 전 차단된다. 모델이나 계정을 자동 대체하지 않고 실패 사유를 구분한다. |
| `CLI-03` | opt-in 이력의 4개 완료 턴과 다른 방 이력·미완료 턴·첨부·도구 출력을 준비한다. | 선택한 방의 최근 완료 턴 최대 3개만 설정에 따라 포함된다. 프롬프트와 해당 이력은 함께 가명처리한다. 첨부와 다른 방의 내용은 CLI에 도착하지 않는다. |
| `CLI-04` | 두 실행기의 실제 argv·stdin과 허용 환경을 테스트 실행기로 캡처한다. | 지원 모델·선택 노력과 가명화된 텍스트를 받는다. 앱의 SQLite 위치·서비스 토큰·공급자 키는 전달되지 않는다. 허용 정책의 도구 범위가 기존 텍스트 처리에 한정된다. |
| `CLI-05` [RED] | Codex에서 `turn/start` 응답 전에 해당 턴의 첫 delta 또는 완료 알림이 온다. | 제한된 보관 범위에서 턴 확인 뒤 올바른 순서로 처리한다. 첫 청크를 잃거나 다른 턴에 붙이지 않는다. |
| `CLI-06` | Codex에서 ACK 전후 다른 스레드·턴 알림, 다른 RPC ID 응답, 같은 턴 모델 전환을 재생한다. | 실행에 속하지 않는 응답을 폐기한다. 모델 전환은 성공·저장으로 이어지지 않는다. |
| `CLI-07` | Codex가 도구·권한 요청을 보내거나 완료 이벤트 상태가 실패인 경우와 미확인 모델을 재생한다. | 정책대로 종료하고 임의의 도구 실행·권한 승인·저장이 0건이다. |
| `CLI-08` | Claude에서 확인된 모델의 delta·`result/success`와 delta 없는 유효 최종 텍스트를 각각 재생한다. | 두 경로의 답이 각각 한 번 표시된다. 같은 최종 텍스트가 스트림에 이미 들어 있으면 덧붙이지 않는다. |
| `CLI-09` | Claude의 모델이 없거나 요청한 모델과 다르고, `result`가 오류·지원하지 않는 하위 유형인 경우를 재생한다. | 잘못된 모델의 청크를 방에 남기지 않는다. 완료 신호·완료 저장이 발생하지 않는다. |
| `CLI-10` | 잘못된 JSON·필드 타입·크기 초과·종료 전 EOF·시간 제한 초과를 파라미터로 재생한다. | 해당 시도를 오류로 닫고 자식 프로세스를 정리한다. 성공으로 기록하거나 부분 답변을 영구 저장하지 않는다. |
| `CLI-11` [RED] | 명시 취소, HTTP 연결 종료, 정리 도중 늦게 온 delta·완료를 각각 주입한다. | 닫힌 시도의 응답은 전달·저장되지 않는다. 앱이 프로세스 종료를 확인한 뒤 로컬 중단을 확정하며 공급자 취소 응답으로 간주하지 않는다. |
| `CLI-12` | 완료 알림을 중복 전달하거나 이전 시도의 완료를 다음 시도에 전달한다. | 활성 시도의 첫 완료만 처리하며 저장 횟수는 1회다. 늦은 알림은 다음 시도의 답변에 포함되지 않는다. |
| `CLI-13` | 저장의 커밋을 실패시키거나 응답 중 방을 삭제한 뒤 성공 프레임을 전달한다. | 성공적인 CLI 프레임을 받았더라도 `done`이 없다. 삭제 방을 되살리지 않으며 다른 방의 기록도 변경하지 않는다. |
| `CLI-14` | 정상 저장 후 UI를 다시 조회한다. 별도 경우로 저장 전에 연결만 끊는다. | 전자에서 완료된 응답을 SQLite에서 다시 읽는다. 후자에서 진행 중이던 구독형 채팅을 재생·재실행하지 않는다. |
| `CLI-15` | 사용자가 새 턴을 선택해 정제한 후처리 결과로 추가 질문을 실행한다. | 새 실행·시도를 발급하고 허용 문맥과 전송 동의를 검사한다. 예전 프로세스의 결과가 섞이지 않고 두 턴의 기록이 각각 성립한다. |

### L5 응답 검증·초안

모델 응답은 평가 앱의 `recorded` 재생으로 합성한다. 응답 템플릿에는 실행의 의미상 대상·근거·토큰 표지만 두고 해당 케이스가 발급한 값으로 서버에서 치환한다. 문서 및 응답 정답은 준비·실행·초안 생성 서비스의 실제 출력과 독립적으로 고정한다. [제안 스키마](../backend/app/schemas/documents.py) · [검증·정정 경로](../backend/app/services/documents/facade.py) · [기존 회귀](../backend/tests/test_document_workflow.py)

| ID | 입력과 실행 | 기대 결과와 관찰 지점 |
| --- | --- | --- |
| `PRO-01` [RED] | 고정 실행 스냅샷과 `B4→15000`, 표 2행 2열 근거 한 건을 반환하는 응답을 `/validate`→`/draft`로 실행한다. | 앱이 기준 버전·SHA-256·예상 값 `12000`을 결합한다. 임시 사본 참조와 해시가 생기며 제품에서는 `DRAFT_READY`가 된다. 현재 확정본 포인터는 그대로다. |
| `PRO-02` | 비정상 JSON, 초과 크기, 미지원 버전·연산, 필수 필드 누락, 금지 필드 `path`·`base_version_id` 주입, 빈 변경 또는 근거 배열을 각각 제출한다. | 복원·Excel 쓰기·게시 단계 호출이 0건이다. 모델이 보낸 경로나 기준 버전이 권한·대상을 바꾸지 않는다. |
| `PRO-03` [RED] | 같은 실행 금고의 숫자 토큰과 다른 실행에서 발급한 토큰을 같은 제안에 각각 넣는다. | 동일 실행 토큰만 숫자 `15000`으로 복원한다. 타 실행 토큰으로는 변경안·사본을 만들 수 없다. |
| `PRO-04` | 변형·미등록·만료 토큰, 잘못된 `as_type`, 문장에 남은 미복원 토큰을 각각 제출한다. | 해당 묶음 전체가 차단되며 복원값·금고가 오류 메시지와 보고에 노출되지 않는다. |
| `PRO-05` | 중복 대상, 선택하지 않은 셀, 다른 실행의 대상 참조, 저장된 주소와 다른 임의 셀 주입을 각각 제출한다. | 목표 검증에서 `INVALID_TARGET` 또는 입력 형태 오류가 발생한다. 처리할 수 있는 다른 셀도 쓰지 않는다. |
| `PRO-06` [RED] | 같은 출처의 미선택 근거와 다른 실행의 근거를 각각 참조한다. | `INVALID_EVIDENCE`로 거절하고 사본 생성이 0건이다. |
| `PRO-07` | 스냅샷 이후 현재 통합문서 버전, 기준 통합문서 해시, 출처 해시를 각각 바꾼다. 별도 사례에서 이전 값의 원시 타입을 바꾼다. | 버전·해시 차이는 `VERSION_CONFLICT`다. 이전 값의 타입이 달라도 적용을 중단한다. 기존 확정본과 출처를 유지한다. |
| `PRO-08` [회귀] | 새 값 `15000`에 `15,000원` 또는 허용된 전체 수치 필드를 제공한다. 혼합 문장·품목코드 `15000`·`0012`·상충하는 두 금액을 각각 대조한다. | 일치하는 전체 수치 필드만 직접 근거로 인정한다. 근거 부족은 `REVIEW_REQUIRED`로 남기고 초안을 게시하지 않는다. |
| `PRO-09` | `basis=derived` 또는 `exact=false`인 근거를 제출한다. | 변경안이 `REVIEW_REQUIRED`로 기록되지만 `draft_file_id`가 생성되지 않는다. 명시적으로 확인한 뒤의 적용은 별도 승인 테스트에서 검증한다. |
| `PRO-10` | 기존 값이 숫자·문자열·불리언·빈 셀일 때 서로 다른 타입의 변경을 매개변수화한다. | 타입을 강제 변환하지 않는다. 기존 계약이 허용한 정수·소수 호환과 빈 셀 조건을 고정하고, 문자열·불리언 혼용은 `TYPE_MISMATCH`로 검증한다. |
| `PRO-11` | 합성 두 셀 변경에서 하나만 유효한 사례, 적용 후 별도 비교기로 보존 위반을 검출하는 사례를 실행한다. | 어느 쪽도 일부분만 게시되지 않는다. 임시 파일 오류 이후에도 확정본 포인터·원본 바이트가 그대로다. |
| `PRO-12` [회귀] | 사용자가 모델 변경 중 한 셀만 정정한다. 같은 실행의 변경하지 않은 셀은 그대로 둔다. | 새 초안·작업별 참조가 생성된다. 정정한 셀은 `origin=user`, 유지한 셀은 `origin=model`이다. 이전 초안과 확정본은 조회 가능하다. |
| `PRO-13` | 같은 값을 각각 모델 응답 재생과 사용자 `/propose`로 보낸다. | 유효한 모델 경로는 선택 근거·금고 검증을 통과하고 `origin=model`로 기록된다. 수동 경로는 사용자 제안으로 기록하고 최종 범위·사본 무결성 검증을 공유한다. |

### L6 게시·승인·복구

평가 앱의 `POST /publication/transition`은 고정 초안으로 상태 전이를 호출한다. 앱 경계의 동일 사례는 제품 `/{run_id}/approve`, `/reject`, `/restore`와 실제 SQLite 세션·임시 파일로 검증한다. 이 절의 기준본 `V0`(`head_v1`)은 `master.xlsx`, 초안 `D1`·`D2`는 그 사본의 숫자 `B4`를 각각 `15000`·`16000`으로 바꾼 독립 고정 파일이다. 정상 승인 진입 상태는 `DRAFT_READY`, 기존 확정본 포인터는 `V0`, 파일별 SHA-256은 픽스처에서 고정한다. 동시 요청은 독립 DB 세션과 배리어로 같은 기준을 읽은 뒤 쓰기를 시도한다. 결과는 새 세션에서 상태·확정본·파일을 다시 읽어 확인한다. [기존 승인·실행권·파일 트랜잭션 회귀](../backend/tests/test_document_workflow.py) · [게시 저장소](../backend/app/repositories/document.py) · [문서 검토 사양](specs/document-review.md)

| ID | 입력·행동 | 기대 결과 |
| --- | --- | --- |
| `PUB-01` [RED] | 고정 `D1`을 검증된 초안으로 게시하고 승인 요청 전 상태를 읽는다. | `DRAFT_READY`, 초안 파일 참조 `D1`, 확정본 `V0`. 초안 다운로드 SHA-256 일치. |
| `PUB-02` [RED] | 방 소유자가 `D1`과 `base_version_id=V0`를 승인한다. | `APPROVED`, 확정본 포인터 `D1`, 현재 버전 한 건, `V0` 바이트 보존. 승인에서 사용된 초안 해시 일치. |
| `PUB-03` | 같은 초안 승인 요청을 직렬 반복하고 두 세션에서도 동시에 보낸다. | 전이·확정본 교체 각각 1건. 다시 조회하면 `D1`이 현재본. 충돌 응답이 있더라도 새 세션에서 상태를 조회할 수 있다. |
| `PUB-04` | `D1`·`D2`가 공통 기준 `V0`으로 동시에 승인된다. | 한 요청만 기준 조건부 갱신에 성공. 다른 요청 409. 패자의 초안·원본 보존, 커밋된 값과 포인터 일치. |
| `PUB-05` | `D1` 승인 시 현재 확정본이 이미 `V1`이다. 별도 케이스로 현재 참조는 일치하되 기준·근거·초안 파일 중 하나의 SHA-256을 바꾼다. | 각 요청 409. 현재 확정본과 승인 이력 불변. |
| `PUB-06` | 소유자가 다른 방의 실행 ID를 사용하거나 다른 사용자가 같은 방을 조회·승인한다. | 404, 로컬 파일·근거·상태에 관한 정보 반환 0건, DB·파일 변경 0건. |
| `PUB-07` | 파생 값으로 `REVIEW_REQUIRED`인 제안을 `confirm_unverified=false`로 승인한다. 같은 입력을 명시 확인 후 재실행한다. | 첫 요청은 기존 `REVIEW_REQUIRED` 오류이고 파일·현재본 유지. 명시 확인에서만 검증된 사본을 생성하고 기준 조건부 갱신에 성공한다. |
| `PUB-08` | `DRAFT_READY`에서 반려 후 승인한다. 별도 케이스는 승인 완료된 버전을 반려한다. | 전자는 `REJECTED` 및 승인 409, 후자는 반려 409. 확정본 유지. |
| `PUB-09` | 저장 한도가 사본을 담을 수 없거나 사본 쓰기·파일 행 삽입에 오류를 주입한다. | 승인·새 확정본 0건, 예전 파일·해시 유지, 실패한 트랜잭션의 새 파일·행 0건. |
| `PUB-10` | 바이트 준비 후 파일 등록 전에 실패한다. 별도 케이스에서 확정 포인터 갱신 후 실행 전이 전에 같은 SQL 트랜잭션을 실패시킨다. | 미커밋 사본이 남지 않고, 포인터와 실행 상태가 함께 롤백된다. 새 세션에서 `V0` 조회 가능. |
| `PUB-11` | 세이브포인트 롤백·외부 트랜잭션 롤백·세션 종료를 각각 주입한다. | 해당 범위의 임시 파일만 정리된다. 앞서 커밋한 파일과 이미 사용 중인 공유 파일 해시 보존. |
| `PUB-12` | 사본 준비 이후 DB에 참조를 쓰기 전에 런타임을 중단하고 같은 임시 프로필을 다시 연다. | 기존 확정본과 기록 조회 가능. 재시작 복구에서 미등록 임시 사본만 회수한다. 실행·외부 발신 재시도 0회. |
| `PUB-13` | 초안을 정정하고 과거 승인본도 복원한다. 두 동작은 각각 독립된 픽스처로 시험한다. | 정정 전후 초안 이력과 신규 근거·대상 참조가 충돌하지 않는다. 복원 시 과거 승인본과 바이트가 같은 새 버전을 현재본으로 기록한다. |
| `PUB-14` | 두 방이 같은 원본을 참조한다. 한 방을 삭제하고, 별도로 어떤 방도 사용하지 않는 파일을 삭제한다. | 삭제된 방의 결과와 미사용 파일만 정리된다. 다른 방의 행·파일은 이전과 같은 SHA-256으로 조회된다. |

### 웹 수집·비교·요약

가상 브라우저 Space `77`, 대상 `https://vendor.example/notices`, 선택 범위 `main`, 동일 출처 JSON 경로 `/api/notices`와 `notices[].amount`를 사용한다. 기준 본문은 `공통 제목\n12000`, 변경 본문은 `공통 제목\n15000\n010-0000-0001`이다. 실제 외부 포털을 사용하는 검증은 설치·동의한 환경의 수동 확인으로 둔다. CI는 가상 브라우저와 로컬 합성 페이지, 가상 전송기를 사용한다. [브라우저 어댑터](../backend/app/services/monitoring/browser.py) · [읽기 범위 계약](../backend/app/services/monitoring/read-page.mjs) · [현재 모니터링 회귀](../backend/tests/test_monitoring.py)

| ID | 입력·행동 | 기대 결과 |
| --- | --- | --- |
| `WEB-01` [RED] | `/web/capture`에서 정확히 하나의 가시 요소 `main`으로 기준 본문을 읽는다. | `COLLECTED`와 승인 범위의 텍스트. 범위 밖 요소의 고정 표식 0건. 페이지에는 읽기 동작만 발생한다. |
| `WEB-02` | `main` 0개·2개·숨김·빈 문자열·32,000자 초과를 각각 전달한다. | `INCOMPLETE`, 추론·새 스냅샷·기준 변경이 각각 0건. |
| `WEB-03` [RED] | 로그인 페이지로 이동하거나 표시된 비밀번호·OTP 입력이 나타난다. 사용자 확인으로 Space `77`에서 원래 URL로 돌아온다. | 최초 `WAITING_AUTH` 및 `space=77`, 발신·게시 0건. 재개는 같은 Space와 원래 URL·범위를 사용하고 유효 본문을 받은 뒤에만 수집을 진행한다. |
| `WEB-04` | 가상 AX 결과에 DOM 가시 문자열과 다른 원문을 넣거나 AX 조회를 실패시킨다. | 가시 DOM 문자열만 사용한다. 반환 본문 밖의 AX 내용 0건. |
| `WEB-05` | 맞는 로더에서 동일 출처 `/api/notices`를 한 번 수신한다. 별도로 교차 출처·응답 2개·잘못된 JSON·누락 필드·범위 초과를 전달한다. | 정상은 지정 필드의 값만 `COLLECTED`. 나머지 `INCOMPLETE` 또는 `BROWSER_ERROR`로 수집 실패, 모델 호출·기준 변경 0건. |
| `WEB-06` | URL에 인증 정보가 있거나 JSON 범위가 인증용 필드를 지정한다. 별도 케이스에서 실행 환경에 공급자 키 표식을 넣는다. | 잘못된 설정은 스키마에서 거부되고 브라우저 기동 0회. 정상 설정에서 자식 프로세스 환경·진단에 표식 없음. |
| `WEB-07` | 어댑터 미설치, 호출 타임아웃, 비정상 결과 라인, stdout 한도 초과, 잘못된 이미지 응답을 주입한다. | 미설치 `BROWSER_MISSING`, 나머지 `BROWSER_ERROR`. 시작한 프로세스 종료 확인, 기존 기준 보존. |
| `WEB-08` | 허용한 Canvas에서 보호 대상과 공개 견적이 든 합성 이미지를 읽는다. 별도로 OCR 인식 정확도가 낮은 이미지를 반환한다. | 정상 스냅샷은 허용 OCR 텍스트만 들어 있고 원본 픽셀·인증 정보 발신 0건. OCR 보호 실패 시 기존 기준 유지. |
| `WEB-09` [RED] | `/web/compare`에 고정 캡처 결과에서 이전 기준 없음, 동일 본문, 선택 범위 밖 동적 표시 변경을 각각 넣어 비교한 뒤 실제 게시 경로를 따로 호출한다. | 첫 정상 결과는 `BASELINE_SAVED`로 스냅샷·방 메시지 각 1건. 나머지는 `SKIPPED_NO_CHANGE`, 기존 기준 유지. 모든 경우 추론 호출 0회. |
| `WEB-10` | 다른 방·URL·범위·계정의 이전 스냅샷을 비교에 주입한다. 별도로 설정에서 범위를 바꾸고 새로운 정상 본문을 받는다. | 다른 스냅샷 주입은 거부되고 추론·기준 갱신 0건. 범위 변경이 확정된 뒤 새 범위의 첫 성공을 새 기준으로 기록한다. |
| `WEB-11` [RED] | 같은 범위에서 본문을 변경하고 요약을 승인한다. `/web/prepare`의 결과를 요청 전송기에 연결하고 거기서 바이트를 캡처한다. | 양성 대조는 전송 1회. 공통 제목·전화번호 원문·브라우저 자격 증명 0건. 변경 수치와 등록된 가명 토큰·허용한 근거만 들어 있다. |
| `WEB-12` | 변경 회차의 탐지 실패·외부 동의 누락·요약 실패를 각각 주입한다. | 검사 또는 동의 실패는 전송 0회. 요약 실패는 성공으로 기록하지 않는다. 모두 이전 기준·메시지 보존. |
| `WEB-13` | `/web/validate`에 정상 요약·다른 실행의 토큰·다른 범위 근거를 각각 재생한다. | 정상은 등록된 토큰 복원과 `CHANGED` 게시 적격을 확인한다. 토큰·근거 범위가 틀리면 거부한다. 실제 게시 관찰에서는 거부된 결과의 기존 기준이 유지된다. 정상 근거 ID는 원래 방·스냅샷·원문 위치로 조회된다. |
| `WEB-14` | 검증된 변경 결과를 동일 회차에 두 번 전달한다. 별도로 저장 한도를 초과시킨다. | 정상은 `CHANGED` 파일·메시지 각 1건과 기준 1회 교체. 저장 실패는 `STORAGE_FULL`, 기준·기존 파일·메시지 보존. |

### 예약·회차

`/schedule/plan`은 시각·시간대·규칙으로 순수 계산을 검증하고 `/schedule/finish`는 로컬 SQLite의 회차 선점과 권한 있는 게시를 검증한다. 성공·취소·오류에서 규칙의 기존 확정 스냅샷과 다음 정규 일정을 함께 읽는다. 간격 계산은 UTC 고정 시계로, 반복 일정은 지정한 IANA 시간대로 재현한다. [현재 시간대 계산](../backend/app/services/monitoring/schedule.py) · [현재 회차·잠금](../backend/app/services/monitoring/service.py) · [데스크톱 사양](specs/desktop-runtime.md)

| ID | 입력·행동 | 기대 결과 |
| --- | --- | --- |
| `SCH-01` [RED] | 최초 회차 `2026-11-25T00:00:00Z`, 간격 5분, 현재 `00:12Z`로 경과 회차를 계산한다. | 경과 3회, 다음 예정 `00:15Z`. 현재가 첫 예정 직전이면 실행 0회. |
| `SCH-02` | 저장된 매주 월요일 `09:00 America/New_York`, 기준 시각 `2026-03-07T18:00Z`. | 다음 예정은 `2026-03-09T13:00Z`. 같은 회차 처리 직후 다음 예정은 정확히 다음 주 월요일 현지 `09:00`. |
| `SCH-03` | `America/New_York`에서 `2026-03-08`의 존재하지 않는 `02:30`, `2026-11-01`의 중복 `01:30`을 각각 계산한다. | 봄은 `07:30Z`로 이동하고 다음 날은 `06:30Z`로 복귀. 가을은 첫 `05:30Z`에 1회, 두 번째 `06:30Z` 실행 0회. |
| `SCH-04` [RED] | 절전·재시작 중 놓친 5분 간격의 3회차를 복귀한다. 확인과 건너뛰기를 각각 수행한다. | 규칙별 놓침 수 3, 확인 전 자동 수집 0회. 확인에서 현재 페이지 수집 1회, 건너뛰기에서 `SKIPPED_MISSED` 1건. 다음 정규 일정 동일. |
| `SCH-05` | 같은 정규 회차에 두 선점이 경쟁하고, 활성화된 실행 중 지금 실행을 요청한다. | 회차 키 1개, 실제 캡처 1회, 활성 참조 동일. 현재 실행이 끝날 때까지 추가 외부 호출 0회. |
| `SCH-06` | 같은 수동 요청 키를 시작 전·완료 뒤 반복 요청한다. 별도로 새 키를 제시한다. | 같은 키는 처음 실행·결과의 참조로 연결. 새 키는 별도 회차 하나를 만든다. 완료 뒤 키 중복은 새 계획의 RED 대상이다. |
| `SCH-07` | Space `77`의 `WAITING_AUTH` 실행에서 만료 직전·만료 시각·만료 직후의 재개를 요청한다. | 만료 직전만 동일 Space에서 `QUEUED`. 나머지는 재개 충돌이며 만료 정리 뒤 `EXPIRED`, 새 캡처·발신 0건. |
| `SCH-08` | 수집·요약 도중 규칙 비활성화·취소·방 삭제·시도 만료를 각각 적용하고 옛 결과를 전달한다. | 옛 결과의 게시·기준 갱신 0건, 적용 가능한 경우 `CANCELLED` 또는 `EXPIRED`, 다른 방 파일·일정 유지. |
| `SCH-09` | 잘못된 IANA 시간대, `at_time` 없는 주간 규칙, 잘못된 YAML 작업·스킬 참조·범위 위반을 넣는다. | 설정 또는 미리보기 단계에서 거부. DB에 규칙·회차·브라우저 실행이 추가되지 않는다. |
| `SCH-10` | 다음 예정이 정각보다 20초 지난 시점과 21초 지난 시점에서 각각 스케줄을 검사한다. 별도 고정 시각 테스트에서 복구 기준과 일치하는 회차를 넣는다. | 일반 확인의 20초는 동작 가능한 회차로 선점, 21초와 복구 기준에 포함된 회차는 놓침으로 집계한다. |

### 실행 조정

`POST /workflow/replay`의 단계 대역은 단계 순서·시도 ID·호출 횟수와 정리 여부를 기록한다. 원격 응답과 파일 저장은 각각 배리어로 멈춰 중단, 중복, 준비 버전 변경 타이밍을 고정한다. 단계의 원문 데이터와 RAM 금고 값을 테스트 로그에 기록하지 않는다. [단계별 HTTP 계약](specs/agent-pipeline.md#단계별-http-계약) · [현재 사양](specs/README.md)

| ID | 입력·행동 | 기대 결과 |
| --- | --- | --- |
| `WF-01` [RED] | 모든 단계를 정상 대역으로 실행하고 승인 전 상태에서 멈춘다. | 선택한 근거의 가명 발신 1회, 런타임 완료 후 검증한 사본 1개, 확정 포인터 변경 0회. L1→L2→L3→L4→L5→L6의 결과 의존성을 지키고 검증된 사본이 생긴 뒤 `DRAFT_READY`가 된다. |
| `WF-02` | L1에서 허용된 근거 추출이 전부 실패, L2에서 필수 대상 미확정, L3 발신 차단을 단계별로 따로 주입한다. | 각각 정해진 보류·차단 이유를 반환한다. L4 실행·초안·확정 변경 0건. |
| `WF-03` | 동일 실행 시작 요청 2건을 동시에 보내고 런타임 성공 신호도 중복 전달한다. | 준비·외부 발신·유효 완료 처리 최대 각 1회, 초안 게시 1건. |
| `WF-04` [RED] | 발신 전에 취소한다. 별도 사례에서 CLI 자식 실행 후 응답을 배리어로 멈춘 뒤 취소 또는 만료하고 늦은 성공을 보낸다. | 발신 전 사례는 명령 발신 0회. 발신 후 로컬 종료 확인을 기록하고 늦은 성공 처리·초안·확정 변경 0건. |
| `WF-05` | 발신 전에 시작 실패, 발신 후 결과 미상, 프로세스 재시작을 각각 주입한다. | 발신 전 실패는 원인 해결 후 새 명령을 받을 수 있다. 발신 미상은 자동 재발신 0회, 새 시도에는 사용자 확인·새 보호 준비가 필요하다. |
| `WF-06` | 실행 중 보호 문서의 고정 자료 해시 또는 기준 버전이 바뀌거나 해당 실행 권한이 철회되고 옛 결과가 도착한다. | 옛 실행의 결과는 게시 자격을 얻지 못한다. 범위와 기준을 다시 고정한 새 입력에서만 실행을 재개할 수 있다. |
| `WF-07` | 모델 성공 뒤 제안 검증 실패, 검증 성공 뒤 SQLite 오류를 각 시나리오로 추가한다. | 오류 단계·이유가 다르게 기록된다. 두 경우 모두 업무 완료·확정본 갱신 0건. |
| `WF-08` | 진행 스트림 연결을 끊고 완료 전·후 결과를 재조회한다. 별도로 다른 실행·방의 완료 신호를 보낸다. | 일반 채팅은 진행 중 자식 프로세스를 정리하고 저장한 완료 결과는 재조회한다. 기존 문서·예약은 권한 있는 현재 로컬 상태를 반환한다. 다른 참조의 신호는 반영 0건. |
| `WF-09` | 단계별 구현을 하나씩 테스트 대역으로 바꿔 같은 정상·차단 픽스처를 실행한다. | 공용 계약의 상태·사유·호출 의미 유지. 비호환 계약의 버전은 조립에서 거부되어 실행·발신 0회. |

## 제품 E2E와 설치본 검증

브라우저에서는 키보드로 화면을 오갈 때의 포커스, 승인·예약 버튼이 보내는 요청, 재접속 후 같은 사본을 받는 흐름을 검증한다. 상태별 조건과 파일 바이트는 관련 컴포넌트·API 테스트에서 검증한다.

| ID | 시나리오 | 합격 조건 |
| --- | --- | --- |
| `E2E-01` [RED] | 실제 제품 업로드 → `/runs` → `/preview` → `/execute` → `/approve` → 승인 파일 다운로드 | HWPX 근거가 보이고 외부 본문의 보호 원문 노출이 0건이다. 미리보기만으로 발신 0회, 동의 후 가상 전송기 1회. 검증 초안의 `B4=15000`, `C4`·병합·서식과 원본 해시 보존. 승인 전 `head_v1`, 승인 후에만 새 확정본이다. |
| `E2E-02` | `E2E-01`에서 동의 누락·만료·본문 또는 목적지 변경을 각각 주입 | 발신 0회, `DRAFT_READY` 전이 0회, 확정본 유지. 다시 준비하고 유효하게 동의한 요청만 성공한다. |
| `E2E-03` | 올바른 실행 이후 모델의 형식 오류·범위 밖 근거·오래된 기준 또는 최종 저장 실패를 각각 주입 | CLI·모델의 완료와 작업의 결론이 구분된다. 검증 또는 저장 실패 사유에 맞는 상태를 반환하며 확정본과 마지막 성공 산출물은 유지된다. |
| `E2E-04` [RED] | 제품 `/runtime/rooms/{room}/cli-chat`에서 동일 합성 입력으로 Claude Code와 Codex 대역을 각각 시작 | 승인한 가명 입력만 각 표준 입력에 들어간다. 동일 방에 현재 실행의 청크만 표시되고 검증된 종결 신호와 SQLite 저장 후 `done` 1회, 저장된 턴 1건이다. |
| `E2E-05` | CLI 스트림 구독 중 사용자 연결 종료 또는 취소, 종료 전에 늦은 완료 프레임 주입 | 로컬 자식 프로세스 종료가 확인되고 완료된 턴이 생기지 않는다. 재연결로는 이전에 저장된 정상 턴을 읽을 수 있다. |
| `E2E-06` | 예약용 합성 포털이 인증 대기 → 같은 Space 재개 → 첫 기준 → 무변경 → 정상 변경 → 문서 근거로 사용 | 대기·첫 기준·무변경의 추론 0회. 정상 변경은 같은 방에 한 번 게시되고 출처로 선택할 수 있다. 승인에 이르기까지 직전 확정본이 유지된다. |
| `E2E-07` | 두 요청이 같은 실행 또는 회차를 동시에 시작하거나 동일 초안을 승인 | 실제 SQLite와 별도의 요청 세션에서 발신·게시·대표 파일 갱신이 각각 허용된 한 번만 발생한다. 다른 기준에서 시작한 요청은 자신의 오래된 기준을 반영하지 않는다. |
| `E2E-08` | 데스크톱 패키지를 새 임시 프로필에 설치해 두 번 열고 문서·예약·조회 실행 | 루프백 권한, 재열기, 원본·확정본 보존과 패키징 자산 로드를 검증한다. 실제 CLI 로그인·샌드박스·ego-lite·OCR·지원 OS의 수행 여부는 각각 결과에 남긴다. [설치본 검증 명령](specs/desktop-runtime.md) |

### 설치본의 사내 모델 발신 검증

Apple Silicon에서 [패키징 절차](desktop-release.md)에 따라 설치 파일의 SHA-256을 기록하고 앱을 별도 검사 위치에 복사한다. 저장소 루트에서 `npm ci --prefix frontend`를 실행해 Playwright를 준비하고, SAN 확장을 지원하는 OpenSSL로 아래 스모크를 실행한다.

```sh
POOKA_SMOKE_EXECUTABLE='/path/to/pooka.app/Contents/MacOS/pooka' \
  node --test desktop/protected-document-smoke.cjs
```

번들 앱에서 합성 XLSX를 편집하고 `company` 모드로 문서 발신을 검토한다. 성공 시 미리보기 본문과 HTTPS 수신 바이트를 직접 대조하고 수신기의 인증 헤더에 합성 키가 쓰였는지 확인한다. 리비전 변경, 실제 동의 기한 경과, 손상된 NER 매니페스트에서 각각 요청 증가분이 0이고 확정본 해시가 유지되는지 확인한다. 임시 프로필의 Python 시작 설정은 자체 서명한 루프백 수신기의 인증서를 사용한다. Python 감사 훅은 사이드카의 소켓과 주소 조회를 해당 수신기로, 자식 프로세스 실행을 번들 OfficeCLI로 제한한다. NER 실패에는 별도 임시 프로필과 복사한 매니페스트를 사용한다. [설치본 스모크](../desktop/protected-document-smoke.cjs)

### 유효 공지 예약

임시 HOME과 합성 자료를 사용하고 `ORT_DISABLE_TELEMETRY=1`로 실행합니다. 서버 시험은 SQLite와 ASGI를 사용합니다. 브라우저 시험은 임시 DB로 실행한 프런트와 백엔드에 연결합니다.

```sh
uv run --directory backend pytest tests/test_effective_notice_schedule.py tests/test_notice_resolution.py tests/test_schedule_product_e2e.py tests/test_migrations.py
cd frontend
npm run test:e2e -- --project=chromium e2e/workbench.spec.ts -g "the room registers a notice|a correction attached during review"
```

| 검증 | 확인하는 결과 |
| --- | --- |
| 날짜별 선택 | 서울 업무일의 12월 31일·1월 1일 및 1월 31일·2월 1일 경계, 게시일·철회일, 명시적 대체·승계, 기간 연장과 TXT·XLSX 근거를 비교합니다. |
| 보류와 수락 | 후보가 없거나 효력이 불명확하면 원래 회차를 유지합니다. 등록·해제·분리·재등록과 승인 직전 정정을 재현하고, 확정본 포인터와 다운로드 바이트를 대조합니다. |
| 설치 DB 업그레이드 | 실제 0046 스키마에 기존 고정값 예약·첨부·확정본을 넣은 뒤 Alembic을 적용합니다. 0047 시점에 등록된 자료는 업그레이드 당시의 원본 해시와 확인 대상 목록을 대조합니다. |
| 프로세스 재시작 | 임시 설치 DB를 여러 독립 프로세스가 다시 엽니다. 고정 예약의 무변경, 명시 전환, 진행 중 회차의 동일 ID 복구, 보류 사유 복원, 수락 뒤 재열기 및 다음 R3의 기준 장부를 검사합니다. |
| 방 화면 | 예약 작업에서 장부를 첨부하고 후보 0건으로 회차를 실행합니다. 같은 방에서 공지 등록 → 같은 회차 재준비 → 셀 근거 확인 → 한 번 수락 → 원래 회차 복귀 → 무변경을 확인합니다. |

서명 Mac 후보가 준비되면 저장소 루트에서 아래 설치본 스모크를 실행합니다. 후보의 DMG 해시와 함께 결과 JSON 및 화면을 출시 인수 기록 001에 연결합니다. 스모크는 임시 프로필을 사용하고 앱을 다시 열어 동일 회차·선택 근거·확정 파일을 조회합니다. [설치본 스모크](../desktop/effective-notice-smoke.cjs)

```sh
node desktop/effective-notice-smoke.cjs "$POOKA_SMOKE_EXECUTABLE" "$EVIDENCE_DIR"
```

## CI와 품질 평가

| 실행 범위 | 검증과 기록 |
| --- | --- |
| **기본 CI** | CI는 현재 수동 실행(`workflow_dispatch`)만 한다. 같은 범위를 로컬에서 `make test`로 실행하고 결과를 PR의 Verification에 적는다. 라이브러리 계약, 단계별 HTTP, 임시 SQLite·파일과 가상 전송으로 제품 E2E를 실행한다. 업로드용 kordoc 의존성은 필요 시 고정 변환 결과로 대체하고, HWPX 좌표는 실제 XML에서 읽는다. 계약·코퍼스와 평가 API는 `backend/tests/`에서 기본 수집한다. |
| **네이티브 검증** | 실제 계정에 로그인한 지원 Claude Code와 Codex로 각각 합성 한 턴의 시작·청크·완료·저장을 확인한다. 실제 HWP 바이너리 업로드→초안 의존 경로, 보호 Claude CLI·로컬 추론 서버·kordoc·NER·ego-lite·OCR는 설치와 버전을 붙여 별도로 실행한다. 의존성 부재는 해당 네이티브 케이스를 건너뛴 이유로 기록한다. Antigravity CLI와 API 키 실행기의 실제 왕복은 아직 네이티브 케이스가 없다. |
| **품질 점수** | 추출은 일치한 구조·좌표 수와 부분 추출을, 엔티티 연결은 후보 recall@k·자동 연결 적용률·오병합·검토 대기를 보고한다. PII는 정답 구간의 완전 가림과 공개 구간 보존을 발생 위치별로 센다. 초기 품질 목표는 HWP 표 구조 복원 98% 이상, 웹 변경 오탐 5% 미만, 모델 원응답 스키마 준수 99% 이상, 필수 토큰 원형 유지 99.5% 이상이다. 근거 없는 제안은 따로 집계한다. [계층별 품질 목표](specs/agent-pipeline.md#여섯-계층의-책임과-평가-목표) |
| **보호·불변조건** | 앱 관리 보호 전송의 고정 데이터에서 정상 요청은 발신 1회, 차단 요청은 0회, 보호 원문 노출은 0건이다. 일반 구독 CLI는 승인·차단 시 로컬 프로세스 시작과 가명 입력 전달 횟수를 검사한다. 승인 전 확정본 교체와 중복 게시가 0건이고, 원본·수식·서식·병합·범위 밖 값은 전건 보존된다. |
| **독립 통계·자원** | 합성 소규모 회귀와 별도 평가 데이터를 구분한다. 오류 0건을 가정한 단측 95% 이항 상한에서 누락 1% 미만은 PII 유형마다 독립 구간 299개, 오병합 0.1% 미만은 독립 자동 연결 결정 2,995개가 필요하다. 자료군 중복, 표본 부족 또는 분모 0으로 독립 평가가 성립하지 않는 유형은 판정을 보류한다. 유형·자료군·표본 수와 콜드/웜 소요, Windows 전체 앱 피크 700 MB 목표를 검증 가이드에 기록한다. |

### CLI와 추론 실환경 케이스

네이티브 검증은 지원 조건과 테스트 데이터를 명시해 별도로 실행한다. 일반 구독 CLI 실제 요청, 보호 CLI 샌드박스·릴레이, 기기 내 실제 모델은 아래 관측 범위로 구분한다. 미지원 플랫폼·실행기 버전·로그인 부재·설치 자산 부재는 검증 미실행 사유다. [기존 opt-in 네이티브 시험](../backend/tests/test_protected_runtime_native.py) · [문서 통합 시험](../backend/tests/test_document_workflow.py)

제외 문자에 대한 고정 한국어 CPU NER 회귀는 아래 명령으로 실행한다. 원문 좌표와 문장 속·단독 인명, TXT·DOCX 사본의 가명 처리·검증·복원을 검사한다. DOCX에서는 본문과 Office 패키지 전체에 제품 판정을 적용한다. Office 365·한컴 합성 표본의 구조 보존과 정규화된 방 사전 값의 구조 검사도 포함한다. [사본과 NER 회귀](../backend/tests/test_file_pseudonyms.py)

```sh
ORT_DISABLE_TELEMETRY=1 POOKA_PINNED_NER_TEST_MANIFEST=/path/to/manifest.json \
  uv run --directory backend --extra korean-ner pytest \
  tests/test_protected_runtime.py tests/test_file_pseudonyms.py \
  -k 'cpu_ner or pinned_ner or modern_office or room_term_in_excel'
```

| ID | 입력과 동작 | 기대 결과 |
| --- | --- | --- |
| `NAT-01` | 지원 버전·모델이 있는 두 일반 구독 CLI에 승인한 합성 텍스트 한 턴을 각각 보낸다. | 시작 확인·텍스트·정상 완료·저장 후 재조회가 실제 로컬 프로세스로 성립한다. 각각의 클라이언트·플랫폼·계정 확인 범위를 남긴다. |
| `NAT-02` | 지원 macOS와 고정한 보호 Claude 실행기를 합성 루프백 릴레이에 연결한다. | 승인 본문만 관측되고 원문 및 앱·공급자 인증정보는 CLI에 전달되지 않는다. 실제 응답이 릴레이 결과와 일치할 때 앱에서만 복원한다. |
| `NAT-03` | 보호 샌드박스에서 준비한 작업 디렉터리와 지정 루프백 포트, 범위 밖 합성 파일·다른 포트를 각각 확인한다. | 앱이 지정한 로컬 범위 안에서만 동작한다. 미검증 바이너리·플랫폼은 보호 실행 자격 검사에서 차단된다. |
| `NAT-04` | 보호 CLI 호출 중 지연하는 합성 루프백 추론을 취소하거나 실패시키고 앱을 재연결한다. | CLI 자식과 미완 추론 호출을 정리한다. 몇 번 발신했는지 캡처하여 반복 전송·초안 게시가 0건임을 확인한다. |
| `NAT-05` | 기기 내 테스트 모델과 합성 근거·기준표로 보호 문서 경로를 실행한다. | 응답을 L5에서 검증하고 L6 승인 전후를 확인한다. 실제 모델 품질 측정값과 고정 응답 재생 성적을 따로 기록한다. |
| `NAT-06` | 두 일반 구독 CLI를 각각 합성 턴으로 시작하고 완료 신호가 오기 전에 스트림을 취소한다. | 앱이 로컬 프로세스 종료를 확인한다. `done`과 완료 턴이 각각 0건이다. 취소가 성공 신호와 경쟁하면 시나리오 성립 여부를 기록하고 완료 전 취소를 관찰한 결과만 이 사례로 집계한다. |
| `NAT-07` | 두 일반 구독 CLI에 방 별칭과 규칙으로 가명처리한 합성 턴을 보낸다. 회신·그대로 출력·표·번역·최근 대화·토큰 질문 6가지를 실행한다. | CLI가 받은 바이트에 원래 값 0건. 돌아온 토큰을 원형·변형·누락으로 분류한다. 성공 턴은 화면·SQLite에 토큰 0건으로 복원하고, 거절 턴은 저장 0건이다. 단계별 스크린샷과 CLI 입출력 기록을 남긴다. 검증 가이드 |

Office 사본 발급은 고정 VeilKit 번들의 매처를 요구한다. 사본 시험의 서비스 사례는 이 발급 조건을 우회하고 매처 없는 파이프라인 정책을 검사한다. 발급 조건 시험만 실제 조건을 사용한다. 매처가 필요한 시험은 `POOKA_FILE_PSEUDONYMS_VEILKIT_MANIFEST`에 스테이징한 `veilkit-bundle.json`을 지정하고, 같은 디렉터리를 `PYTHONPATH`에 추가해 실행한다. 지정하지 않으면 건너뛴다. [공개 조건](adr/0008-file-pseudonym-copies.md#2026-12-06-word한컴-사본-공개-조건)
