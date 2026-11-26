---
id: 261125_024_design-system
date: 2026-11-25
task: design-system
epic: 2611-desktop-first
status: progress
started-at: 2026-11-25
spec: plans/design-system/README.md
related-code:
  - frontend/src/app/dev/components/page.tsx
  - frontend/src/components/design-gallery/
  - frontend/src/app/globals.css
  - frontend/src/components/ui/
  - frontend/src/components/chat/
  - frontend/src/components/workbench/
  - frontend/src/components/a2ui/
acceptance:
  - 적용한 화면은 사용한 토큰, 공용 부품과 해당 상태를 작업 기록에서 찾을 수 있다.
  - 채팅, 발신 확인, 셀 검토, 예약 재개의 대표 시나리오를 설치 최소창과 두 테마에서 확인한다.
  - 외부 발신·파일 확정·예약 조작은 현재 인증과 승인 계약을 보존한다.
  - 아직 옮기지 않은 표면과 필요한 예외를 화면 단위로 기록한다.
---

# pooka 디자인 시스템 적용

## 목표

같은 방의 대화, 원문, 변경안, 예약에서 사용자에게 일관된 뜻의 조작과 상태를 보여준다. [기준서](../../../plans/design-system/README.md) · [FE·기획·디자인 리뷰](../../../plans/design-system/review.md)

## 적용 순서

1. 공용 테마와 부품을 기존 개발 갤러리에서 대조한다. 대비, 포커스와 경계, 한글 조작과 상태를 먼저 검증한다.
2. 제품 채팅과 방 작업의 발신, 문서 검토, 예약 회차에 같은 기준을 적용한다. [013 파이프라인 프런트엔드](../progress/261125_013_agent-pipeline-frontend.md) · [014 assistant-ui 목업](../progress/261125_014_assistant-ui-prototype.md)
3. 화면 목록의 보조·읽기 전용 경로는 변경 시 같은 적용 기록을 남긴다. 탐색과 예약 흐름은 [023 Zero UI](../pending/261125_023_zero-ui-workspace.md)에서 검토한 범위를 따른다.

## 완료 조건

