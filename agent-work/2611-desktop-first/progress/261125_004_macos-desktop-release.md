---
id: 261125_004_macos-desktop-release
date: 2026-11-25
task: macos-desktop-release
epic: 2611-desktop-first
status: progress
started-at: 2026-11-25
related-code:
  - Makefile
  - backend/scripts/install-officecli.sh
  - backend/scripts/install-archify.sh
  - backend/kordoc
  - backend/app/services/file_upload.py
  - frontend/src/components/a2ui/office-catalog.tsx
spec: [docs/specs/desktop-runtime.md]
adr: docs/adr/0001-local-only-runtime.md
review: 2026-11-25 독립 통합 검토와 회귀 검사, 외부 환경 검증 범위는 본문 참조
acceptance:
  - macOS Apple Silicon 클린 환경에서 별도 개발 도구 없이 앱을 실행한다
  - HWP/HWPX 첨부와 Word 미리보기·다운로드 및 재시작 후 접근을 검증한다
  - 설치된 Codex의 채팅 실행과 CLI 미설치 상태의 문서 흐름을 검증한다
  - 서명과 공증, 업데이트 후 로컬 데이터 보존을 배포 산출물에서 확인한다
  - 저사양 Windows에서 같은 Electron 앱의 트레이 운영과 경량 경로를 실측한다
links: [261125_001_electron-local-runtime, 261125_002_sqlite-desktop-storage, 261125_003_local-pii-and-model-routing, 261125_007_cli-agent-runtime, 261125_008_bundled-skills-and-office-workflow, 261125_015_local-only-runtime]
---

# macOS 설치본과 첫 사용 검증

## 목표

macOS Apple Silicon용 설치본에서 문서 기능을 실행한다. 앱은 기기의 루프백과 SQLite, 번들된 Python·Node·문서 도구를 사용한다. [015 로컬 실행 기반](../progress/261125_015_local-only-runtime.md) · [문서 도구 연동](../../../docs/integration.md) · [파일 처리](../../../docs/file-processing.md)

## 범위

- Electron 설치본에 Next.js·FastAPI 실행 환경과 OfficeCLI·kordoc, 앱 기본 스킬을 포함한다. Archify 실행 환경은 배포 대상 자산과 라이선스가 확인된 번들을 사용한다. 실행 파일, 서드파티 구성요소와 고지를 실제 산출물에서 확인한다.
- 첫 실행 시 준비 상태, 설치된 CLI·ego-lite 상태, 모델 선택과 연결 실패를 표시한다. 키 없이 확인 가능한 데모, 실제 모델을 쓰는 문서 작업과 설치된 Codex 세션을 각각 검증한다. [007 로컬 CLI 실행](261125_007_cli-agent-runtime.md) · [008 기본 스킬](261125_008_bundled-skills-and-office-workflow.md)
- macOS 코드 서명·공증과 앱 업데이트 과정을 검증한다.

### Windows 경량 실행 검증

