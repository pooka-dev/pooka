---
id: 261125_024_design-system
date: 2026-11-25
task: design-system
epic: 2611-desktop-first
status: progress
started-at: 2026-11-25
spec: [plans/design-system/README.md, docs/specs/desktop-runtime.md, docs/specs/protected-runtime.md]
adr: 화면 토큰과 부품의 기준이라 장기 실행 제약을 바꾸지 않음. 기준은 설계안에서 관리
review: 2026-11-27 실제 앱 적용 리뷰 3회. 작업자 배치 추가 검토 2회에서 창 축소 시 초점 복귀, 스크롤 정렬, 웹 탭 간 설정 저장을 확인했다.
related-code:
  - desktop/workspace-view.cjs
  - frontend/src/components/settings/workspace-layout.tsx
  - frontend/src/components/chat/conversation-layout.module.css
  - frontend/src/stores/workspace-view-store.ts
  - frontend/src/app/dev/components/page.tsx
  - frontend/src/components/design-gallery/
  - frontend/src/app/globals.css
  - frontend/src/components/ui/
  - frontend/src/components/chat/
  - frontend/src/components/workbench/
  - frontend/src/components/a2ui/
  - frontend/src/components/kibo-ui/
  - frontend/src/components/8starlabs-ui/
  - frontend/src/components/schedule/
  - frontend/src/lib/schedule/
acceptance:
  - 적용한 화면은 사용한 토큰, 공용 부품과 해당 상태를 작업 기록에서 찾을 수 있다.
  - 채팅, 발신 확인, 셀 검토, 예약 재개의 대표 시나리오를 설치 최소창과 두 테마에서 확인한다.
  - 외부 발신·파일 확정·예약 조작은 현재 인증과 승인 계약을 보존한다.
  - 아직 옮기지 않은 표면과 필요한 예외를 화면 단위로 기록한다.
links: [261125_013_agent-pipeline-frontend, 261125_014_assistant-ui-prototype, 261125_023_zero-ui-workspace]
---

# pooka 디자인 시스템 적용

## 목표

같은 방의 대화, 원문, 변경안, 예약에서 사용자에게 일관된 뜻의 조작과 상태를 보여준다. [기준서](../../../plans/design-system/README.md) · [FE·기획·디자인 리뷰](../../../plans/design-system/review.md)

## 적용 순서

1. 공용 테마와 부품을 기존 개발 갤러리에서 대조한다. 대비, 포커스와 경계, 한글 조작과 상태를 먼저 검증한다.
2. 제품 채팅과 방 작업의 발신, 문서 검토, 예약 회차에 같은 기준을 적용한다. [013 파이프라인 프런트엔드](261125_013_agent-pipeline-frontend.md) · [014 assistant-ui 목업](../done/261125_014_assistant-ui-prototype.md)
3. 화면 목록의 보조·읽기 전용 경로는 변경 시 같은 적용 기록을 남긴다. 탐색과 예약 흐름은 [023 Zero UI](261125_023_zero-ui-workspace.md)에서 검토한 범위를 따른다.

## 완료 조건

