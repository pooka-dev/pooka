# ADR 0031 · 단일 기준 글자 크기와 단일 앱 글꼴

2026-12-08 · 채택

## 맥락

[ADR 0017](0017-workspace-stacking-and-text-sizes.md) 이후 채팅 본문·작성란과 6개 작업 영역이 각각 독립된 글자 크기 설정(`chatSize`, `composerSize`, `roomListSize`, `fileListSize`, `panelSize`, `widgetSize`, `statusSize`, `codeSize`)과 3개의 글꼴 설정(`uiFont`, `chatFont`, `composerFont`)을 가졌다. 이 구조에 공용 UI 컴포넌트의 고정 크기(`text-sm`, `text-xs`)와 `[data-text-area]`의 `--text-sm` 덮어쓰기가 겹치면서 같은 화면에서 다음과 같은 흔들림이 발생했다.

- 우측 작업 패널 헤더(`13px`)가 내부 섹션 제목(`16px`)보다 작아지는 계층 역전
- Radix Portal(팝오버·드롭다운·대화상자)과 `/settings` 페이지가 `[data-text-area]` 밖에서 `14px`로 커지는 크기 점프
- 작성란(`11px`)이 바로 아래 안내 문구(`12px`)보다 작아지거나 마크다운 표(`14px`)·코드(`12.5px`)·헤더(`10px`)가 본문(`12px`)과 어긋나는 현상

## 선택지

1. 영역별 글자 크기 8개를 유지하면서 개별 컴포넌트 불일치만 수정한다.
2. 전체 앱을 단일 기준 글자 크기(`baseSize`, 기본 `12px`)와 단일 앱 글꼴(`uiFont`)로 통합하고, 4단계 의미 토큰(`text-meta`, `text-body`, `text-heading`, `text-title`)을 기준 크기에서 계산한다.
3. 단일 기준 글자 크기를 쓰되 채팅 본문만 별도 오프셋을 둔다.

## 결정

2번을 채택한다.

- **단일 기준 글자 크기(`baseSize`)**: 새 프로필 기본값은 `12px`(UI 크기 100% 기준), 조절 범위는 `11–20px`로 한다. 프리셋은 **촘촘하게(12px)** · **보통(13px)** · **읽기 편하게(14px)** 세 가지를 제공한다.
- **4단계 의미 토큰**: `[data-text-area]` 영역별 크기 덮어쓰기를 제거하고 전역에서 `--pooka-base-size`를 기준으로 다음 네 단계만 사용한다.
  - `text-meta`: `max(11px, baseSize - 1px)` (보조 정보, 툴바·`compact` 버튼, 표/코드 헤더, 칩)
  - `text-body`: `baseSize` (채팅 본문, 작성란, 버튼·입력·메뉴·팝오버, 패널 본문, 위젯, 코드 블록, A2UI)
  - `text-heading`: `baseSize + 2px` (`600`, 방 제목, 패널 헤더, 섹션·대화상자 제목, 마크다운 `h2`)
  - `text-title`: `baseSize + 4px` (`600`, 전체 화면 `h1`, 마크다운 `h1`)
- **단일 앱 글꼴(`uiFont`)**: `chatFont`와 `composerFont`를 제거하고 앱 전체(UI·채팅·작성란·포털)가 하나의 앱 글꼴을 사용한다.
- **기존 프로필 마이그레이션**: `workspace-view.json`과 브라우저 저장소에 저장된 `baseSize`가 범위 밖이면 `11–20px` 끝값으로 보정한다. `baseSize`가 없고 기존 `chatSize`가 있으면 `11–20px` 범위로 보정해 승계하며, 기존 `chatSize`가 `20px`을 초과했던 저시력·고배율 프로필은 줄어든 비율(`chatSize / 20`)만큼 `uiScale`을 최대 `200%`까지 비례 상향해 실표시 크기를 유지한다. `uiFont`가 기본값이면서 기존 `chatFont` 또는 `composerFont`가 지정돼 있었으면 그 글꼴을 단일 `uiFont`로 승계한다(작성란에만 지정한 고정폭 글꼴도 앱 전체로 승계되며, 화면 표시 설정에서 기본 글꼴로 언제든 복원할 수 있다). `baseSize`와 `chatSize`가 모두 없는 기존 프로필(글자 크기 설정 이전 버전)은 당시 표시하던 `13px`를 유지한다. 빈 문자열인 `chatSize`는 값이 없는 것으로 본다. 인라인 코드는 `max(text-meta, 0.85em)`로 주변 글자 크기를 따르되 메타 크기 아래로 줄지 않는다.

## 영향

- [ADR 0017](0017-workspace-stacking-and-text-sizes.md)의 작업 그리드 쌓기 기준은 유지하고, 영역별 글자 크기와 채팅·작성란 분리 설정 결정만 이 ADR로 대체한다.
- 공용 UI 프리미티브(`frontend/src/components/ui/*`)와 채팅·마크다운·워크벤치·설정 화면은 고정 `text-sm`/`text-xs`나 임의 px 대신 4단계 의미 토큰을 사용한다.
- 마케팅 페이지(`.prose-marketing`, `.text-display-*`)는 기존 스케일을 유지한다.

[디자인 시스템](../specs/design-system.md#색-글자와-ai-결과) · [데스크톱 화면 설정](../specs/desktop-runtime.md#내-작업에-맞게-화면-조절하기)
