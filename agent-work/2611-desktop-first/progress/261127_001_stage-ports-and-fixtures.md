---
id: "261127_001_stage-ports-and-fixtures"
date: "2026-11-27"
task: "stage-ports-and-fixtures"
epic: "2611-desktop-first"
status: progress
started-at: "2026-11-27"
related-code:
  - backend/pipeline/contracts
  - backend/evals/eval_app.py
  - backend/evals/stages.py
  - backend/tests/test_pipeline_contracts.py
  - backend/tests/test_eval_stage_app.py
spec: [docs/specs/document-review.md, docs/specs/protected-runtime.md, docs/specs/desktop-runtime.md]
adr: [docs/adr/0003-agent-runtime-contract.md, docs/adr/0004-outbound-privacy-boundary.md]
review: pending
acceptance:
  - 공용 계약 v1을 고정한 생산자와 소비자 테스트를 두고 정상·거절·충돌 입력과 허용 효과를 재생한다
  - 잘못된 실행 범위와 미지원 버전은 하위 호출 전에 거절한다
  - 독립 고정 입력과 단계 연결 결과의 HTTP 계약을 비교한다
links: [261126_011_stage-eval-contracts, 261125_025_agent-stage-apis, 261127_007_protected-workflow-integration]
---

# 공용 단계 포트와 합성 픽스처

## 목표

보호 문서와 웹·예약의 각 단계 담당자가 앞뒤 구현을 기다리지 않고 고정된 입출력으로 개발하고, 교체 시 요청·결과·실패 의미가 유지되는지 확인한다.

## 현재 근거와 범위

- 별도 평가 앱, 공용 DTO·스키마, 106개 사례는 [261126_011](../done/261126_011_stage-eval-contracts.md)에 있다. 공용 타입은 재사용하고 포트, 고정 테스트 대역, 아직 연결하지 않은 단계 간 참조 검증을 추가한다.
- [025 병렬 작업표](261125_025_agent-stage-apis.md#병렬-작업표)에 맞춰 입출력, 계약 버전, 오류 코드, 허용하는 부작용을 고정한다. 시간·ID·파일·전송·복원·저장은 필요한 단계 경계에서 주입한다.
- 평가 앱에서 서버가 발급한 참조의 실행·방·시도 범위를 검증한다. 합성 사례 등록과 테스트용 조립을 맡는다. 실제 단계 패키지, 제품 경로 조립, `/dev/eval` UI·중계는 각각의 태스크에서 진행한다.

## 착수와 선행 조건

기존 계약·코퍼스로 바로 시작한다. 단계 담당자는 이 작업에서 합의한 최소 포트와 직전 단계의 고정 출력으로 병행할 수 있다. 공용 계약을 바꿀 때는 제품 DTO 호환과 실제 소비자 검사를 같은 변경에서 확인한다.

## 완료 조건

- [ ] 각 포트에 버전이 있는 정상·거절·충돌 사례와 입출력 타입, 사유, 기대 효과가 있다. 승인된 v1 소비자 검사를 그대로 둔 교체에서 필수 필드가 바뀐 대역을 거절한다.
- [ ] 미지원 버전·잘못된 결과·타 방 또는 타 실행 참조는 하위 조회·복원·전송·저장 호출 0회로 끝난다. 오류 응답에서 자료 값과 참조의 존재 여부를 드러내지 않는다.
- [ ] 같은 사례를 독립 입력과 앞 단계의 결과 참조로 실행했을 때 타입·판정·허용 효과가 일치한다. 평가 모드는 임시 저장소와 기록 재생·가상 전송만 사용한다.
- [ ] 공용 계약의 독립 설치 방법을 정하고 깨끗한 가상 환경에 계약과 선언한 의존성만 설치해 가져오기·직렬화 왕복을 검증한다. 제품 앱과 SQLite는 초기화하지 않는다. 스키마 스냅샷과 기존 제품 DTO 형태를 회귀 검사한다.

## 체크리스트

- [x] [TDD CTR-01·03·04·06~08 및 API-03~05](../agent-pipeline-tdd.md)를 재사용해 `uv run --directory backend pytest tests/test_pipeline_contracts.py tests/test_eval_stage_app.py`를 실행한다.
- [x] `uv run --directory backend python -m evals.report`에서 필수 불일치·건너뜀 이유와 원문·복원 값 비노출을 확인하고 [025](261125_025_agent-stage-apis.md)에 결과를 연결한다.

## 남은 단계 검증

| 검증 단위 | 확보한 근거 | 담당과 다음 판정 |
| --- | --- | --- |
| 독립 설치·호출(CTR-07) | [모듈 E2E](../phase-1-2-e2e-report.md)는 wheel 7개의 별도 import를, [007 조정기](261127_007_protected-workflow-integration.md)는 앱 없는 환경에서 다섯 단계의 호출 순서를 확인했다. | 각 단계 담당이 해당 패키지와 선언한 의존성만 설치한 환경에서 정상·거절·충돌 입력의 결과를 기록한다. [025 교체 기준](261125_025_agent-stage-apis.md#병합과-교체-기준) |
| 한 단계 교체(CTR-06) | [002 Excel 읽기](261127_002_workbook-reader-stage.md#모듈-검증-체크포인트)는 제품 HTTP에서 주입한 세 읽기 포트와 기본 읽기 호출 0회를 확인했다. | 001은 각 단계의 고정 입력·결과 타입·사유·허용 효과를 모은다. [007](261127_007_protected-workflow-integration.md)은 같은 조립에서 한 단계씩 바꾼 제품 결과를 대조한다. |
| 전용 평가 HTTP | [014 평가 콘솔](../done/261127_014_eval-console-backend.md)은 개발 콘솔과 CLI의 사례 집계를 대조했다. | [006 게시](261127_006_document-publication-stage.md)와 [008 가명 처리](261127_008_privacy-stage-integration.md)에서 단계별 요청을 재생하고 제품 승인·미리보기와 판정 및 부작용 횟수를 대조한다. |

## 모듈 검증 체크포인트

2026-11-27 02:21 KST

- 확인한 경로. 계약 v1 호환, 포트 의존성 검사와 6개 wheel의 앱 없는 import를 확인했다.
- 다음 수용 기준. 모든 단계의 독립 최종 교체 조합과 FE 스키마 생성은 진행 중이다.
- [설치·브라우저·HTTP 검증 보고서](../phase-1-2-e2e-report.md)

- [Phase 1·2 독립 목업](../done/261127_020_phase-mocks.md)에서 예약과 이미지 보호를 고정 입력으로 시작하고, 이미지 결과를 문서 단계에 넘기는 계약을 검증한다.
