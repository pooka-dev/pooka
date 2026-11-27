# v1 데스크톱·백엔드 진행 체크포인트

기준일 2026-11-27 · 기준 커밋 `a3dafad` · [에픽과 완료 기준](README.md) · [프로젝트 로드맵](../roadmap.md)

세션을 재개할 때 아래 항목의 작업 문서에서 완료 조건과 최신 검증 결과를 읽는다. 검증까지 마친 항목은 체크하고 사용한 명령이나 근거를 연결한다. 실제 계정, 설치본 또는 다른 기기가 필요한 항목에는 확인할 환경과 남은 시나리오를 기록한다. 태스크 출고 상태는 [공용 출고 규칙](../README.md#진행과-출고)을 따른다.

[2026-11-27 사용자 검증 보고서](../../plans/reports/phase-1-2-user-check-2026-11-27.html)에서 Mac 재실행, 예약 문장 세 가지, 문서 승인과 이미지 가림의 실제 화면 결과를 확인한다.

[11월 27일 전체 변경 리뷰](review-2026-11-27.md)에서 단발 알림의 CLI 분기, 장기 사용한 방의 기록 누락, 출고 근거 재현성에 대한 담당 작업과 재검증 기준을 확인한다. [HTML 보고서](../../plans/reports/review-2026-11-27.html)

## 데스크톱

- [ ] **첫 Mac 후보의 결정 1A·2A·3B.** 여섯 형식의 보호·복원과 실제 HWP/HWPX의 Word 생성, 한 장부의 XLSX 사본 한 번 수락, 예약의 유효 공지 자동 준비와 불명확할 때의 사용자 선택을 같은 서명·공증 후보에서 검증한다. [채택 결정](../roadmap-decisions.md#mac-첫-공개-결정) · [후보 검증 027](../2611-release-macos/pending/261127_027_signed-candidate.md)

2026-11-27 일반 공개 판단은 **보류**다. [PL-001 역산 계획](../../plans/001-macos-release/README.md)의 첫 작업은 [021 빈 프로필의 파일 보호](../2611-release-file-protection/pending/261127_021_first-file-protection.md)다. 후보 해시와 네 에픽의 최종 판정은 [030 공개 판정 기록](../2611-release-macos/pending/261127_030_release-decision.md)에 남긴다. 새 Mac의 파일 보호, 실제 계정의 발신, 놓친 예약·포털 복구, 서명된 설치본 업데이트의 통과 기준을 [출고 계획 HTML](../../plans/reports/release-plan.html)에 기록했다. 각 작업의 설치본 근거가 추가되면 공개 판단도 함께 갱신한다.

[Phase 1·Phase 2와 OS 범위](../roadmap.md#단계별-범위)에 맞춰 아래 완료 조건을 확인한다. 설치본의 실행 순서와 결과 기록 위치는 [데스크톱 계획](../../plans/desktop-delivery/README.md)에 있다.

- [x] **Electron·루프백 Next.js/FastAPI·SQLite 기반**
  [Electron 실행](done/261125_001_electron-local-runtime.md), [로컬 저장](done/261125_015_local-only-runtime.md).
- [x] **macOS Apple Silicon에서 기존 DMG의 문서 흐름과 재실행**
  [DMG 검증 기록](progress/261125_004_macos-desktop-release.md). HWP 5개 근거 → Excel 승인, 트레이 복귀, 앱 재실행 후 파일 재열기.
- [x] **작업자가 채팅방 폭·행 간격·대화 읽기 폭을 기기에 저장하고 복원**
  [설정 사용법](../../docs/specs/desktop-runtime.md#내-작업에-맞게-화면-조절하기) · [작업 024 검증](progress/261125_024_design-system.md#검증).
- [x] **일반 CLI 채팅의 목적지 보내기·최근 대화·방별 실행기 설정**
  [채팅 기본 경험](progress/261126_022_agent-chat-basics.md). 버튼·Enter 전송과 한 턴 제외, 방별 설정 저장 및 재진입을 검증했다.
- [x] **POOKA 디자인 시스템의 제품 적용과 macOS 앱 확인**
  [디자인 시스템 작업](progress/261125_024_design-system.md). 채팅·방 작업·화면 설정과 최소창, 두 테마, 200% 글자 확대를 검증했다. OS 입력기와 보조기기 등 수동 확인은 작업 문서에 남겼다.
- [ ] **CLI 최초·중간 입력 보호, 긴 입력 분할 미리보기, 실행기 지원 기능과 요청 카드**
  [채팅 기본 경험](progress/261126_022_agent-chat-basics.md), [실제 PII 왕복](progress/261126_021_cli-pii-roundtrip-e2e.md). 합성 transcript에서 최초 제출과 실행 중 추가 입력·답변의 가명 처리 및 긴 붙여넣기의 확인 범위를 검증하고 실제 계정에서 재현한다.
- [x] **기본 스킬 목록과 macOS 앱 번들 검증**
  [스킬 패키징](progress/261126_003_bundled-skill-packaging.md). 지시·버전·런타임·고지를 확인했고, 서명하지 않은 arm64 앱의 스모크를 통과했다.
- [ ] **스킬과 실행 권한 연결**
  [스킬 패키징](progress/261126_003_bundled-skill-packaging.md). 작업에 따라 준비 상태를 표시하고 외부 CLI에 허용된 도구만 연결한다.
- [ ] **macOS 출시 검증**
  [macOS 배포](progress/261125_004_macos-desktop-release.md). 서명·공증한 새 설치본의 깨끗한 환경 설치와 버전 업데이트를 확인한다. [OS 지원 순서](../roadmap.md#os-지원-순서)에 맞춰 예약 등록·재시작·중단 지점, 기본 문서 보호, 최초·중간 입력과 긴 붙여넣기를 설치본에서 검증하고 kordoc 고지를 확인한다.
- [x] **합성 HWPX에서 Excel 확정·복원까지의 방 작업**
  [문서 검토 화면](progress/261125_013_agent-pipeline-frontend.md). 실제 로컬 앱에서 근거 선택, 정정, 초안 승인, 이전 사본 복원과 다운로드를 확인했다.
- [ ] **저장 한도·내보내기·복구 검증**
  [로컬 저장](progress/261125_002_sqlite-desktop-storage.md). SQLite 회귀 기록을 이어받아 실제 공간 부족, 수동·예약 동시 저장과 복구를 확인한다.
- [x] **Phase 1 로컬 예약의 제품 등록·재시작 확인·결과 조회**
  [예약 등록](progress/261127_013_schedule-task-registration.md), [회차 워커](progress/261127_012_schedule-worker-assembly.md), [예약 화면](progress/261125_023_zero-ui-workspace.md). 가로챈 요청을 POOKA에 한 번 등록했다. arm64 앱 재시작 시 놓친 회차는 사용자 확인 뒤 한 번 실행했고 API·화면에서 결과와 중단 사유를 검증했다. 실제 절전과 포털 인계는 별도 확인으로 남았다.
- [ ] **실제 포털 로그인 인계·재개와 방의 변경 결과**
  [로컬 브라우저](progress/261125_005_desktop-browser.md)와 [예약 실행](progress/261125_010_chat-room-web-monitoring.md). 실제 ego-lite의 같은 Space에서 포털 로그인 후 변경분부터 `DRAFT_READY`까지 확인한다.

## 백엔드

다음 작업은 [공용 계약 001의 단계별 교체 대조](progress/261127_001_stage-ports-and-fixtures.md#남은-단계-검증)와 [025의 착수 체크포인트](progress/261125_025_agent-stage-apis.md#착수-체크포인트)에서 시작한다. 각 단계의 구현 담당과 제품 연결 범위는 [모듈별 실행 태스크](progress/261125_025_agent-stage-apis.md#백엔드-모듈별-실행-태스크)에 있다.

- [x] **공용 계약, 평가 앱, 합성 v1 코퍼스**
  [단계 평가·계약](done/261126_011_stage-eval-contracts.md)의 106개 사례 및 [재현 회귀 수정](done/261126_001_agent-corpus-green.md).
- [x] **Excel 단계의 독립 설치 및 제품 HTTP의 읽기·쓰기 교체**
  [Excel 읽기](progress/261127_002_workbook-reader-stage.md#모듈-검증-체크포인트)에서 주입한 대상·식별 열·헤더 읽기와 기본 읽기 호출 0회를 확인했다. [025 기록](progress/261125_025_agent-stage-apis.md#2026-11-26-작업-체크포인트)에 독립 wheel 설치와 대체 쓰기의 사본 보존 결과가 있다.
- [x] **마스킹·로컬 CLI·예약의 모듈 분리와 로컬 결과 저장 분리**
  [모듈 상태](progress/261125_025_agent-stage-apis.md#2026-11-27-백엔드-모듈-분리). 네 독립 wheel과 제품 경로를 확인했다. 예약 인식은 미리보기로, 명시적 등록은 기존 API로 처리한다.
- [ ] **남은 단계의 독립 설치와 한 단계씩 교체**
  [모듈 E2E](phase-1-2-e2e-report.md)는 wheel 7개의 별도 import를 확인했다. [001](progress/261127_001_stage-ports-and-fixtures.md#남은-단계-검증)에서 단계별 독립 실행을 추적하고, [006 게시](progress/261127_006_document-publication-stage.md)·[008 가명 처리](progress/261127_008_privacy-stage-integration.md)의 전용 평가 HTTP와 [007 제품 조립](progress/261127_007_protected-workflow-integration.md)의 단일 단계 교체 결과를 연결한다.
- [ ] **보호 문서 전체 흐름의 제품 검증**
  [문서 계약](progress/261125_016_document-contracts.md)과 [단계별 API 평가](progress/261125_025_agent-stage-apis.md). 실제 적격 CLI 발신 원문 누출 0건, Excel 수식·병합 보존, 승인·경합·실패 시 확정본을 검사한다.
- [ ] **보호 근거를 연결한 DOCX 생성**
  [보호 DOCX](pending/261126_002_protected-docx-output.md). HWP 근거·가명 응답에서 로컬 Word 사본을 만들고 원문과 결과를 검토한다.
- [ ] **Phase 1 텍스트·DOCX·XLSX·HWPX 가명 사본과 복원**
  [파일 가명 사본](progress/261126_023_file-pseudonymization.md). 지원 형식별 잔여 검사, 아카이브 내부 검사 불가 부위 처리, 방 작업 폴더 경계와 실제 CLI 왕복을 확인한다.
- [ ] **예약 외부 요약의 하루 단위 동의·방문 화면 보관**
  [예약 동의·증거](progress/261126_020_daily-summary-consent.md). 날짜 경계·당일 재사용·설정 변경, 저장 제외 조건을 검증한다.

## 플랫폼과 계정 검증

- [ ] 로그인한 Claude Code·Codex의 합성 요청 실제 왕복 및 로컬 중단. 기존 채팅의 PII 왕복 12턴은 021에 기록돼 있다. 변경한 채팅과 중단 횟수 검증을 이어간다. [수동 왕복](../manual-task/261126_012_native-cli-round-trip.md) · [PII 왕복](progress/261126_021_cli-pii-roundtrip-e2e.md)
- [ ] Windows 설치본에서 macOS와 같은 [Phase 1 예약·보호·입력 흐름](../roadmap.md#phase-1--로컬-예약과-문서입력-보호)을 확인한다. 8 GB 기기에서 트레이와 유휴·문서 처리 피크를 실측한다. [Windows 배포](pending/261126_005_windows-desktop-release.md) · [경량 PII](pending/261126_004_windows-light-pii-gateway.md)

## 2026-11-26 검증

- 백엔드 `make lint`, `make test` 통과. pytest 1,029개 통과, 9개 건너뜀. 단계 평가 106개는 직접 실행 54개 통과, pytest 담당 46개, 런타임 조건으로 6개 건너뜀.
- 프런트엔드 프로덕션 빌드·타입 검사 통과. Vitest 133개, Chromium 데스크톱 7개·모바일 3개 통과. 일반 CLI 응답은 합성했고 방별 설정과 보호 문서는 실제 로컬 API를 사용했다.
- 데스크톱 단위 테스트 17개 통과, Windows 전용 1개 건너뜀. 서명하지 않은 최신 arm64 앱에서 임시 프로필 두 번 실행을 포함한 스모크 통과.

## 2026-11-27 백엔드 검증

- 백엔드 전체 회귀는 루프백을 허용한 임시 작업 환경에서 1,037개 통과, 48개 건너뜀. 선택형 OfficeCLI·Archify·Playwright·kordoc·OCR·NER와 실제 로컬 실행기 조건은 건너뛴 이유를 확인했다.
- 단계 평가는 106개 중 직접 실행 53개 통과, pytest 담당 46개, 런타임 조건으로 7개 건너뜀.
- Ruff와 ty 검사 통과. 네 독립 wheel을 각각 설치해 최소 호출을 실행하고, 제품 wheel에 모듈과 로컬 저장 코드가 들어가는지 확인했다.

## 2026-11-27 02:53 KST 모듈별 검증 기록

[Phase 1·2 모듈 E2E 보고서](phase-1-2-e2e-report.md)에 백엔드 1,115개, Vitest 144개, 데스크톱 Chromium 14개, Mobile Chrome 대상 2개, 서명 전 macOS 번들 스모크의 최종 결과를 기록했다. 각 태스크의 모듈 검증 체크포인트에서 관찰한 시각과 열린 수용 기준을 확인한다.

## 2026-11-27 · 데스크톱 반복 체크리스트

S18 마감 체크리스트의 항목 입력, 다음 시각 미리보기, 원래 방의 게시와 회차별 선택을 연결했다. [구현 및 검증 기록](desktop-checklist-cycle-2026-11-27.md)

## 2026-11-27 · 페이즈별 목업

[작업 020](done/261127_020_phase-mocks.md)에서 두 페이즈의 독립 시작점과 이미지 → 문서 인계를 추적한다. [테스트 실행 방법](../../docs/testing.md#phase-1phase-2-독립-목업)