- [x] [기준서의 시나리오](../../../plans/design-system/README.md#10-적용-절차와-검증)에서 변경한 표면의 결과와 예외를 기록한다.
- [x] 개발 갤러리에서 재사용 가능한 부품의 기본, 초점, 오류, 처리 중 상태를 확인한다.
- [x] macOS arm64 설치 앱 기본창·최소창, 라이트·다크, 200% 글자 확대와 키보드에서 적용한 화면을 검증한다.
- [ ] 물리 한국어 IME와 VoiceOver·NVDA, 실제 Windows 강제 색상에서 검증한다.
- [ ] 합성 실행에서 동의 없는 신규 발신, 다른 방에 표시되는 결과, 서버 승인 전 대표 파일 변경, 중복 예약 실행이 없는지 확인한다. 백엔드 쪽 발신·게시 불변조건은 [261126_001](../done/261126_001_agent-corpus-green.md)에서 검사한다. 화면 쪽 확인이 남았다.
- [x] 구현 후 독립 리뷰와 현재 사양 대조를 기록한다.

## 최종 사양

### 개발 갤러리

`/dev/components`는 제품 로그인 없이 여는 합성 샘플 경로다. 토큰, 버튼과 폼, assistant-ui 입력과 로컬 스트림, 보호 문서 발신, 셀 변경·원문·확정, 예약 회차 장면을 제공한다. 해시는 장면에 바로 들어가며 테마·언어·너비를 바꾸고 현재 장면을 초기화할 수 있다. 이후 `#day`(예약 하루 보기), `#parts`(외부 레지스트리 부품), `#system`(높이와 조합)을 더했다. `#tokens`는 현재 적용된 제품 토큰 값을 읽어 표로 보여준다. `#system`은 제품 `Button` 크기를 쓰고, `system-story/audit.ts`가 `data-expect`와 `data-audit-row`로 표시한 조작의 높이·가운데 축·넘침을 페이지에서 측정한다. [사용법과 장면](../../../plans/design-system/README.md#컴포넌트-갤러리)

### 글자·높이·반경

[기준서 v2](../../../plans/design-system/README.md#업무용-밀도와-짝수-단위)의 짝수 값을 쓴다. [글자 크기와 자간](../../../plans/design-system/README.md#글자-크기와-자간)의 여섯 역할은 18/28·16/24·14/20·12/16px이다. 일반 조작은 32px, 확인창 취소·확정과 문서 확정·예약 재개 같은 결정 조작은 36px, 작은 조작은 28px(12/16)이다. 체크박스는 24px이다. 표면 반경과 입력창·사용자 메시지는 8px, 인셋은 12px, 간격은 4·8·12·16·24px이다. 채팅 입력창은 안쪽 여백 6px·반경 12px이다. [높이 기준](../../../plans/design-system/README.md#컴포넌트-외곽-높이)

### 부드러운 처리와 세부

[기준서 4절 부드러운 처리](../../../plans/design-system/README.md#부드러운-처리)에 따라 거르기·보기 전환(`ds-segment`, `ds-segment-item`), 상태 칩(`ds-status-chip`), 보조 버튼 경계(`ds-outline-action`), 대화상자 그림자와 가림막을 둔다. outline 버튼과 확인창 취소는 `ds-outline-action`, 입력·선택·체크박스·입력창은 `ds-control`을 쓴다. 조작은 전환 없이 즉시 바뀐다. 본문은 `word-break: keep-all`과 `overflow-wrap: break-word`, 제목은 `text-wrap: balance`, 본문 단락은 `pretty`다. 아이콘이 앞에 있는 버튼은 아이콘 쪽 여백을 2px 줄인다. [리뷰 14회](../../../plans/design-system/review.md#14-인터페이스-세부-검토)

### 외부 레지스트리 부품과 예약 계약

Kibo UI 7종과 8starlabs UI 5종을 pooka 기준으로 고쳐 `frontend/src/components/kibo-ui/`, `frontend/src/components/8starlabs-ui/`에 두었다. 두 폴더에 MIT 라이선스가 있다. `globals.css`에는 상태 글자색 토큰 `--color-status-*`를 라이트·다크로 둔다. abui Timeline을 참고한 하루 보기는 `components/schedule/day-timeline.tsx`다. [기준서 4절 외부 레지스트리 부품](../../../plans/design-system/README.md#외부-레지스트리-부품)

BE와 맞출 예약 계약은 [예약 하루 보기와 회차 데이터 계약](../../../plans/schedule/contract.md)에 있다. 현재 `MonitorView`·`RunView`와 G1–G8 제안 필드는 `frontend/src/lib/schedule/contract.ts`, 상태 26종(BE 코드 25종과 `PLANNED`)의 묶음·칩·문구와 하루 보기·이력·과정 변환은 `status.ts`, `adapters.ts`에 있다.

### 제품 토큰과 부품

v2를 제품 코드로 옮겼다. 공용 클래스 병합에서는 `text-title`·`text-heading`·`text-body`·`text-meta`를 글자 크기로 인식해 전경색과 동시에 적용한다. [리뷰 16회](../../../plans/design-system/review.md#16-제품-토큰부품-적용과-데스크톱-반영) · [제품 토큰과 부품](../../../plans/design-system/README.md#제품-토큰과-부품)

- `frontend/src/app/globals.css`: 조작 높이·반경·글자 역할·그림자·초점/링크·필수 입력 경계·가림막 토큰(라이트·다크), body 어절 줄바꿈. 맨 위 `--destructive-red*` 네 변수에 위험 색을 두고 모든 테마와 갤러리의 `--color-destructive*`가 이를 가리킨다.
- `frontend/src/components/ui/`: `button`(compact·default·sm·decision·lg, 최소 높이, 그림자·전환 제거, 필요할 때만 줄바꿈), `input`, `textarea`, `select`, `tabs`, `card`, `badge`, `dialog`(닫기 28px), `alert-dialog`(확인 36px), `confirm-dialog`, `dropdown-menu`, `popover`, `sheet`. `AlertDialogAction`은 `asChild`일 때 기본 색을 넘기지 않고 `variant`를 받는다.
- 데스크톱: `layout/header.tsx`·`layout/sidebar.tsx`(작업줄 40), `chat/conversation-sidebar.tsx`(224px, 32px 방 행, 선택 막대 제거), `chat/chat-controls.tsx`(실행기 선택 32px), `chat/message-item.tsx`·`workbench/cli-thread.tsx`(반경 8·12, 필수 경계, 보내기·중지 36px), `workbench/document-panel.tsx`·`external-preview.tsx`·`monitor-panel.tsx`(결정 36px), `workbench/shared.tsx`(패널 반경 토큰, 선택 칸 32px).

### 실제 앱 화면 보강

| 사용자 과업 | 공용 부품과 표시 |
| --- | --- |
| 방 탐색과 CLI 채팅 | 상단 작업줄 40px, 방 목록 224px, 방 행 32px, 두 줄 작성란 반경 12px와 여백 6px, 발신·중지 36px을 쓴다. 현재 방을 이름과 선택 상태로 식별한다. 입력에 연결된 안내에서 가명 처리와 전송 목적지를 읽는다. 스트림은 상태 변화만 낭독하고 최신 메시지로 이동하는 조작을 둔다. |
| 출처와 파일 읽기 | 읽기 패널 뒤에 채팅 열 30rem을 남길 수 있을 때 옆에 연다. 좁은 창은 이름 있는 시트를 쓰고, 원문을 닫으면 열린 조작이나 채팅 제목으로 돌아간다. 파일 미리보기 너비는 키보드로도 조절할 수 있다. |
| 문서 검토와 외부 전송 | 방 작업의 세 탭과 스크롤 영역, 목적지와 동의, 변경 전후값·실제 데이터 타입·근거를 같은 표면 기준으로 정리한다. 미리보기 만료 뒤에는 읽던 가명 본문을 보여 주고 새 미리보기에서 다시 승인한다. |
| 예약 및 실행 환경 | 예약 상태는 의미 토큰과 문구로 표시한다. 예약과 결과 시각은 규칙 시간대에 맞추고, 브라우저가 시간대 별칭을 해석하지 못하면 UTC를 표시한다. 긴 항목은 줄을 바꾼다. 예약 등록·재개·삭제는 결정 버튼을 쓴다. |
| 앱 탐색과 화면 설정 | 작은 창의 빠른 탐색은 본문 아래에 배치한다. 메뉴와 명령 검색에서 Escape로 닫고 처음 조작으로 돌아갈 수 있다. 화면 설정의 라디오 그룹에서 라이트·다크·시스템을 키보드로 바꿀 수 있다. |

[제품 화면 검증과 개정](../../../plans/design-system/review.md#17-실제-앱-화면-보강) · [현행 데스크톱 사양](../../../docs/specs/desktop-runtime.md#화면-구성과-키보드)

## 예외 케이스

- 갤러리의 전송·확정·예약은 브라우저 메모리에서 처리한다. 발신 범위 변경과 만료, 승인 충돌 시 직전 확정본 보존, 로그인 뒤 같은 회차 재개를 장면으로 확인한다.
- 모달은 실제 브라우저 뷰포트를 기준으로 열린다. 너비 프리셋과 뷰포트 크기를 각각 검증한다.
- 배포 빌드는 `/dev/components`에 404를 반환한다.
- 영어 갤러리에서도 `#day`·`#parts`의 회차 칸·날짜 이름과 상태 라벨은 한국어다.
- 대화상자의 `animate-*` 클래스는 애니메이션 유틸리티가 없어 동작하지 않는다.
- macOS arm64 설치본을 실측했다. 물리 한국어 입력기, 보조기기와 실제 Windows 강제 색상은 남았다.
- 오래된 브라우저에서 읽기 패널을 이동하면 스크롤·초점은 복구하지만 프레임이나 미디어가 다시 열릴 수 있다. 실제 미디어 재생 중 너비 전환은 남았다.

## 결정

- 기존 개발 갤러리 주소와 공용 부품을 재사용한다. [현재 개발 경로](../../../docs/specs/README.md) · [갤러리 소스](../../../frontend/src/components/design-gallery/)
- 2026-11-25의 첫 외곽 높이(일반 36px, 확인창 44px)는 v2에서 32/36px로 바꿨다. 결정 조작 높이의 충돌은 리뷰 15회에서 `ds-control-box`(32)·`ds-confirmation-control`(36)·`ds-compact-control`(28)로 나눠 해소했다. 버튼은 최소 높이에서 늘어난다.
- 리뷰 13회의 160ms 전환은 14회에서 뺐다. 모션 줄이기에서도 전환 시간은 0이다.
- 갤러리 전역 버튼 글자·그림자 규칙은 `:where()`로 특이도를 0으로 낮췄다가, 제품 부품 적용 때 갤러리 전역 덮어쓰기를 지웠다.
- 리뷰 14회 시점에는 body 글꼴 다듬기가 `globals.css`에 이미 있어 공용 `ui/`와 루트 레이아웃을 바꾸지 않았다. 제품 적용(리뷰 16회)에서 `ui/`를 v2로 옮겼다.
- 새 의존성은 `react-dropzone` 14.3.8과 `react-medium-image-zoom` 5.2.14로 고정했다.
- 제품 화면에 적용할 때 스테이징된 다른 작업은 유지하고 해당 줄만 바꿨다.

## 검증

### 2026-11-27 작업자용 화면 배치

채팅방 목록과 **Settings → Appearance**에서 목록 폭, 행 간격, 대화 읽기 폭을 각각 바꾸고 기본값으로 돌아갈 수 있다. 목록 폭과 대화 폭은 자료의 길이로, 행 간격은 동시에 훑을 방 개수로 결정한다. 선택한 값은 Electron 앱 프로필에 저장한다. [현행 사용법](../../../docs/specs/desktop-runtime.md#내-작업에-맞게-화면-조절하기) · [Orca 근거와 채택 이유](../../../plans/design-system/README.md#작업자용-채팅-화면) · [합성 방 5개로 확인한 Mac 화면](../../../plans/current-screens/screenshots/desktop-workspace-layout.png)

- Chromium 제품 화면 회귀 6건 통과. 1320×860에서 방 폭 200·240·288px와 행 28·32·40px, 대화 열 736·960px와 전체 폭을 측정했다. 좁은 창과 두 테마, 키보드 조작, 720×520에서 목록 복귀, 세로 스크롤이 있는 메시지·입력창의 가로 정렬을 확인했다. 설정을 바꿔도 작성 중인 문장을 유지하고, 초기화 후 기본값을 다시 읽었다. [브라우저 검사](../../../frontend/e2e/design-system.spec.ts)
- macOS Electron과 프로덕션 프런트엔드를 조합한 제품 스모크에서 키보드로 세 값을 선택하고, 트레이의 화면 메모리 해제 후 새 포트에서 복귀한 뒤 앱을 완전히 종료·재기동해 같은 값을 확인했다. 같은 프런트엔드로 빌드한 macOS arm64 DMG를 읽기 전용으로 마운트하고 새 임시 프로필로 두 번 기동한 검사도 통과했다. 이때 화면 설정, 트레이 복귀, 문서 승인·재열기, 놓친 예약과 미리보기 창 분리를 함께 확인했다. Developer ID 서명·공증과 Windows 실기기, VoiceOver·NVDA 검증은 각 플랫폼 출고 작업에 남아 있다. [재기동 검사](../../../desktop/smoke.cjs)
- 로컬 설치 파일은 [POOKA 작업 화면 미리보기](../../../desktop/dist/pooka-0.1.0-workspace-layout-3bcbe781-arm64.dmg)다. 367,606,631바이트, SHA-256 `3bcbe781c58bbf219be39a1a0ec316dc77b93c7fc098f2e082cf04a250d1fa8e`, 웹 빌드 `pi0MEr4nTVViAGgE2v0A6`를 확인했다.
- 프런트엔드 단위 검사 258개와 프로덕션 빌드 통과. 데스크톱 단위 검사 22개 통과, Windows 전용 CIM 프로세스 검사 1개는 macOS에서 생략했다. 키보드 설정 중 창이 좁아지는 경우, 세로 스크롤바가 본문 폭에 미치는 영향, 두 웹 탭에서 서로 다른 설정을 동시에 바꾸는 경우를 회귀 검사에 포함했다. [저장소 회귀](../../../frontend/src/stores/workspace-view-store.test.ts) · [네이티브 프로필 검사](../../../desktop/workspace-view.test.cjs)

### 이전 검증

- **설계 대조(2026-11-25).** assistant-ui 공식 문서, 현행 사양·컴포넌트, 기존 목업을 대조했다. 교차 리뷰의 판정, 변경 내용과 정적 대비 계산은 [개정 기록](../../../plans/design-system/review.md)에 있다.
- **갤러리 첫 적용(2026-11-25).** `npm run type-check`, `npm run test:run`(16개 파일 70개) 통과, `npm run lint` 오류 0개·기존 경고 26개. 격리 빌드의 `npm run build` 통과, 프로덕션 서버의 `/dev/components`는 404. 브라우저에서 필수 입력 오류와 포커스, 처리 중·저장, 확인창 Escape, 채팅 중지 뒤 입력 초점, 전송 만료와 재확인 초점, 원문 검토와 새 버전 확정, 승인 충돌 시 v1 유지, 로그인 후 같은 예약 회차 재개를 확인했다. 주요 과업 시나리오에서 `/api/` 요청은 0건이었다. 라이트·다크, 720px 프리셋, 320 CSS px에서 영문 여섯 장면의 가로 넘침 0건, 320px 다크의 원문 모달 288px과 Escape 후 원문 버튼 복귀를 확인했다. 독립 리뷰에서 건너뛰기 링크가 다른 장면을 선택하던 문제, 모달 닫기 버튼에 덮이던 스타일, 처리 중 상태에 적용하던 성공 색을 고쳤다.
- **타이포그래피(2026-11-25).** 브라우저에서 여섯 글자 역할의 크기·행 높이·자간, 320px 다크의 가로 넘침, 모달 제목과 폼 오류, 720px 화면의 200% 루트 글자 확대를 확인했다. 독립 리뷰에 따라 pooka 자간 값과 Tailwind 유틸리티 이름을 구분하고 폼 오류·건너뛰기 링크에도 역할을 적용했다. 병렬 Vitest에서 A2UI 대기 테스트 한 건이 시간 초과했고 `npm run test:run -- --maxWorkers=1 --minWorkers=1` 재실행에서 70개가 통과했다.
- **v2 밀도(2026-11-26).** Chromium 1320×860에서 여섯 장면의 일반 버튼·입력·선택 32px, 확인창 쌍과 문서 확정·원문 확인 36px, 체크박스 24px, `ds-*` 글자 역할의 크기와 행 높이를 측정했다. 타입 검사 통과, ESLint 오류 0건, `npm run test:run -- src/components/design-gallery src/app/dev` 2건 통과.
- **부드러운 처리(2026-11-26).** 트랙 32px·항목 28px과 선택 항목의 흰 면·그림자, 칩 24px과 10% 면, 보조 버튼 경계 `oklch(88% 0.005 90)`과 입력 경계 `#77716C`, 대화상자 그림자와 `rgba(11, 11, 11, 0.24)` 가림막, 모션 줄이기의 전환 시간 0을 측정했다. 타입 검사, ESLint, Prettier, 갤러리 테스트 2건 통과.
- **세부 검토(2026-11-26).** body `keep-all`·`break-word`, 제목 `balance`·본문 `pretty`, 입력창 12px·여백 6px, 버튼 전환 0s, 아이콘 버튼 왼쪽 14px·오른쪽 16px(작은 버튼 10/12px)을 측정했다. 프런트엔드 전체 테스트 16파일 72건 통과.
- **외부 부품과 예약 계약(2026-11-26).** 변환 테스트 9건과 장면 테스트 4건을 포함한 갤러리·계약 테스트 15건 통과. 타입 검사와 대상 폴더 ESLint 오류 0건. Chromium 1320px 라이트·다크에서 두 장면의 가로 넘침 0, 콘솔 오류 0.
- **독립 리뷰 반영(2026-11-26, 리뷰 15회).** 12–14회를 FE·기획·디자인 리뷰어 세 명이 읽기 전용으로 검토했다. 높음 3건(삭제 버튼 색, 결정 조작 높이 충돌, 예약 외부 전송 동의 장면 누락)과 보통 지적 중 넘침·한 줄 말줄임을 반영했다. [리뷰 15회](../../../plans/design-system/review.md#15-위험-색-결정-조작-높이와-조합-검토) `#system` 조작 46개가 1320px 라이트·다크와 720px에서 어긋남 0이다. 320px·텍스트 200%에서 `#system`, `#controls`, `#chat`, `#consent`, `#document`, `#schedule`, `#day`, `#parts`의 가로 넘침과 미리보기 밖 조작이 0이다. 삭제 확인 버튼은 라이트 `oklch(0.52 0.2 27)`·다크 `oklch(0.7 0.16 25)`, 높이 36px이다. 대화상자 테스트 2건과 측정 함수 테스트 4건을 추가했다.
- **제품 적용(2026-11-26).** 타입 검사 통과, ESLint 오류 0건(기존 경고 26건), 프런트엔드 전체 테스트 21파일 109건 통과. 데모 백엔드(`AI_MODEL=demo`, 임시 `SQLITE_DB_PATH`)와 개발 서버로 `/chat`·방 작업·다크 `/chat`·`/dashboard`·랜딩을 Chromium 1320×860에서 측정했다. 작업줄 40px, 목록 224px, 버튼 28/32/36px, 가로 넘침 0, 페이지 오류 0.
- **실제 앱 화면 보강(2026-11-27).** Next.js 프로덕션 빌드와 타입 검사 통과. ESLint 오류 0건·경고 15건, Vitest 144건 통과. Chromium 12개에서 채팅 발신, 문서 승인·복원, 같은 예약 재개, 320 CSS px 리플로, 200% 글자 확대, 두 테마, 메뉴·테마 키보드와 창 크기 변경을 확인했다. CLI 발신과 포털 로그인 상태는 합성 응답으로 검증했다.
- **macOS arm64 앱.** 서명 전 앱의 스모크에서 임시 프로필 두 번 실행·파일 재열기를 확인했다. 시작 창의 콘텐츠 1320×828, 최소창의 콘텐츠 720×488에서 라이트와 다크를 검사했다. 720×488에 32px 루트 글자를 적용한 장면을 별도로 확인했다. 문서와 방 작업의 가로 넘침은 모두 0px이었다. 보통 배율의 전송 버튼은 36px이며, Escape 복귀와 좁은 창의 이름 편집 취소가 통과했다.
- **독립 리뷰.** 이름 취소와 저장 중복, 모바일 목록 진입·Escape, 공유 복귀, 읽기 패널의 최근 조작·스크롤·초점, 예약 시간대와 공용 글자 토큰, 긴 제목과 강제 색상 선택 표시를 보강했다. 자세한 화면 범위와 예외는 [리뷰 17회](../../../plans/design-system/review.md#17-실제-앱-화면-보강)에 남겼다.
