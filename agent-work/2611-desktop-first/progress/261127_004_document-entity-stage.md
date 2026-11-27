---
id: "261127_004_document-entity-stage"
date: "2026-11-27"
task: "document-entity-stage"
epic: "2611-desktop-first"
status: progress
started-at: "2026-11-27"
related-code:
  - backend/app/services/documents/entities.py
  - backend/app/services/documents/facade.py
  - backend/app/schemas/documents.py
  - backend/pipeline/contracts/documents.py
spec: [docs/specs/document-review.md]
adr: docs/adr/0003-agent-runtime-contract.md
review: pending
acceptance:
  - 고정 SourceIR과 기준표, 해당 방의 승인 규칙으로 원문 위치·후보·연결 판정을 독립 검증한다
  - 동명·상충 식별자와 다른 방 또는 지난 버전의 승인은 후보나 검토로 남는다
  - 제품 실행은 승인 열과 현재 기준표가 맞을 때만 행 키를 부여하고 미승인·변경 시 기존 진단을 유지한다
links: [261125_013_agent-pipeline-frontend, 261125_016_document-contracts, 261125_025_agent-stage-apis, 261127_001_stage-ports-and-fixtures, 261127_003_document-source-stage, 261127_007_protected-workflow-integration]
---

# L2 문서 정규화와 엔티티 연결

## 목표

현재 `resolve_entity`는 확인한 식별자와 기준 행을 연결하고, 이름만 일치하는 경우 후보를 돌려준다. 이 판정과 앱의 승인 행 키 준비를 분리해 방·기준 버전이 고정된 문맥에서 단계별로 실행한다. [현재 엔티티 판정](../../../backend/app/services/documents/entities.py) · [문서 계약](261125_016_document-contracts.md)

## 범위

- 포함. `backend/pipeline/entities/` 입력에 고정 IR·기준표·방의 승인 스냅샷을 둔다. 정규화 결과, 원문 구간, 정렬된 후보와 연결 근거를 산출하고 제품 어댑터가 사용자 확인·방 귀속·기준 버전을 확인한다. 공용 헤더 분류나 문자열 규칙은 좁은 입력으로 받는다.
- 현행 제품의 자동 연결 기준은 검증된 식별자다. [025](261125_025_agent-stage-apis.md)의 승인 별칭 자동 연결은 합성 입력에서 평가한다. 제품 활성화와 방별 승인 규칙 저장은 [016 문서 계약](261125_016_document-contracts.md)에서 정책을 정한 뒤 앱 어댑터에서 맡는다. 단계는 승인 스냅샷을 입력으로 받고 규칙을 직접 저장하지 않는다.
- 001의 고정 계약을 쓰고 003의 IR은 대역으로 준비한다. 002의 Excel 읽기를 교체할 때도 승인 라벨 조회의 같은 결과를 사용한다. 식별 열 승인·선택 화면과 제출 UI 검증은 013이 맡는다. [공용 포트](261127_001_stage-ports-and-fixtures.md) · [Excel 읽기](261127_002_workbook-reader-stage.md) · [식별 열 화면](261125_013_agent-pipeline-frontend.md)

## 완료 조건

- [ ] `/resolve`에서 승인 식별자가 하나의 기준 행을 가리킬 때 자동 연결한다. 동명이인·상충 ID·후보 없음은 자동으로 합치지 않고, 후보 순서와 원문 구간을 재실행에서 보존한다.
- [ ] 합성 별칭 평가에서는 방·기준 버전이 일치하는 명시적 재사용 승인만 다음 실행의 자동 연결 입력에 포함한다. 이번 실행 한정 결정은 규칙 저장 0회이며 다른 방·오래된 버전·미승인 별칭은 검토 대상으로 남는다. 식별자 대소문자와 선행 0을 기존 계약대로 유지하고 화면의 원문 인용을 변형하지 않는다.
- [ ] 명시적 `entity_binding`과 바인딩이 없는 실행에서 각각 제품 결과와 현재 별칭 정책이 유지되는지 확인한다. 단계 단독 설치와 기준 구현을 대체한 계약 검증을 기록한다.

## 체크리스트

- [x] `uv run --directory backend pytest tests/test_document_grounding.py tests/test_eval_stage_app.py`
- [ ] [TDD 사례](../agent-pipeline-tdd.md#l2-정규화엔티티-연결)의 `ENT-01`~`ENT-08`에 적용 범위와 환경을 기록한다.

## 모듈 검증 체크포인트

2026-11-27 02:21 KST

- 확인한 경로. 순수 엔티티 판정을 분리하고 실제 화면 입력에서 식별 열과 검증된 행이 제품 API에 연결되는 것을 확인했다.
- 다음 수용 기준. 방 단위 자동 별칭 정책은 기존 제품 결정 후 활성화한다.
- [설치·브라우저·HTTP 검증 보고서](../phase-1-2-e2e-report.md)