- 첫 배포는 macOS Apple Silicon에서 진행한다. Windows에서는 같은 Electron 앱으로 RAM 8 GB·외장 GPU 없는 PC의 로컬 실행과 트레이 동작을 검증한다. 사용자는 로그인할 때 앱을 자동으로 시작할지 정한다. 주 창을 닫아 트레이에서 실행 중일 때 예약 상태를 유지하고, 창을 다시 열면 같은 작업을 조회한다. 앱을 종료하면 루프백 서버와 앱이 시작한 워커가 정리된다. [로컬 실행](261125_001_electron-local-runtime.md) · [채팅방별 예약](261125_010_chat-room-web-monitoring.md)
- 트레이 유휴 상태에서 Electron·로컬 서버·앱이 관리하는 자식 프로세스의 같은 시점 메모리를 합쳐 **300 MB 이하**를 목표로 한다. 창을 연 유휴 상태, 문서 처리와 개인정보 검사 피크 **700 MB 이하**, 브라우저와 외부 CLI의 추가 사용량을 함께 기록한다. 로컬 LLM 없이 경량 게이트웨이와 승인된 외부 실행을 연결해 확인하고, 실측 결과로 Windows 설치본 범위를 결정한다. [자원 예산](../agent-pipeline.md#windows-자원-예산) · [경량 게이트웨이](../lightweight-pii-gateway.md)
- 브라우저 상태를 확인하고 설치되지 않았으면 다운로드 링크를 표시한다. 테스트 페이지에서 읽기와 로그인 인계, 재개를 확인한다. OCR 확장 기능을 포함하는 빌드에서는 픽셀 가림·전송 차단을 검증하고 단계별 메모리를 기록한다. [브라우저 검증](261125_005_desktop-browser.md)

## Acceptance

- [ ] 깨끗한 macOS Apple Silicon 환경에서 설치본을 열고 로컬 서버와 데모 채팅을 실행한다. 앱이 프로젝트 운영 서버 없이 시작하고 SQLite와 출력 파일을 기기에 저장하는 것을 확인한다.
- [ ] 깨끗한 소스 체크아웃에서 버전 관리에 포함된 잠금 파일과 해당 패키지 매니저로 의존성을 고정 설치하고 Next.js `standalone` 빌드를 재현한다. 배포 빌드와 CI가 같은 잠금 파일을 사용한다.
- [ ] CLI·ego-lite가 없는 상태에서 설치 안내와 앱 내 문서 흐름을 확인한다. Codex가 설치된 상태에서는 앱에서 선택해 합성 작업을 스트리밍하고 후속 질문과 중단을 검증한다.
- [ ] 실제 HWP/HWPX의 본문과 표를 읽어 요약하고 Word로 생성한다. 결과물 미리보기와 원본·생성 파일 다운로드를 확인한다.
- [ ] 같은 Excel 문서에서 초안 변경과 출처를 미리 보고 한 파일을 확정한다. 이전 버전을 열고 복원할 수 있다.
- [ ] 로컬 첨부에서 출처가 있는 수정안을 받고, 필요한 별칭 확인과 외부 전송 허용을 초안 확정과 별개로 처리한다. [BE 실행 계약](261125_012_agent-pipeline-backend.md) · [FE 검토 흐름](261125_013_agent-pipeline-frontend.md)
- [ ] 재시작과 업데이트 후 로컬 대화·첨부·결과물이 조회된다. 배포 산출물의 서명·공증과 앱 종료 후 프로세스 정리를 확인한다.

### Windows 설치본 검증

- [ ] Windows 실측에서 자동 시작 토글, 창 닫기·트레이 복귀·명시적 앱 종료, 합성 자료 검사와 로컬 문서 복원, 유휴·피크 메모리를 확인한다. 절전 중 놓친 예약은 복귀 후 사용자 확인을 거쳐 한 번만 실행된다.
- [ ] Windows 배포 시 단일 설치 파일과 `THIRD_PARTY_NOTICES.md`를 GitHub Releases에 제공하는 절차를 확인한다.

## 체크리스트

- [ ] 런타임 버전과 설치본 재현 절차를 기록한다.
- [ ] 클린 설치, 오작동 진단과 업데이트 검증 결과를 기록한다.

## 2026-11-25 구현과 검증

**설치본과 배포 검증.** macOS arm64 DMG와 Windows NSIS 빌드를 정의했다. CPython, Node, Next.js standalone, FastAPI, 문서 도구, 고지와 폰트를 포함한다. 배포 워크플로는 수동으로 실행한다.

현재 기기는 macOS Apple Silicon이다. 공개 서명·공증·업로드, 다른 기기에서 업데이트, Windows 8 GB 메모리와 자동 시작은 확인이 남아 있다. [사용 사양](../../../docs/specs/desktop-runtime.md) · [검증 범위](../../../docs/known-limitations.md)

2026-11-25에 서명 전 arm64 설치 패키지를 임시 프로필로 실행했다. macOS 26.5.2, Apple M2 Pro(10코어)·32 GiB에서 채팅 화면과 계정 응답을 확인한 뒤 창을 트레이로 닫았다. 1초 간격 16회(15.06초) 측정한 앱 트리 RSS 중앙값은 **937.3 MiB**, 관측 피크는 **974.2 MiB**(6개 프로세스)였다. 유휴 300 MB 목표를 초과했다. Windows 8 GB 실측과 문서 처리 중 피크 검증은 남아 있다. [재현 명령과 측정 범위](../../../docs/testing.md#desktop-process-tree-memory)

DMG를 읽기 전용으로 마운트한 뒤 그 안의 실행 파일로 `desktop/smoke.cjs`를 실행했다. 새 프로필의 채팅에서 합성 HWP 5와 XLSX를 선택해 B4를 12,000에서 15,000으로 확정했다. 별도 파일 미리보기 창이 다른 앱 API를 읽을 수 없는지 검사했고, 화면 메모리 해제의 취소·허용과 Next.js 포트 종료, 같은 FastAPI로의 재연결을 검증했다. 앱 종료 후 같은 프로필에서 확정본과 텍스트 첨부를 다시 열었다. 두 차례 기동이 통과했다. `hdiutil verify` 통과. 이 로컬 DMG의 크기는 377,630,944바이트, SHA-256은 `cf7505b5682005fff2c1efd9f5be232b3ced092e1fe5733f2c5a6ff2a857c573`이다.

같은 Mac에서 정상 트레이 유휴 중앙값을 재측정한 결과는 933.0 MiB였다. 새 패키지의 **화면 메모리 해제** 메뉴를 확인하면 Node와 렌더러가 종료되고 Python이 남았다. 별도 임시 프로필 15.05초·16회에서 RSS 중앙값 **561.4 MiB**, 관측 피크 **577.3 MiB**(4개 프로세스), 마지막 값 476.0 MiB를 측정했다. 축소 모드도 300 MB 목표를 초과했다.

## 2026-11-26 야간 진행

작업별 결과와 결정 필요 사항: [야간 진행 결과](../reports/261126-overnight/261125_004_macos-desktop-release.md)
