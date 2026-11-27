---
id: "261127_003_document-source-stage"
date: "2026-11-27"
task: "document-source-stage"
epic: "2611-desktop-first"
status: progress
started-at: "2026-11-27"
related-code:
  - backend/app/services/documents/sources.py
  - backend/app/services/kordoc.py
  - backend/pipeline/contracts/documents.py
  - backend/evals/stages.py
spec: [docs/specs/document-review.md]
adr: docs/adr/0003-agent-runtime-contract.md
review: pending
acceptance:
  - 앱 없이 고정 파서와 HWP/HWPX·UTF-8 입력으로 SourceIR을 생성한다
  - 구조 추출과 Markdown 대체를 구분하며 원본 바이트 해시, 자료 버전, 근거 좌표와 부분 진단을 보존한다
  - 기존 제품 업로드와 실행 생성에 한글 읽기 단계만 교체해도 원본 다운로드와 오류 응답이 유지된다
links: [261125_016_document-contracts, 261125_025_agent-stage-apis, 261127_001_stage-ports-and-fixtures, 261127_004_document-entity-stage, 261127_007_protected-workflow-integration]
---

# L1 한글·문서 추출 단계

## 목표

현재 제품은 `source_ir`로 HWP/HWPX·UTF-8 근거를 구성한다. HWP 구조 변환과 Markdown 대체, HWPX 근거 해석을 고정 파서로 재현할 수 있도록 추출 계약과 파서 어댑터를 분리한다. [현재 근거 추출](../../../backend/app/services/documents/sources.py) · [kordoc 연결](../../../backend/app/services/kordoc.py)

## 범위

- 포함. `backend/pipeline/sources/`에 허용된 바이트와 추출 옵션을 받아 `SourceIR`과 진단을 돌려주는 단계 구현을 둔다. 앱은 업로드 권한·원본 읽기·kordoc 자식 프로세스 연결을 소유한다. 001의 계약을 사용하며 평가 `/extract`에서 Excel 결과는 대역으로 고정한다. [공용 포트](261127_001_stage-ports-and-fixtures.md)
- 004는 승인 식별자·별칭으로 엔티티를 연결한다. 003은 좌표·헤더·승인 열 옵션에 따른 원문 행 키 근거를 제공한다. Excel 읽기, OCR 품질과 DOCX 출력은 다른 작업의 범위다. [엔티티](261127_004_document-entity-stage.md) · [DOCX](../pending/261126_002_protected-docx-output.md)
- 고정 파서로 먼저 착수한다. 실제 kordoc 설치와 HWP 구조 결과, 형식별 품질은 별도로 실행해 환경과 건너뛴 이유를 기록한다.

## 완료 조건

- [ ] HWPX 표 `15000`의 행·열·근거 위치와 원본 해시가 일치한다. 병합·중첩표·열 순서 변경과 UTF-8 BOM·CRLF에서 근거 위치, 반복 값 및 불확실한 발췌를 구분한다.
- [ ] 구조화된 HWP 결과와 Markdown만 얻은 결과를 나눈다. Markdown 경로에는 `partial`·`KORDOC_MARKDOWN_ONLY`·`exact=false`가 남는다. 손상 파일이나 상한 초과에서 성공 참조와 저장은 발생하지 않는다.
- [ ] 기존 제품 경로에서 해당 단계만 교체해 실행 생성과 원본 다운로드를 확인한다. 앱 없이 단계를 설치·호출하고 실제 kordoc 설치 검증 결과를 구분해 기록한다.

## 체크리스트

- [x] `uv run --directory backend pytest tests/test_corpus_documents.py tests/test_document_workflow.py tests/test_eval_stage_app.py`
- [ ] [TDD 사례](../agent-pipeline-tdd.md#l1-문서-추출과-출처)의 `SRC-01`~`SRC-08`, `CTR-06`·`CTR-07`에서 검증 범위를 기록한다.

## 모듈 검증 체크포인트

2026-11-27 02:21 KST

- 확인한 경로. HWP/HWPX·UTF-8 근거 추출 포트를 제품에 연결했다. HWPX 실제 파일, 구조 근거·부분 추출·잘못된 입력과 범위 차단을 재생했다.
- 다음 수용 기준. 다양한 실제 HWP 문서의 근거 위치 품질을 별도로 측정한다.
- [설치·브라우저·HTTP 검증 보고서](../phase-1-2-e2e-report.md)
