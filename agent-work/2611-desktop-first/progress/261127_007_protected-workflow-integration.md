---
id: "261127_007_protected-workflow-integration"
date: "2026-11-27"
task: "protected-workflow-integration"
epic: "2611-desktop-first"
status: progress
started-at: "2026-11-27"
related-code:
  - backend/app/api/routes/v1/documents.py
  - backend/app/services/documents/facade.py
  - backend/app/services/protected_runtime/engines.py
  - backend/evals/stages.py
  - backend/tests/test_document_workflow.py
  - backend/tests/test_corpus_document_runtime.py
spec: [docs/specs/document-review.md, docs/specs/protected-runtime.md]
adr: [docs/adr/0003-agent-runtime-contract.md, docs/adr/0004-outbound-privacy-boundary.md]
review: pending
acceptance:
  - 조정기를 독립 설치해 고정 대역으로 순서와 실패 경계를 재생하고 조정기와 단계 구현을 한 번에 하나씩 교체한다
  - 제품 HTTP에서 동일 가명 바이트의 단일 발신과 Excel 사본 보존을 확인한다
  - 승인 전과 실패·취소·경합 후 확정본을 조회해 보존을 확인한다
links: [261125_013_agent-pipeline-frontend, 261125_016_document-contracts, 261125_025_agent-stage-apis, 261127_001_stage-ports-and-fixtures, 261127_002_workbook-reader-stage, 261127_003_document-source-stage, 261127_004_document-entity-stage, 261127_005_document-proposal-stage, 261127_006_document-publication-stage, 261127_008_privacy-stage-integration, 261127_009_local-runtime-stage-integration]
---

# 보호 문서 단계 조립과 제품 HTTP 검증

## 목표

승인된 한글 공지와 Excel 범위를 사용해 가명 발신, 응답 복원, 변경 검증, 초안·확정본 전이를 같은 방에서 이어가고, 단계 구현을 교체해도 보호와 승인 조건이 유지되는지 확인한다.

## 현재 근거와 범위

- 기존 문서 API가 추출·미리보기·실행·초안·승인·복원을 연결한다. 합성 HWPX의 사용자 경로와 Excel 쓰기 교체는 확인했다. [제품 사양](../../../docs/specs/document-review.md) · [v1 체크포인트](../v1-checkpoints.md#백엔드)
- [025 통합 순서](261125_025_agent-stage-apis.md#개발과-통합-순서)에 맞춰 앱 없이 실행할 수 있는 `backend/pipeline/workflow`의 조정기와 호출 포트를 만든다. FastAPI·SQLAlchemy는 앱 어댑터에 두고 조정기에는 단계 호출과 저장 포트만 주입한다. `/workflow/replay`와 기존 제품 API에서 결과와 부작용을 관측한다. 제품 설치·배포와 신규 단계 구현 자체는 관련 소유 태스크에서 진행한다.
- 준비·동의·발신·복원·검증·게시를 앞 단계 성공과 유효한 실행 범위에 묶는다. 실패한 외부 발신은 다른 실행기로 자동 재전송하지 않는다.

## 착수와 선행 조건

[001 공용 포트](261127_001_stage-ports-and-fixtures.md) 초안으로 모든 단계 대역의 조립과 실패 재생을 준비한다. 단계별 계약 검사 통과 후 하나씩 실구현으로 바꾼다. 화면에서 사용자가 고른 식별 열의 제품 검증은 [013 화면](261125_013_agent-pipeline-frontend.md)과 [016 문서 계약](261125_016_document-contracts.md)에 연결하고, 초기 HTTP 검증은 합성 승인 입력으로 수행한다. 적격 실행기 실검증에는 지원 기기·바이너리가 필요하다. 실제 구독 CLI 계정 왕복과 변경 경로의 중단은 [021 왕복 작업](261126_021_cli-pii-roundtrip-e2e.md)과 결과를 공유한다.

## 완료 조건

- [ ] 깨끗한 가상 환경에 조정기와 선언한 의존성만 설치하고 앱 초기화 없이 정상·검토 대기·취소·늦은 결과를 재생한다. 같은 계약의 대역으로 조정기 또는 한 단계만 교체해 호출 순서·오류·부작용 횟수를 대조하고, 미지원 버전은 호출 전에 거절한다.
- [ ] HWP 또는 HWPX 합성 공지의 `15000`으로 Excel `B4`의 `12000`만 바꾼다. 유효 미리보기와 실제 가명 발신 바이트가 같고 발신 1회, 보호 원문 노출 0건이다. 동의 만료·범위 변경·발신 전 취소에서는 발신 0회다. 발신 후 취소 또는 늦은 결과에서는 새 게시 0회다.
- [ ] 임시 사본의 `C4` 수식·`A1:C1` 병합·원본 해시를 확인한다. 승인 전 기존 확정본을 유지하며, 유효한 승인에만 포인터를 갱신하고, 경합·중복·실패·복원 때 파일과 이력을 함께 조회한다.
- [x] 가상 전송과 적격 실행에서 관측한 결과를 구분해 기록한다. 지원 환경 부재는 단계별 체크포인트에 기록한다.

## 체크리스트

- [x] `uv run --directory backend pytest tests/test_document_workflow.py tests/test_corpus_document_runtime.py tests/test_eval_stage_app.py`로 합성 재생·제품 경로·발신과 게시 계약을 확인한다.
- [ ] [025 병합과 교체 기준](261125_025_agent-stage-apis.md#병합과-교체-기준)과 [v1 체크포인트](../v1-checkpoints.md)에 설치, 단계별 교체, 발신·사본·확정본 결과를 남긴다.

## 모듈 검증 체크포인트

2026-11-27 02:21 KST

- 확인한 경로. 제품의 보호 문서 HTTP와 실제 Chromium HWPX→XLSX 검토·승인·복원 경로를 확인했다. 02:34 KST에는 고정 Claude Code 2.1.71 macOS 테스트 5개를 추가 실행했다. 합성 HWP에서 가명 발신 1회와 Excel 승인을 확인했다.
- 다음 수용 기준. 실계정 외부 발신과 추가 단계별 교체 대조가 남았다.
- [설치·브라우저·HTTP 검증 보고서](../phase-1-2-e2e-report.md)

### 2026-11-27 02:44 KST 조정기 연결

- [x] 보호 문서 HTTP 실행의 준비·실행권·발신·응답 판정·초안 저장을 독립 `pipeline.workflow`에서 연결했다. 앱에 방·기준 버전·동의·DB 적용을 두고 실제 발신 직전에 현재 실행권과 기준 버전, 방·열 가림 정책, 탐지 프로필과 목적지가 현재 승인 범위와 같은지 확인한다. 발신 직전에 동의 기한을 다시 읽는다.
- [x] 조정기 wheel을 앱 없는 Python에서 실행하고 다섯 단계의 호출 순서를 확인했다. 고정 Claude Code의 보호 문서 회귀 5개를 다시 통과했다.

- [x] 독립 리뷰의 합성 값·동의 만료 재현에서 전송 0회와 초안 0건을 확인했다. `/workflow/replay` 3개는 정상, 검토, 취소 뒤 결과의 판정과 부작용이 기준과 일치했다.
