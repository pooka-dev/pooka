---
id: "261127_002_workbook-reader-stage"
date: "2026-11-27"
task: "workbook-reader-stage"
epic: "2611-desktop-first"
status: progress
started-at: "2026-11-27"
related-code:
  - backend/pipeline/contracts/workbook.py
  - backend/pipeline/workbook
  - backend/app/services/documents/ooxml.py
  - backend/app/services/documents/facade.py
  - backend/app/services/documents/columns.py
spec: [docs/specs/document-review.md]
adr: docs/adr/0003-agent-runtime-contract.md
review: pending
acceptance:
  - 식별 열을 승인한 제품 실행 생성과 미리보기에서 셀 값·식별 라벨·보호 헤더를 대체 구현이 읽으며 기본 읽기 세 가지의 호출은 0회다
  - 선택 좌표와 원시 값 타입, 표시값 진단, 앱 발급 대상 참조, 기준 버전과 기존 오류 응답을 보존한다
  - 읽기만 바꾼 제품 흐름에서 초안의 수식과 병합이 유지되고 승인 전 확정본은 바뀌지 않는다
links: [261125_016_document-contracts, 261125_025_agent-stage-apis, 261127_001_stage-ports-and-fixtures, 261127_007_protected-workflow-integration]
---

# L1 Excel 읽기 독립 교체

## 목표

독립 wheel과 사본 쓰기 교체는 이미 검증했다. 현재 `WorkbookAdapter.inspect_targets`는 기본 읽기 결과를 먼저 만들고 대체 구현을 교차 검사한다. 제품이 주입한 읽기 구현으로 대상 셀을 실제로 읽도록 교체 경계를 완성한다. [현재 어댑터](../../../backend/app/services/documents/ooxml.py) · [025 분리 기록](261125_025_agent-stage-apis.md)

## 범위

- 포함. 값 셀의 `inspect_targets`, 승인 식별 열의 `cell_labels`, 열 보호 규칙의 `inspect_headers`를 대체 가능한 읽기 경계에 둔다. `WorkbookStage` v1의 기존 소비자를 보존하고, 확장 계약이 필요하면 001에서 버전·변환을 합의한다. 앱은 입력 범위·계약 버전·기준 해시를 확인하고 승인용 대상 참조를 발급한다.
- 신뢰 경계. 주입한 읽기 구현은 앱과 같은 코드 신뢰 조건에서 검토한다. 기본 읽기의 결과를 다시 만들어 정답으로 고르는 교차 확인과 ZIP·XML 안전성 및 사본 보존 검사를 구분한다. 대상 좌표·순서·개수와 타입 검사는 유지한다.
- 001의 공용 포트와 정상·거절 사례를 재사용한다. 합성 XLSX로 도입을 시작할 수 있다. 007은 전체 파이프라인 교체 검증을 맡는다. 쓰기 구현의 재개발과 식별 열 승인 화면은 002의 범위 밖이다. [공용 포트](261127_001_stage-ports-and-fixtures.md) · [제품 조립](261127_007_protected-workflow-integration.md)

## 완료 조건

- [x] 실제 HTTP `POST /runs`에 합성 `entity_binding`을 보내고 저장한 보호 열 규칙을 적용해 `/preview`를 호출한다. 세 기본 읽기 함수가 호출되면 실패하는 대역을 두고 호출 0회를 확인한다. 대체 구현의 좌표·값·진단, 승인한 행 키와 보호 헤더가 근거 판정과 가명 미리보기에 반영된다.
- [ ] 문자열 `0012`와 숫자 `12`, 미지원 표시 형식, 수식 셀·병합 비기준 셀·손상 패키지를 각각 검사한다. 달라진 좌표나 기준에 승인 참조를 발급하지 않고, 승인 식별 라벨이 바뀌면 기존 판정대로 검토를 요청한다.
- [ ] 기존 쓰기와 별도 구조·보존 검사로 `B4` 변경, `C4` 수식과 `A1:C1` 병합, 승인 전 확정본 보존을 확인한다. 읽기 교체의 독립 설치·호출과 제품 실행을 각각 기록한다.

## 체크리스트

- [x] `uv run --directory backend pytest tests/test_pipeline_workbook.py tests/test_document_workflow.py tests/test_eval_stage_app.py`
- [ ] `CTR-06`, `CTR-07`, `XLS-03`, `XLS-05`, `XLS-09`, `XLS-10`의 새 적용 범위를 [TDD 사례](../agent-pipeline-tdd.md#excel-읽기사본-적용)에 표시한다.

## 모듈 검증 체크포인트

2026-11-27 02:21 KST

- 확인한 경로. 인증된 제품 HTTP 실행과 미리보기에서 주입한 읽기 3종을 사용하고 기본 읽기 호출 0회를 확인했다. 식별 열과 보호 헤더, 확정 포인터 보존, Chromium의 Excel 승인·복원을 확인했다.
- 다음 수용 기준. 출고 단계는 에픽과 함께 진행한다.
- [설치·브라우저·HTTP 검증 보고서](../phase-1-2-e2e-report.md)
