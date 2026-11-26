# v1 데스크톱·백엔드 진행 체크포인트

기준일 2026-11-26 · 기준 커밋 `8c95c75` · [에픽과 완료 기준](README.md)

세션을 재개할 때 아래 항목의 작업 문서에서 완료 조건과 최신 검증 결과를 읽는다. 검증까지 마친 항목은 체크하고 사용한 명령이나 근거를 연결한다. 실제 계정, 설치본 또는 다른 기기가 필요한 항목에는 확인할 환경과 남은 시나리오를 기록한다. 태스크 출고 상태는 [공용 출고 규칙](../README.md#진행과-출고)을 따른다.

## 데스크톱

- [x] **Electron·루프백 Next.js/FastAPI·SQLite 기반**
  [Electron 실행](done/261125_001_electron-local-runtime.md), [로컬 저장](done/261125_015_local-only-runtime.md).
- [x] **macOS Apple Silicon에서 기존 DMG의 문서 흐름과 재실행**
  [DMG 검증 기록](progress/261125_004_macos-desktop-release.md). HWP 5개 근거 → Excel 승인, 트레이 복귀, 앱 재실행 후 파일 재열기.
- [x] **일반 CLI 채팅의 목적지 보내기·최근 대화·방별 실행기 설정**
  [채팅 기본 경험](progress/261126_022_agent-chat-basics.md). 버튼·Enter 전송과 한 턴 제외, 방별 설정 저장 및 재진입을 검증했다.
- [x] **POOKA 디자인 시스템의 제품 적용과 macOS 앱 확인**
  [디자인 시스템 작업](progress/261125_024_design-system.md). 채팅·방 작업·화면 설정과 최소창, 두 테마, 200% 글자 확대를 검증했다. OS 입력기와 보조기기 등 수동 확인은 작업 문서에 남겼다.
- [ ] **CLI 가명 처리 단계, 지원 기능 보고서, Claude 요청 카드**
  [채팅 기본 경험](progress/261126_022_agent-chat-basics.md), [실제 PII 왕복](progress/261126_021_cli-pii-roundtrip-e2e.md). 합성 transcript부터 연결하고, 실제 계정에서 가명 요청·스트리밍·취소를 검증한다.
- [x] **기본 스킬 목록과 macOS 앱 번들 검증**
  [스킬 패키징](progress/261126_003_bundled-skill-packaging.md). 지시·버전·런타임·고지를 확인했고, 서명하지 않은 arm64 앱의 스모크를 통과했다.
- [ ] **스킬과 실행 권한 연결**
  [스킬 패키징](progress/261126_003_bundled-skill-packaging.md). 작업에 따라 준비 상태를 표시하고 외부 CLI에 허용된 도구만 연결한다.
- [ ] **macOS 출시 검증**
  [macOS 배포](progress/261125_004_macos-desktop-release.md). 서명·공증한 새 설치본의 깨끗한 환경 설치와 버전 업데이트를 확인하고, kordoc 배포물의 누락된 고지를 해결한다.
- [x] **합성 HWPX에서 Excel 확정·복원까지의 방 작업**
  [문서 검토 화면](progress/261125_013_agent-pipeline-frontend.md). 실제 로컬 앱에서 근거 선택, 정정, 초안 승인, 이전 사본 복원과 다운로드를 확인했다.
- [ ] **저장 한도·내보내기·복구 검증**
  [로컬 저장](progress/261125_002_sqlite-desktop-storage.md). SQLite 회귀 기록을 이어받아 실제 공간 부족, 수동·예약 동시 저장과 복구를 확인한다.
- [ ] **실제 포털 로그인 인계·재개와 방의 변경 결과**
  [로컬 브라우저](progress/261125_005_desktop-browser.md)와 [예약 실행](progress/261125_010_chat-room-web-monitoring.md). 실제 ego-lite의 같은 Space에서 포털 로그인 후 변경분부터 `DRAFT_READY`까지 확인한다.

## 백엔드

- [x] **공용 계약, 평가 앱, 합성 v1 코퍼스**
  [단계 평가·계약](done/261126_011_stage-eval-contracts.md)의 106개 사례 및 [재현 회귀 수정](done/261126_001_agent-corpus-green.md).
- [x] **Excel 단계의 독립 설치와 쓰기 교체**
  [단계별 API 평가](progress/261125_025_agent-stage-apis.md). 깨끗한 가상 환경의 wheel과 제품 HTTP 경로의 대체 쓰기 구현을 검증했다.
- [ ] **남은 단계의 독립 설치와 한 단계씩 교체**
  [단계별 API 평가](progress/261125_025_agent-stage-apis.md). 기본 파서 없이 동작하는 Excel 읽기 교체를 포함해 L1~L6, 일반 CLI 신호, 브라우저·비교·예약을 각 계약으로 확인한다.
- [ ] **보호 문서 전체 흐름의 제품 검증**
  [문서 계약](progress/261125_016_document-contracts.md)과 [단계별 API 평가](progress/261125_025_agent-stage-apis.md). 실제 적격 CLI 발신 원문 누출 0건, Excel 수식·병합 보존, 승인·경합·실패 시 확정본을 검사한다.
- [ ] **보호 근거를 연결한 DOCX 생성**
  [보호 DOCX](pending/261126_002_protected-docx-output.md). HWP 근거·가명 응답에서 로컬 Word 사본을 만들고 원문과 결과를 검토한다.
- [ ] **파일 형식을 유지하는 가명 사본과 복원**
  [파일 가명 사본](progress/261126_023_file-pseudonymization.md). 지원 형식별 잔여 검사, 아카이브 내부 검사 불가 부위 처리, 방 작업 폴더 경계와 실제 CLI 왕복을 확인한다.
- [ ] **예약 외부 요약의 하루 단위 동의·방문 화면 보관**
  [예약 동의·증거](pending/261126_020_daily-summary-consent.md). 날짜 경계·당일 재사용·설정 변경, 저장 제외 조건을 검증한다.

## 플랫폼과 계정 검증

- [ ] 로그인한 Claude Code·Codex의 합성 요청 실제 왕복 및 로컬 중단. 기존 채팅의 PII 왕복 12턴은 021에 기록돼 있다. 변경한 채팅과 중단 횟수 검증을 이어간다. [수동 왕복](../manual-task/261126_012_native-cli-round-trip.md) · [PII 왕복](progress/261126_021_cli-pii-roundtrip-e2e.md)
- [ ] Windows 8 GB 설치·트레이·유휴/문서 처리 피크 실측. [Windows 배포](pending/261126_005_windows-desktop-release.md) · [경량 PII](pending/261126_004_windows-light-pii-gateway.md)

## 이번 검증

- 백엔드 `make lint`, `make test` 통과. pytest 1,029개 통과, 9개 건너뜀. 단계 평가 106개는 직접 실행 54개 통과, pytest 담당 46개, 런타임 조건으로 6개 건너뜀.
- 프런트엔드 프로덕션 빌드·타입 검사 통과. Vitest 133개, Chromium 데스크톱 7개·모바일 3개 통과. 일반 CLI 응답은 합성했고 방별 설정과 보호 문서는 실제 로컬 API를 사용했다.
- 데스크톱 단위 테스트 17개 통과, Windows 전용 1개 건너뜀. 서명하지 않은 최신 arm64 앱에서 임시 프로필 두 번 실행을 포함한 스모크 통과.
