---
id: "261127_028_document-acceptance"
date: "2026-11-27"
task: "document-acceptance"
epic: "2611-release-macos"
status: "pending"
related-code: ["backend/app/services/documents", "frontend/src/components/workbench"]
spec: ["docs/specs/document-review.md", "docs/specs/desktop-runtime.md"]
adr: "none — 기존 출고 조건 검증"
review: "pending"
acceptance: ["CLI·ego-lite가 없는 깨끗한 Mac에서 앱 안내를 따라 로컬 문서 작업을 마치고 지원되는 결과를 다시 연다. 필요한 외부 도구의 설치 상태와 다음 행동이 구분돼 보인다.", "실제 HWP와 HWPX 견본 각각에서 본문·표를 읽고 Word를 생성해 미리보기·원본과 DOCX 다운로드·재기동 후 재열기까지 확인한다. 본문과 표의 기대값·근거를 대조한다.", "보호 문서의 미리보기와 실제 발신을 대조하고 기준 변경·취소 시 이전 허용으로 발신 0건을 검증한다. 문서 확정은 유효한 기준에 대한 별도 승인을 거친다."]
links: ["261127_027_signed-candidate", "261125_004_macos-desktop-release", "261126_002_protected-docx-output", "261127_006_document-publication-stage"]
---

# 처음 설치한 Mac에서 Word와 Excel 문서 업무 마치기

## 목표

사용자가 한글 공지의 본문·표를 보고 Word 결과를 받거나 Excel 변경 전후를 확인해 승인하는 과정을 검증한다. 기존 B4 사례에서는 사용자가 시트·셀과 금액을 직접 지정했다.

## 범위

[027 서명 후보](../../2611-release-macos/pending/261127_027_signed-candidate.md)와 빈 프로필이 필요하다. HWP/HWPX·XLSX 합성 파일과 기대값을 준비한다. 로컬 문서 업무에는 CLI·ego-lite 미설치 환경을, 일반 채팅에는 로그인된 지원 Codex를 사용한다. 보호 문서의 외부 발신은 Doctor가 해당 macOS·arm64에서 허용하는 Claude Code 바이너리와 앱 관리 추론 경로(`claude-managed`)로 따로 검증한다. 후보의 바이너리 버전·해시를 확인하고 추론 서버의 시험 자격과 합성 본문을 대조할 방법을 준비한다. 구독 로그인 정보는 보호 문서 프로세스에 전달하지 않는다. [문서 실행기별 경계](../../../docs/specs/protected-runtime.md)

## 완료 조건

- [ ] CLI·ego-lite가 없는 깨끗한 Mac에서 앱 안내를 따라 로컬 문서 작업을 마치고 지원되는 결과를 다시 연다. 필요한 외부 도구의 설치 상태와 다음 행동이 구분돼 보인다.
- [ ] 실제 HWP와 HWPX 견본 각각에서 본문·표를 읽고 Word를 생성해 미리보기·원본과 DOCX 다운로드·재기동 후 재열기까지 확인한다. 본문과 표의 기대값·근거를 대조한다.
- [ ] 원본 HWPX 근거와 기준 XLSX를 연결해 사용자가 지정한 B4 변경(12,000 → 15,000)을 검토한다. 승인 전 원본 보존, 승인 후 한 셀만 바뀐 확정본, 다운로드·다시 열기·이전 판 복원과 다른 셀·수식 보존을 확인한다.
- [ ] 적격 `claude-managed`에서 미리보기의 `destination`, `body_bytes`, `body_sha256`을 실제 수신 목적지, 전체 UTF-8 JSON 요청의 바이트 수와 SHA-256에 대조한다. 모델·시스템 지시·사용자 메시지를 포함한 요청 전체가 승인한 바이트와 일치해야 한다. 목적지가 다르거나 JSON 값이 같아도 직렬화 바이트가 달라진 경우 이전 동의로 발신한 건수는 0건이다. 발신 동의 전, 취소, 미리보기 후 기준본·범위 변경이나 기한 만료에서 새 동의 전 발신 0건, 동의 후 허용한 본문만 1회 전송, 보호 대상 원값 잔여 0건이다. 발신 동의만 마친 시점에는 기존 확정본의 버전과 해시가 유지된다. 일반 채팅의 로그인 확인과 보호 문서 실행기의 바이너리·추론 목적지·검사 증거를 각각 남긴다. 일반 Codex 또는 일반 Claude 채팅으로 보호 문서를 보내려 하면 외부 발신 0건이어야 한다.
- [ ] Excel 변경 검토에서 승인을 취소하거나 다른 변경이 기준본을 먼저 교체한 뒤 기존 초안을 승인해 본다. 현재 확정본에 덮어쓰기 0건, 파일 손상·확정 실패에서도 직전 확정본을 재열 수 있어야 한다. 유효한 기준본에서 명시적으로 승인한 뒤에만 새 확정본이 되고, 수식·병합·비대상 시트가 보존된다.
- [ ] 지원 Codex를 설치한 조건에서는 앱의 채팅 선택·최초 응답과 중단을 확인한다. 실행 중 지원하지 않는 기능은 사용자 안내를 확인하고 실계정 입출력 품질은 024 결과를 연결한다.

## 근거와 인계

[Mac 요구 사항](../../2611-desktop-first/progress/261125_004_macos-desktop-release.md) · [보호 근거와 Word 생성](../../2611-desktop-first/pending/261126_002_protected-docx-output.md) · [문서 승인·복원](../../2611-desktop-first/progress/261127_006_document-publication-stage.md) · [024 CLI 조합별 결과](../../2611-release-agent-io/pending/261127_024_cli-release-roundtrip.md)

검증 대기. 실행 후 이 문서에 KST 일시, 담당자, macOS 버전과 기기, 후보 커밋·DMG SHA-256, 통과·실패·미실행 사유와 다음 자료를 남긴다. 파일별 원본·결과 해시, Word 본문·표 기대값, Excel 차이·승인/복원 증거, CLI 환경과 첫 사용 화면을 첨부한다. [에픽](../README.md) · [001 출고 계획](../../../plans/001-macos-release/README.md)
