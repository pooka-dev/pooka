---
id: 261126_005_windows-desktop-release
date: 2026-11-26
task: windows-desktop-release
epic: 2611-desktop-first
status: pending
related-code:
  - desktop/main.cjs
  - desktop/stage.cjs
  - desktop/sample-memory.cjs
  - desktop/package.json
spec: [docs/specs/desktop-runtime.md]
adr: docs/adr/0001-local-only-runtime.md
review: pending
acceptance:
  - 저사양 Windows에서 같은 Electron 앱의 트레이 운영과 경량 경로를 실측한다
  - 트레이 유휴 300 MB 이하, 문서 처리·개인정보 검사 피크 700 MB 이하를 목표로 측정한다
  - 단일 설치 파일과 THIRD_PARTY_NOTICES.md를 GitHub Releases에 제공하는 절차를 확인한다
links: [261125_004_macos-desktop-release, 261125_005_desktop-browser, 261125_010_chat-room-web-monitoring, 261125_011_agent-pipeline-eval, 261126_004_windows-light-pii-gateway]
---

# Windows 설치본과 트레이 실측

## 목표

첫 배포인 macOS 다음으로, RAM 8 GB·외장 GPU 없는 Windows PC에서 같은 Electron 앱을 설치하고 트레이로 운영한다. 실측 결과로 Windows 설치본 범위를 정한다. [004 macOS 설치본](../progress/261125_004_macos-desktop-release.md)에서 분리했다.

## 범위

- 포함
  - 로그인 시 자동 시작 선택, 창 닫기 후 트레이 실행 중 예약 유지, 창을 다시 열면 같은 작업 조회, 앱 종료 시 루프백 서버와 앱이 시작한 워커 정리. [채팅방별 예약](../progress/261125_010_chat-room-web-monitoring.md)
  - 트레이 유휴의 Electron·로컬 서버·앱이 관리하는 자식 프로세스 같은 시점 메모리 합계. 창을 연 유휴, 문서 처리와 개인정보 검사 피크, 브라우저와 외부 CLI의 추가 사용량. [자원 예산](../agent-pipeline.md#windows-자원-예산)
  - 범용 로컬 LLM 없이 [경량 PII 경로](261126_004_windows-light-pii-gateway.md)와 승인된 외부 실행 연결.
  - 브라우저 상태 확인과 미설치 시 다운로드 링크, 테스트 페이지의 읽기·로그인 인계·재개. OCR을 포함한 빌드의 픽셀 가림·전송 차단과 단계별 메모리. [브라우저 검증](../progress/261125_005_desktop-browser.md)
- 후속
  - Windows 코드 서명.

## 완료 조건

- [ ] 자동 시작 토글, 창 닫기·트레이 복귀·명시적 앱 종료, 합성 자료 검사와 로컬 문서 복원, 유휴·피크 메모리를 확인한다. 절전 중 놓친 예약은 복귀 후 사용자 확인을 거쳐 한 번만 실행된다.
- [ ] 단일 설치 파일과 `THIRD_PARTY_NOTICES.md`를 GitHub Releases에 제공하는 절차를 확인한다.
- [ ] 측정 결과에 CPU 모델·RAM·파일과 시트 규모, 콜드·웜, 동시 실행 수, 앱 전체와 계층별 시간·메모리를 남긴다.

- [ ] [Windows 출고 계획](../../../plans/desktop-delivery/README.md#설치와-성능-기준)에 따라 8 GB 실기기에서 NSIS로 새 설치와 이전 지원 버전의 업데이트를 시도한다. 업데이트 중단·안내된 복구·재실행 뒤 원래 방의 대화·파일·확정본·예약 이력과 같은 방의 사본 복원을 확인한다. 설치 파일 버전·해시와 정상/실패 경로 결과를 남긴다.
- [ ] 같은 Windows 설치본에서 CLI·버전별로 최초 발신 뒤 추가 입력과 질문 응답을 시험한다. 지원 조합은 원래 실행에 한 번만 도착하고, 미지원 조합은 편집 중인 초안이 남고 지원 안내가 보이며 추가 발신은 0건이어야 한다. 실행 ID·CLI 버전·화면을 [로컬 실행기 검증](../progress/261127_009_local-runtime-stage-integration.md)에 연결한다.
- [ ] Windows 제거 시 프로필 보존·삭제 방침을 결정하고 제거 후 재설치해 대화·파일·예약이 그 방침대로 남거나 지워지는지 확인한다.

## 메모

Windows NSIS 빌드 정의는 [004](../progress/261125_004_macos-desktop-release.md)에서 만들었다. 같은 macOS 측정에서 트레이 유휴 중앙값은 933~937 MiB, 화면 메모리 해제 후 561 MiB로 300 MB 목표를 넘었다. [측정 명령](../../../docs/testing.md#desktop-process-tree-memory)
