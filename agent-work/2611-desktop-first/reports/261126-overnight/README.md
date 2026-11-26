# 2026-11-26 야간 자율 진행 요약

사용자 부재 중(03:20 예약 시작, 04:15 종료) `feat/agent-corpus-green` 브랜치에서 결정이 필요 없는 항목만 진행했다. 커밋·push는 하지 않았고 변경은 작업 트리에 있다. 작업별 결과·결정 필요·건너뜀은 각 파일에 있다.

## 먼저 볼 것

1. **결정 필요가 많은 두 파일.** [025 단계 API](261125_025_agent-stage-apis.md)(8건)와 [261126_001](261126_001_agent-corpus-green.md)(2건, 남은 xfail 5건의 원인).
2. **시작 전에 이미 끝나 있던 작업.** 261126_001 묶음 1~5는 이 예약 작업 전에 다른 세션(00:00~00:26)이 구현·검토했다. 이번에는 다시 검증만 했다.
3. **새로 생긴 것.** 평가 FastAPI 앱, 단계 실행기 6종, 보고서 CLI(`python -m evals.report`), 제품 HTTP 재생 3건. 제품 코드 변경은 `engines.restore_proposal` 분리 하나다(동작 동일).

## 작업별 결과

| 작업 | 상태 | 이번 결과 | 결정 필요 |
| --- | --- | --- | ---: |
| [261126_001](261126_001_agent-corpus-green.md) | progress | 묶음 1~5 재검증. 묶음 6·7은 결정 대기 | 2 |
| [025](261125_025_agent-stage-apis.md) | pending → **progress** | 평가 API·실행기·보고서 구현, 독립 리뷰 11건 반영 | 8 |
| [011](261125_011_agent-pipeline-eval.md) | progress | L1~L6 개별 실행 항목을 평가 API로 일부 충족 | 0 |
| [012](261125_012_agent-pipeline-backend.md) | progress | 제품 HTTP 재생 3건 추가, 열린 항목 대조 | 2 |
| [016](261125_016_document-contracts.md) | progress | 열린 항목 대조 | 2 |
| [022](261125_022_agent-runtime-contract.md) | pending | 링크 수정. 일부 수용 조건이 261126_001에서 구현됨 | 1 |
| [003](261125_003_local-pii-and-model-routing.md) | progress | 열린 항목 12건 대조(1건 백엔드 충족) | 2 |
| [002](261125_002_sqlite-desktop-storage.md) | progress | 열린 항목 10건 대조 | 0 |
| [007](261125_007_cli-agent-runtime.md) | progress | 열린 항목 6건 대조 | 1 |
| [010](261125_010_chat-room-web-monitoring.md) | progress | 열린 항목 12건 대조 | 1 |
| [005](261125_005_desktop-browser.md) | progress | 브라우저 사례 보류 사유 기록 | 1 |
| [013](261125_013_agent-pipeline-frontend.md) | progress | FE 작업이라 제외 | 1 |
| [001](261125_001_electron-local-runtime.md) | progress | Electron GUI 필요 | 1 |
| [009](261125_009_local-archify-mcp.md) | progress | 완료 조건 충족, `done/` 이동 대기 | 1 |
| [014](261125_014_assistant-ui-prototype.md) | progress | 완료 조건 충족, `done/` 이동 대기 | 1 |
| [015](261125_015_local-only-runtime.md) | progress | 완료 조건 충족, `done/` 이동 대기 | 1 |
| [017](261125_017_pooka-project-name.md) | progress | 완료 조건 충족, `done/` 이동 대기 | 1 |
| [004](261125_004_macos-desktop-release.md) | progress | 설치·서명 작업이라 제외 | 0 |
| [008](261125_008_bundled-skills-and-office-workflow.md) | progress | 설치본·GUI 필요 | 0 |
| [024](261125_024_design-system.md) | progress | GUI 검증 필요 | 0 |
| [020](261125_020_current-screen-inventory.md) | pending | UI/UX 작업이라 제외 | 0 |
| [021](261125_021_schedule-prompt-result.md) | pending | UI/UX 작업이라 제외 | 0 |
| [023](261125_023_zero-ui-workspace.md) | pending | UI/UX 작업이라 제외 | 0 |

## 전체 검증 (04:14)

| 검사 | 결과 |
| --- | --- |
| `make lint` (ruff check·format, ty) | 통과. `ty` 경고 15건은 기존 `app/` 코드의 경고이며 이번 변경과 무관 |
| `uv run --directory backend pytest tests/ --cov=app` | **632건 통과**, 13건 건너뜀, 5건 예상 실패(묶음 6 근거 대응 4건, 묶음 7 규칙 전용 발신 1건). 시작 시점 588건 + 새 테스트 44건 |
| `coverage report --format=total` | **76%** (기준 75% 통과) |
| `python -m evals.report` | 89건: 통과 27, pytest 비교 42, 보류 20, **실패 0** |
| `python -m evals.corpus_io` | 사례 89건과 고정 해시 확인. 정답 JSON·매니페스트 변경 없음 |
| Markdown 링크 | 에픽 문서·작업 문서·보고서 링크 깨짐 0건 |

독립 리뷰: 평가 API는 서브에이전트가 별도로 검토했고 지적 11건을 모두 반영했다. 열린 체크리스트와 기존 테스트의 대응은 다른 서브에이전트가 조사하고 해당 테스트를 실행했다.

## 하지 않은 것

- 커밋·push·PR 생성. 작업의 `done/` 이동(커밋 요청과 함께 진행).
- corpus 정답·해시 수정. 사례를 추가해야 할 곳(사례 없는 계획 경로 4개)은 결정 필요로 남겼다.
- GUI·설치본·실제 CLI 로그인·실제 브라우저·실제 NER/OCR 품질 측정, UI/UX 판단, 외부 네트워크 사용.
