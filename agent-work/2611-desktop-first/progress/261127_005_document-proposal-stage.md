---
id: "261127_005_document-proposal-stage"
date: "2026-11-27"
task: "document-proposal-stage"
epic: "2611-desktop-first"
status: progress
started-at: "2026-11-27"
related-code:
  - backend/app/services/documents/facade.py
  - backend/pipeline/contracts/documents.py
  - backend/pipeline/contracts/workbook.py
  - backend/evals/stages.py
spec: [docs/specs/document-review.md, docs/specs/protected-runtime.md]
adr: docs/adr/0004-outbound-privacy-boundary.md
review: pending
acceptance:
  - 고정 원응답과 같은 실행의 복원 포트로 제안을 검증하고 유효한 묶음만 Excel 초안 계약으로 넘긴다
  - 손상 토큰·선택 밖 참조·타입 또는 버전 충돌을 제품과 같은 판정으로 거절해 사본 생성은 0건이다
  - 직접 근거가 불충분하면 검토 요청, 유효하면 보존 검사를 통과한 초안으로 판정하고 승인 전 확정본은 유지한다
links: [261125_016_document-contracts, 261125_025_agent-stage-apis, 261127_001_stage-ports-and-fixtures, 261127_002_workbook-reader-stage, 261127_006_document-publication-stage, 261127_007_protected-workflow-integration]
---

# L5 응답·제안 검증과 Excel 초안 계약

## 목표

제품 `DocumentService.propose`는 대상·근거·원시 값 타입을 검사하고, 검증된 경우 사본을 만든다. 고정 원응답·기준 스냅샷을 주고 같은 실행의 복원 포트와 Excel 적용 포트를 대역으로 바꿔 이 판단을 독립 실행한다. [현재 문서 서비스](../../../backend/app/services/documents/facade.py)

## 범위

- 포함. `backend/pipeline/proposal/`에 제한된 응답의 스키마·복원 검사와 복원된 값의 제안 검증을 둔다. 모델·수동 제안의 공통 검사는 재사용하면서 발급 주체, 선택 근거와 정정 셀의 `origin`을 구분한다. 검증된 변경만 Excel 적용 포트에 보내 초안 바이트와 해시, 근거 및 기준 참조를 반환한다.
- 001 계약과 고정 응답을 쓰고, 금고와 Excel 적용 결과는 테스트 대역으로 시작한다. 발신 동의·실제 CLI 호출, 파일 등록·상태 전이·사용자 승인은 각 단계가 맡는다. 006이 검증된 초안의 저장과 게시를, 007이 전체 제품 조립을 맡는다. [공용 포트](261127_001_stage-ports-and-fixtures.md) · [게시·승인](261127_006_document-publication-stage.md) · [제품 조립](261127_007_protected-workflow-integration.md)

## 완료 조건

- [ ] `/validate`와 `/draft`에서 `B4`의 `12000`을 정확한 행·열 근거로 `15000`으로 바꾼다. 기준·출처 해시와 기존 타입을 대조하고 사본의 `C4` 수식·병합을 보존한다.
- [ ] 변형·미등록 토큰, 모델이 넣은 서버 관리 필드, 선택 밖·중복 대상, 다른 실행의 근거, 낡은 기준과 타입 충돌에서 쓰기·초안 등록 0건을 확인한다. 파생 값이나 대응 불명확한 직접 근거는 검토 상태로 보낸다. 승인 식별 열이 없는 경우는 기존 `ROW_KEY_UNBOUND` 진단과 제품 처리 규칙을 유지한다.
- [ ] 수동 제안과 일부 정정의 기존 계약을 유지하고, 같은 파이프라인에서 제안 단계만 교체한다. 모델 연결 없이 독립 설치·평가가 가능해야 한다.

- [ ] [Mac 출고 후보 027](../../2611-release-macos/pending/261127_027_signed-candidate.md)은 장부 하나의 검증된 XLSX 사본을 미리 완성한다. [012](261127_012_schedule-worker-assembly.md)가 전달한 회차·허용 자료·거래처·항목·업무 기준일·공지 개정과 직전 확정판의 ID·해시를 확인한다. 해당 판의 셀 타입과 값을 대조해 전부 같으면 신규 사본 0건, 일부만 다르면 달라진 셀만 반영하고 실제 사본을 다시 읽어 차이와 비대상 셀 보존을 검증한다. 유효 공지를 확인할 수 없으면 사용자에게 이번 공지 선택을 요청하고 검증된 사본을 만들지 않는다. [새 공지 자동 선택과 준비](../../../plans/zero-ui/simplification/artifact.md#새-공지-자동-선택과-준비) [028 후보 시험](../../2611-release-macos/pending/261127_028_document-acceptance.md)

## 체크리스트

- [x] `uv run --directory backend pytest tests/test_corpus_document_runtime.py tests/test_document_grounding.py tests/test_eval_stage_app.py`
- [ ] [TDD 사례](../agent-pipeline-tdd.md#l5-응답-검증초안)의 `PRO-01`~`PRO-13`에 검증 결과를 기록한다.

## 모듈 검증 체크포인트

2026-11-27 02:21 KST

- 확인한 경로. 제안의 대상·타입·근거·가명 토큰 확인과 직접 근거 판정을 분리했다. 초안에 수식·병합 보존과 두 번 수정 후 사용자 승인을 확인했다.
- 다음 수용 기준. 독립 초안 합성과 제품 단계 교체 조합을 추가로 평가한다.
- [설치·브라우저·HTTP 검증 보고서](../phase-1-2-e2e-report.md)
