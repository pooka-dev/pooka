---
id: 261125_005_desktop-browser
date: 2026-11-25
task: desktop-browser
epic: 2611-desktop-first
status: progress
started-at: 2026-11-25
related-code:
  - backend/app/services/monitoring/browser.py
  - backend/app/services/monitoring/read-page.mjs
  - backend/app/services/monitoring/service.py
spec: [docs/specs/desktop-runtime.md]
adr: docs/adr/0001-local-only-runtime.md
review: 2026-11-25 독립 통합 검토와 회귀 검사, 2026-11-26 감시 프로필 독립 리뷰
acceptance:
  - 로컬 브라우저 설치와 연결 상태를 확인하고 공개 자료를 검색하고 읽는다
  - AXTree부터 시작하는 읽기 경로와 인증 후 같은 브라우저 작업의 재개를 검증한다
  - 외부 페이지 실행 환경과 앱 권한을 분리하고 전송 정책을 확인한다
links: [261125_003_local-pii-and-model-routing, 261125_010_chat-room-web-monitoring, 261126_005_windows-desktop-release]
---

# 로컬 브라우저 읽기와 사용자 로그인 후 재개

## 목표

기기에서 공개 자료를 찾고, 사용자에게 접근 권한이 있는 로그인 사이트 자료를 읽어 문서 작업에 쓴다. 인증이 필요하면 사용자가 브라우저에서 직접 로그인하고 에이전트는 기존 작업을 재개한다. 같은 읽기·인계 경로를 [010 채팅방별 예약](261125_010_chat-room-web-monitoring.md)이 쓴다.

## 범위