- [ ] [기준서의 시나리오](../../../plans/design-system/README.md#10-적용-절차와-검증)에서 변경한 표면의 결과와 예외를 기록한다.
- [x] 개발 갤러리에서 재사용 가능한 부품의 기본, 초점, 오류, 처리 중 상태를 확인한다.
- [ ] 설치 앱 최소창과 확대, 두 테마, 한국어 IME·키보드·보조기기에서 적용한 화면을 검증한다.
- [ ] 합성 실행에서 동의 없는 신규 발신, 다른 방에 표시되는 결과, 서버 승인 전 대표 파일 변경, 중복 예약 실행이 없는지 확인한다.
- [ ] 구현 후 독립 리뷰와 현재 사양 대조를 기록한다.

## 설계 검증 · 2026-11-25

assistant-ui 공식 문서, 현행 사양·컴포넌트, 기존 목업을 대조했다. 교차 리뷰의 판정, 변경 내용과 정적 대비 계산은 [개정 기록](../../../plans/design-system/review.md)에 있다. 설치본의 디자인 적용과 사용자 과업 검증은 구현 단계에 수행한다.

## 최종 사양 · 개발 갤러리

`/dev/components`는 제품 로그인 없이 여는 합성 샘플 경로다. 토큰, 버튼과 폼, assistant-ui 입력과 로컬 스트림, 보호 문서 발신, 셀 변경·원문·확정, 예약 회차를 여섯 장면으로 제공한다. 해시는 장면에 바로 들어가며 테마·언어·너비를 바꾸고 현재 장면을 초기화할 수 있다. [사용법과 장면](../../../plans/design-system/README.md#컴포넌트-갤러리)

## 예외 케이스

전송·확정·예약은 브라우저 메모리에서 처리한다. 확인할 경우는 발신 범위 변경과 만료, 승인 충돌 시 직전 확정본 보존, 로그인 뒤 같은 회차 재개다. 모달은 실제 브라우저 뷰포트를 기준으로 열리므로 너비 프리셋과 뷰포트 크기를 각각 검증했다. 배포 빌드는 경로에 404를 반환한다.

## 결정

기존 개발 갤러리 주소와 공용 부품을 재사용했다. 새 토큰은 갤러리의 라이트·다크 범위와 포털 모달에 적용한다. 제품 화면의 공용 토큰 전환과 설치본 검증은 이 태스크의 다음 범위다. [현재 개발 경로](../../../docs/specs/README.md) · [갤러리 소스](../../../frontend/src/components/design-gallery/)

## 검증 · 2026-11-25

- `npm run type-check`, `npm run test:run`을 통과했다. Vitest 16개 파일의 70개 테스트가 통과했다. `npm run lint`는 오류 0개와 기존 경고 26개였다.
- 격리 빌드에서 `npm run build`를 통과했다. 실행한 프로덕션 서버의 `/dev/components`는 HTTP 404를 반환했다.
- 브라우저에서 필수 입력 오류와 포커스, 처리 중·저장, 확인창 Escape, 채팅 중지 뒤 입력 초점, 전송 만료와 재확인 초점, 원문 검토와 새 버전 확정, 승인 충돌 시 v1 유지, 로그인 후 같은 예약 회차 재개를 확인했다. 주요 과업 시나리오에서 `/api/` 요청은 0건이었다.
- 라이트·다크, 720px 프리셋, 320 CSS px 브라우저에서 영문 여섯 장면의 가로 넘침 0건을 확인했다. 320px 다크 모드의 원문 모달은 288px로 표시됐고 Escape 후 원문 버튼으로 돌아갔다.
- 독립 리뷰에서 건너뛰기 링크가 다른 장면을 선택하던 문제, 모달 닫기 버튼에 덮이던 스타일, 처리 중 상태에 적용하던 성공 색을 수정했다. 제품 설치본·OS 입력기·보조기기의 전체 접근성 검증은 제품 적용 단계에 있다.

### 타이포그래피 보강 · 2026-11-25

[글자 크기와 자간](../../../plans/design-system/README.md#글자-크기와-자간)에 여섯 역할의 사용처와 조판값을 명시했다. 갤러리의 토큰 샘플과 각 업무 장면에 같은 역할을 적용했다. 독립 리뷰를 반영해 pooka의 자간 값과 Tailwind 유틸리티의 이름을 구분하고, 폼 오류와 건너뛰기 링크에도 각각의 역할을 적용했다.

브라우저에서 여섯 글자 역할의 크기·행 높이·자간, 320px 다크 화면의 가로 넘침, 모달 제목과 폼 오류, 720px 화면의 200% 루트 글자 확대를 확인했다. 타입 검사와 갤러리 ESLint를 통과했다. 병렬 Vitest에서 A2UI 대기 테스트 한 건이 시간 초과했고 `npm run test:run -- --maxWorkers=1 --minWorkers=1` 재실행에서 70개가 통과했다.

### 컴포넌트 외곽 높이 · 2026-11-25

갤러리의 버튼·아이콘 조작·입력·선택을 36px 일반 역할에, 확인창의 취소·확정을 44px 역할에 연결했다. Chromium에서 일반 조작 아홉 개가 각각 36px, 확인창 버튼 두 개가 각각 44px인 것을 확인했다. 입력·선택의 가운데 축도 일치했다. [높이 기준](../../../plans/design-system/README.md#컴포넌트-외곽-높이)

### v2 업무용 밀도 · 2026-11-26

[기준서 v2](../../../plans/design-system/README.md#업무용-밀도와-짝수-단위)의 짝수 값을 갤러리에 옮겼다. 글자는 18/28·16/24·14/20·12/16px, 일반 조작은 32px, 확인창 취소·확정과 문서 확정·예약 재개 같은 결정 조작은 36px이다. 표면 반경은 8px, 입력창과 사용자 메시지도 8px, 인셋은 12px이다. 토큰 장면의 간격 샘플은 4·8·12·16·24px이다.

Chromium 1320×860에서 여섯 장면을 측정했다. 일반 버튼·입력·선택은 모두 32px, 확인창 쌍과 문서 확정·원문 확인은 36px, 체크박스는 24px이었다. `ds-*` 글자 역할은 모두 위 짝수 크기와 행 높이로 계산됐다. 타입 검사 통과, ESLint 오류 0건(갤러리 경고 0건), `npm run test:run -- src/components/design-gallery src/app/dev` 2건 통과. 독립 리뷰와 설치본 검증은 아직이다.

### 부드러운 처리 · 2026-11-26

[기준서 4절 부드러운 처리](../../../plans/design-system/README.md#부드러운-처리)를 갤러리에 옮겼다. `gallery.css`에 거르기·보기 전환(`ds-segment`, `ds-segment-item`), 상태 칩(`ds-status-chip`), 보조 버튼 경계(`ds-outline-action`), 160ms 전환과 모션 줄이기, 대화상자 그림자와 가림막을 추가했다. 상단 라이트·다크 전환을 세그먼트로, 토큰 장면의 상태 목록을 칩으로 바꿨다. outline 버튼과 확인창 취소는 `ds-control` 대신 `ds-outline-action`을 쓰고, 입력·선택·체크박스·입력창은 `ds-control`을 유지한다.

Chromium에서 트랙 32px·항목 28px과 선택 항목의 흰 면·그림자, 칩 24px과 10% 면, 보조 버튼 경계 `oklch(88% 0.005 90)`과 입력 경계 `#77716C`, 대화상자 그림자와 `rgba(11, 11, 11, 0.24)` 가림막, 모션 줄이기의 전환 시간 0을 측정했다. 타입 검사 통과, ESLint 오류 0건(갤러리 경고 0건), Prettier 통과, 갤러리 테스트 2건 통과.

### 인터페이스 세부 검토 · 2026-11-26

[리뷰 14회](../../../plans/design-system/review.md#14-인터페이스-세부-검토)의 일곱 항목을 갤러리에 반영했다. 갤러리 범위의 body에 `word-break: keep-all`과 `overflow-wrap: break-word`, 제목 `text-wrap: balance`, 본문 `pretty`를 적용했다. 13회의 160ms 전환은 빼고 조작이 즉시 바뀌게 했다. 채팅 입력창은 안쪽 여백 6px·반경 12px, 회색 면 표면은 8px이다. 아이콘이 앞에 있는 버튼 여섯 개는 아이콘 쪽 여백을 2px 줄였다. 템플릿 문자열 클래스 두 곳은 `cn()`으로 바꿨다.

Chromium에서 body `keep-all`·`break-word`, 제목 `balance`·본문 `pretty`, 입력창 12px·여백 6px, 버튼 전환 0s, 아이콘 버튼 왼쪽 14px·오른쪽 16px(작은 버튼 10/12px)을 측정했다. 타입 검사 통과, ESLint 오류 0건(갤러리 경고 0건), Prettier 통과, 프런트엔드 전체 테스트 16파일 72건 통과. body 글꼴 다듬기는 `globals.css`에 이미 있었고, 대화상자의 `animate-*` 클래스는 애니메이션 유틸리티가 없어 동작하지 않으므로 공용 `ui/` 부품과 루트 레이아웃은 바꾸지 않았다.

### 외부 레지스트리 부품과 예약 계약 · 2026-11-26

Kibo UI 7종과 8starlabs UI 5종을 코드로 읽고 pooka 기준으로 고쳐 `frontend/src/components/kibo-ui/`, `frontend/src/components/8starlabs-ui/`에 옮겼다. 두 폴더에 MIT 라이선스를 두었다. 새 의존성은 `react-dropzone` 14.3.8과 `react-medium-image-zoom` 5.2.14로 고정했다. `globals.css`에 상태 글자색 토큰 `--color-status-*`를 라이트·다크에 추가했다. abui Timeline을 참고한 하루 보기 `components/schedule/day-timeline.tsx`를 만들었다. [기준서 4절 외부 레지스트리 부품](../../../plans/design-system/README.md#외부-레지스트리-부품)

BE와 맞출 예약 계약은 [예약 하루 보기와 회차 데이터 계약](../../../plans/schedule-timeline/README.md)에 정리했다. 현재 `MonitorView`·`RunView`와 G1–G8 제안 필드를 `frontend/src/lib/schedule/contract.ts`에 두고, 상태 26종(BE 코드 25종과 `PLANNED`)의 묶음·칩·문구와 하루 보기·이력·과정 변환을 `status.ts`, `adapters.ts`에 두었다. 갤러리에 `#day`, `#parts` 장면을 추가했다.

변환 테스트 9건과 장면 테스트 4건을 포함한 갤러리·계약 테스트 15건이 통과했다. 타입 검사와 대상 폴더 ESLint는 오류 0건이다. Chromium 1320px 라이트·다크에서 두 장면의 가로 넘침 0, 콘솔 오류 0을 확인했다. 장면 문구 중 회차 칸·날짜 이름과 상태 라벨은 영어 갤러리에서도 한국어다. 독립 리뷰는 아직이다.

### 독립 리뷰 반영과 조합 검토 · 2026-11-26

12–14회를 FE·기획·디자인 독립 리뷰어 세 명이 읽기 전용으로 검토했다. 높음 3건(삭제 버튼 색, 결정 조작 높이 충돌, 예약 외부 전송 동의 장면 누락)과 보통 지적 중 넘침·한 줄 말줄임을 이번에 반영했다. [리뷰 15회](../../../plans/design-system/review.md#15-위험-색-결정-조작-높이와-조합-검토)

- `globals.css` 맨 위 `--destructive-red*` 네 변수에 위험 색을 두고 모든 테마와 갤러리의 `--color-destructive*`가 이를 가리킨다. `ui/alert-dialog.tsx`의 `AlertDialogAction`은 `asChild`일 때 기본 색을 넘기지 않고 `variant`를 받는다.
- 갤러리 작업 장면 버튼은 `ds-control-box`(32)·`ds-confirmation-control`(36)·`ds-compact-control`(28, 12/16)로 최소 높이에서 늘어난다. 갤러리 전역 버튼 글자·그림자 규칙은 `:where()`로 특이도를 0으로 낮췄다. 배너·빈 상태 행동, 명령 복사 탭(트랙 32), 날짜 묶음(가로 스크롤)도 줄바꿈과 넘침을 고쳤다.
- 개발 갤러리 `#system`(높이와 조합)을 추가했다. `system-story/audit.ts`가 `data-expect`와 `data-audit-row`로 표시한 조작의 높이·가운데 축·넘침을 페이지에서 측정한다.

Chromium 측정: `#system` 조작 46개가 1320px 라이트·다크와 720px에서 어긋남 0이다. 320px·텍스트 200%에서 `#system`, `#controls`, `#chat`, `#consent`, `#document`, `#schedule`, `#day`, `#parts`의 가로 넘침과 미리보기 밖으로 나간 조작이 0이다. 삭제 확인 버튼은 라이트 `oklch(0.52 0.2 27)`·다크 `oklch(0.7 0.16 25)`, 높이 36px으로 그려졌다. 대화상자 테스트 2건과 측정 함수 테스트 4건을 추가했다.

### 제품 토큰·부품과 데스크톱 적용 · 2026-11-26

v2를 제품 코드로 옮겼다. [리뷰 16회](../../../plans/design-system/review.md#16-제품-토큰부품-적용과-데스크톱-반영) · [제품 토큰과 부품](../../../plans/design-system/README.md#제품-토큰과-부품)

- `frontend/src/app/globals.css`: 조작 높이·반경·글자 역할·그림자·초점/링크·필수 입력 경계·가림막 토큰(라이트·다크), body 어절 줄바꿈.
- `frontend/src/components/ui/`: `button`(compact·default·sm·decision·lg, 최소 높이, 그림자·전환 제거, 필요할 때만 줄바꿈), `input`, `textarea`, `select`, `tabs`, `card`, `badge`, `dialog`(닫기 28px), `alert-dialog`(확인 36px), `confirm-dialog`, `dropdown-menu`, `popover`, `sheet`.
- 데스크톱: `layout/header.tsx`·`layout/sidebar.tsx`(작업줄 40), `chat/conversation-sidebar.tsx`(224px, 32px 방 행, 선택 막대 제거), `chat/chat-controls.tsx`(실행기 선택 32px), `chat/message-item.tsx`·`workbench/cli-thread.tsx`(반경 8·12, 필수 경계, 보내기·중지 36px), `workbench/document-panel.tsx`·`external-preview.tsx`·`monitor-panel.tsx`(결정 36px), `workbench/shared.tsx`(패널 반경 토큰, 선택 칸 32px). 스테이징된 다른 작업은 유지하고 해당 줄만 바꿨다.
- 개발 갤러리: `#tokens`에 현재 적용 값을 읽는 제품 토큰 표, `#system`은 갤러리 전용 클래스 대신 제품 `Button` 크기를 쓴다. 갤러리 전역 버튼 글자·그림자·대화상자 닫기 덮어쓰기를 지웠다.

검증: 타입 검사 통과, ESLint 오류 0건(경고 26건은 기존), 프런트엔드 전체 테스트 21파일 109건 통과. 데모 백엔드(`AI_MODEL=demo`, 임시 `SQLITE_DB_PATH`)와 개발 서버로 `/chat`·방 작업·다크 `/chat`·`/dashboard`·랜딩을 Chromium 1320×860에서 측정했다. 작업줄 40px, 목록 224px, 버튼 28/32/36px, 가로 넘침 0, 페이지 오류 0. 설치본 빌드 확인과 독립 리뷰는 아직이다.

## 2026-11-26 야간 진행

작업별 결과와 결정 필요 사항: [야간 진행 결과](../reports/261126-overnight/261125_024_design-system.md)
