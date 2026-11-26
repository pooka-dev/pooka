---
id: 261125_008_bundled-skills-and-office-workflow
date: 2026-11-25
task: bundled-skills-and-office-workflow
epic: 2611-desktop-first
status: progress
started-at: 2026-11-25
related-code:
  - backend/kordoc/extract.mjs
  - backend/app/services/kordoc.py
  - backend/app/services/office
  - backend/app/services/documents
  - backend/tests/test_document_workflow.py
  - frontend/public/document-workflow.gif
spec: [docs/specs/document-review.md]
adr: docs/adr/0004-outbound-privacy-boundary.md
review: pending · 작업 단독 독립 리뷰 대기. XLSX 근거·승인 경로는 261126_001 독립 리뷰(2026-11-26)에서 검토
acceptance:
  - 첨부 HWP/HWPX에서 본문과 표를 추출하고 원본을 보존한다
  - 보호 발췌로 만든 Excel 변경안과 출처를 채팅에서 확인한다
  - 초안을 검토하고 승인한 확정본 하나를 표시하며 이전 버전을 복원한다
  - 합성 자료로 원본·수식 전부 보존을 확인하고 15초 공개 시연 GIF를 준비한다
links: [261125_002_sqlite-desktop-storage, 261125_016_document-contracts, 261126_002_protected-docx-output, 261126_003_bundled-skill-packaging]
---

# 기본 스킬과 Office 문서·버전 관리

## 완료 조건

- [x] 실제 HWP/HWPX에서 본문과 표를 읽고 근거를 원문 버전·위치에 연결한다.
- [x] 검증된 표 데이터를 기존 XLSX 양식의 사본에 채운다. 입력 원본의 해시와 각 시트의 모든 기존 수식 위치·내용이 보존되고, 셀 서식과 병합·범위 밖 값이 일치하는지 비교한다. 수식처럼 시작하는 문자열이 문자 값으로 저장되는지, 보존 검사 실패에서 초안이 게시되지 않는지 확인한다. [011 회귀 평가](../progress/261125_011_agent-pipeline-eval.md)
- [x] 같은 문서의 초안 두 개를 만들고 변경된 셀과 원문 근거를 비교한다. 승인 시 대표 파일 카드의 확정본만 갱신하고, 실패·취소 후에도 기존 확정본을 열 수 있는지 확인한다. 이전 판을 다시 확정하고 이력에 남는지 확인한다.
- [x] 합성 첨부와 지원을 확인한 실행 경로만 사용한 15초 공개 GIF를 재생하고, 문서 출처와 Excel 변경 검토·승인 화면이 보이는지 확인한다.

분리한 범위:

- 보호 HWP → 복원 DOCX 결과, 근거 패널의 실제 표기, 형식별 입력·생성·미리보기·다운로드 → [261126_002](../pending/261126_002_protected-docx-output.md)
- 설치본의 기본 스킬 지시 파일·고지, 도구 상태 표시, 외부 CLI에 연결하는 스킬·도구 범위 → [261126_003](../progress/261126_003_bundled-skill-packaging.md)

## 최종 사양

- kordoc이 HWP 5를 오프라인 구조 보존 변환하고 HWPX의 문단·표 좌표를 읽는다. `SourceIR`은 자료 버전과 SHA-256, 문단·표 위치, XLSX 대상의 시트·셀·원시 타입·표시값을 보존한다. [문서 사양](../../../docs/specs/document-review.md#근거와-승인)
- 보호 변경 카드의 산출물은 XLSX다. OOXML 값 적용기가 사본의 지정 셀만 바꾸고, 수정한 시트 전체 XML과 나머지 패키지 항목을 게시 전에 대조한다.
- 실행마다 새 초안을 만든다. 사용자가 변경 차이와 근거를 보고 승인하면 대표 파일이 바뀐다. 이전 판을 다시 확정하면 같은 내용의 새 버전이 생긴다.
- 합성 HWP 5·HWPX·XLSX를 저장소에 둔다. 공개 시연은 [작업대 GIF](../../../frontend/public/document-workflow.gif)다.

## 예외 케이스

- 출처 위치를 입증할 수 없는 발췌는 부분 추출로 표시한다.
- 보존 검사에 실패하거나 타입·변경 경계를 보장할 수 없으면 초안을 게시하지 않는다.
- 실행 실패·취소·저장 공간 부족에서는 직전 확정본을 유지한다.
- 이미지 공지 OCR은 위치를 확인하기 어려운 민감정보가 있으면 결과 게시를 중단한다. [이미지 공지](../../../docs/specs/document-review.md#이미지-공지)

## 결정

- 첫 보호 산출물은 XLSX 값 셀 변경으로 한정한다. DOCX 생성·미리보기는 기존 OfficeCLI 기능이며, 보호 근거에 결합한 DOCX 흐름은 261126_002에서 검증한다.
- 외부 발신은 [ADR 0004](../../../docs/adr/0004-outbound-privacy-boundary.md)의 가명처리·동의 경계를 따른다. 기본 경로는 직접 입력이다. [ADR 0005](../../../docs/adr/0005-model-free-defaults.md)

## 검증

- 네이티브 Claude Code와 루프백 합성 응답 서버로 실제 HWP 공지 → 승인된 XLSX 시험이 통과했다. 모델 요청에서 원본 전화번호·거래처·로컬 파일 참조가 빠졌고, 승인 후 내려받은 `B4` 값은 `15000`이었다. [회귀 시험](../../../backend/tests/test_document_workflow.py)
- 합성 이미지 OCR에서 실제 RapidOCR가 두 줄을 인식했다. 가상 연락처 줄이 새 PNG의 검정 픽셀로 가려졌고 공개 견적값은 텍스트 근거로 쓸 수 있었다.
- `evals.document_matrix`가 한글 10건·Excel 5건에서 불일치 0건이다. [261126_001 검증](../done/261126_001_agent-corpus-green.md)
