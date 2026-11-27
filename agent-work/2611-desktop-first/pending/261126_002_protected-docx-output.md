---
id: 261126_002_protected-docx-output
date: 2026-11-26
task: protected-docx-output
epic: 2611-desktop-first
status: pending
related-code:
  - backend/app/services/office
  - backend/app/services/documents
  - backend/app/services/kordoc.py
  - frontend/src/components/a2ui/office-catalog.tsx
spec: [docs/specs/document-review.md]
adr: docs/adr/0004-outbound-privacy-boundary.md
review: pending
acceptance:
  - 가명처리한 HWP 본문·표로 만든 보호 작업 결과를 로컬에서 복원한 DOCX와 근거로 채팅 카드에서 확인한다
  - 근거 패널에서 원문 버전의 실제 표기를 보고 권한 있는 사용자가 입력 원본을 내려받는다
  - 지원 파일 형식별 입력·로컬 생성·미리보기·다운로드를 검증한다
links: [261125_008_bundled-skills-and-office-workflow, 261125_013_agent-pipeline-frontend, 261125_016_document-contracts]
---

# 보호 근거에 결합한 DOCX 결과

## 목표

보호 작업의 결과를 XLSX 셀 변경 밖의 Word 문서로도 받는다. 사용자는 복원된 DOCX와 그 근거를 같은 채팅 카드에서 확인한다. [008](../progress/261125_008_bundled-skills-and-office-workflow.md)은 XLSX 경로만 출고했다.

## 범위

- 포함
  - 에이전트가 구조화해 반환한 결과와 출처를 앱이 검증하고, 토큰을 기기에서 복원한 뒤 작업공간 제약이 적용된 OfficeCLI로 새 DOCX를 만든다.
  - 근거 패널의 원문 표기, 입력 원본 다운로드, 바뀐 파일에 과거 근거를 새 위치로 표시하지 않는 검사.
  - DOCX·XLSX·PPTX의 입력·로컬 생성·미리보기·다운로드 행렬.
- 후속
  - DOCX 자동 승인 흐름의 버전 관리. 첫 범위는 생성과 확인이다.

## 완료 조건

- [ ] 가명처리된 HWP 본문과 표를 사용한 보호 작업이 끝나면 로컬에서 복원된 DOCX와 근거를 채팅 카드에서 확인한다. 변경되거나 유효하지 않은 토큰은 미복원 상태로 표시한다.
- [ ] 근거 패널에서 실제 표기를 확인하고 권한이 있는 사용자가 입력 원본을 내려받는다. 변형된 파일에 과거 근거를 새 버전의 위치로 잘못 표시하지 않는다.
- [ ] 복원된 DOCX 내용이 이후 외부 호출 문맥에 그대로 재전송되지 않는다. [ADR 0004](../../../docs/adr/0004-outbound-privacy-boundary.md)
- [ ] 지원 형식별 입력·생성·미리보기·다운로드 결과를 기록한다.

## 메모

008의 기록: DOCX 생성과 미리보기는 기존 OfficeCLI 기능이다. 보호 근거에 결합된 DOCX 흐름은 검증하지 않았다.