- ego-lite를 우선 검증한다. 미설치 상태에서는 공식 다운로드 링크와 연결 확인 동작을 보여주고, 연결 실패는 따로 안내한다. 브라우저 앱의 재배포와 상용 사용 범위는 채택 전에 확인한다. [공식 다운로드](https://lite.ego.app/) · [서비스 약관](https://lite.ego.app/terms#3-access-and-use)
- 공개 검색은 사용자가 허용한 검색 제공자나 기기의 브라우저에서 한다. 결과 제목과 원문 URL을 채팅 출처 표시와 문서에 연결한다.
- 로그인 자료를 읽기 전 대상 계정·조직을 확인한다. 세션 쿠키와 인증정보는 로컬 브라우저에 둔다. 브라우저 작업 권한은 Electron의 파일·IPC 권한과 분리한다.
- 읽기 순서: 접근성 Snapshot → 사용자가 허용한 동일 출처 XHR·Fetch 응답의 지정 필드 → 승인 영역의 기기 내 OCR. 원문 전체 응답, 요청 헤더, 쿠키와 인증 토큰은 결과에서 뺀다. [ego-lite Snapshot](https://lite.ego.app/document/en/docs/snapshot) · [RapidOCR](https://github.com/RapidAI/RapidOCR)
- 자료마다 추출 방식, 인증 매개변수를 뺀 출처 URL, 위치와 성공·불완전 상태를 남긴다. 로그인 화면과 권한 제한은 읽기 실패와 구분한다. [공용 L1 계약](../agent-pipeline.md#수집과-같은-대상의-판별)

## 완료 조건

- [ ] 승인한 검색 연결로 공개 자료를 찾아 원문 URL을 결과물에 남긴다. 검색 실패와 로그인으로 인한 열람 제한을 구분해 표시한다.
- [ ] 사용자가 선택한 공개 URL에서 제목과 원문 링크·본문을 추출해 채팅과 결과물 출처에 연결한다.
- [ ] Snapshot으로 읽는 페이지와 허용한 동일 출처 응답의 지정 필드가 필요한 페이지를 검증한다. 범위 밖 필드와 응답, 인증 화면과 사용자 조작 중인 자료가 수집 결과에 들어가지 않는다.
- [ ] 테스트 사이트에서 로그인과 추가 인증을 직접 완료한 뒤 같은 Space의 읽기를 이어간다. 사용자 조작 중 에이전트 활동이 멈추고, 계속하기 중복 요청으로 읽기가 다시 실행되지 않는다.
- [ ] 브라우저 미설치·연결 끊김·작업 취소·만료·로그인 미완료 상태에서 안내가 표시된다.
- [ ] 테스트 인증정보와 세션 쿠키가 에이전트 대화, 로그와 외부 요청에 들어가지 않는다.
- [ ] 원격 페이지와 결과물 콘텐츠가 Electron 권한을 호출할 수 없다. 브라우저 결과가 전송 정책을 경유한다.
- [ ] 승인한 화면 영역을 기기에서 OCR로 읽고 합성 개인정보의 픽셀 가림·재인코딩을 검증한다. 탐지·좌표·가림 검증 오류에서는 이미지 전송을 차단한다.
- [ ] 브라우저 제공자와 연결·권한 결정의 근거를 기록한다.

## 최종 사양

- ego-browser를 별도 프로세스로 호출한다. URL과 단일 CSS 요소를 검사하고 접근성 트리·표시 본문, 허용한 동일 출처 JSON 필드, 명시한 Canvas의 기기 내 OCR을 지원한다. [사용 사양](../../../docs/specs/desktop-runtime.md#웹-읽기와-로그인)
- 브라우저 자식이 코드 0으로 끝나고 `POOKA_RESULT` 줄 하나에 JSON 객체를 반환해야 결과로 인정한다.
- 로그인이 필요하면 `WAITING_AUTH`로 표시하고 같은 Space에서 사용자 조작 뒤 재개한다. 사용자 조작 중에는 에이전트 입력, 응답 수집과 화면 캡처를 멈춘다. 재개 기록은 작업 ID, Space 참조, 인증 매개변수를 뺀 자료 식별자와 진행 단계로 한정한다. [Space 인계와 재개](https://lite.ego.app/document/en/docs/space#watch-and-take-over)
- 감시 실행은 ego-lite가 반환한 프로필 목록의 첫 항목(`index1`)의 `profileId`로 Space를 만든다. 로그인 후에는 실행에 기록한 Space에서 재개한다. [읽기 스크립트](../../../backend/app/services/monitoring/read-page.mjs)
- 공개 검색 제공자가 브라우저 확인을 요구하면 기기에서 검사하고 허용한 검색어의 공식 검색 주소만 돌려준다.

## 예외 케이스

- 종료 코드 오류, 복수 결과, 배열 결과는 `BROWSER_ERROR`다.
- 프로필 목록이 비거나 지정한 프로필로 Space를 열 수 없으면 `BROWSER_ERROR`로 끝낸다. 프로필 순서가 바뀌면 새 Space의 프로필이 달라질 수 있으며, 예약 범위 비교는 `account` 라벨을 쓴다.
- 만료되거나 Space가 사라진 작업은 새 읽기를 안내한다.
- 늦게 도착한 검색 응답과 검색어 수정은 화면의 이전 링크를 재사용하지 않는다.
- 탐지 누락이 의심되거나 좌표·마스크를 확인할 수 없으면 이미지 전송을 막는다.

## 결정

- 후속 설정에서는 표시명으로 프로필을 고르고 실제 ID를 기억하는 흐름을 검토한다. 선택한 프로필로 대상 포털을 열어 로그인 계정을 확인하게 하고, 프로필 변경을 확정할 때 새 기준 스냅샷을 시작한다.
- HTML 수집 사례의 오프라인 재생은 Playwright Chromium 대체 실행기로 제품 `read-page.mjs`를 그대로 실행한다. "제거 가능 테스트 — 필요 시 분리"로 표시한다. [025 결정 6](261125_025_agent-stage-apis.md)

## 검증

- 실제 ego-lite와 합성 로컬 페이지에서 지정 텍스트·JSON 필드 추출, Canvas 캡처 → 실제 RapidOCR → 가림 텍스트를 확인했다. 로그인 인계·취소·만료는 체크포인트 테스트로 검증했다. [검증 범위](../../../docs/known-limitations.md)
- ego-browser 0.6.3.17과 제품 수집 경로로 로컬 합성 공지를 읽어 `COLLECTED`를 확인했다. Chromium 대역을 필수로 둔 브라우저·감시 회귀 83개와 `make lint`가 통과했다. Node 자식 회귀가 첫 프로필 선택, 프로필 누락·거절, 기존 Space 재개를 확인했다.
- 샌드박스의 `make test`는 932개 통과, 28개 건너뜀, 루프백 바인딩 제한으로 3개 실패했다. 세 사례는 루프백을 허용한 위 회귀 83개에서 통과했다.
- 독립 리뷰(2026-11-26)에서 생성과 재개 분기, 오류 경로, 기준 스냅샷의 프로필 비교 범위를 확인했다.
- 남은 확인: 실제 외부 포털의 사람 로그인, 로그인 대기 넘김 뒤 실제 ego-browser의 종료 코드, 공개 검색·URL 추출, 인증정보 비노출, Electron 권한 경계, OCR 픽셀 가림의 실기기 검증.
