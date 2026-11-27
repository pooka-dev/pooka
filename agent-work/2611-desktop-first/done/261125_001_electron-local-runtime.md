---
id: 261125_001_electron-local-runtime
date: 2026-11-25
task: electron-local-runtime
epic: 2611-desktop-first
status: done
started-at: 2026-11-25
completed-at: 2026-11-26
related-code:
  - desktop/main.cjs
  - desktop/runtime.cjs
  - desktop/web.cjs
  - desktop/preload.cjs
  - frontend/next.config.ts
  - frontend/src/lib/constants.ts
  - frontend/src/app/api/auth/login/route.ts
  - backend/cli/commands.py
spec: [docs/specs/desktop-runtime.md]
adr: docs/adr/0001-local-only-runtime.md
review: 2026-11-25 독립 통합 검토와 회귀 검사
acceptance:
  - Electron에서 관리하는 Next.js와 FastAPI로 채팅과 파일 미리보기가 동작한다
  - HTTP와 WebSocket은 실행 시 정한 루프백 주소와 앱 세션 인증을 사용한다
  - 시작 실패와 재실행을 처리하고 앱 종료 시 실행한 프로세스를 정리한다
links: [261125_002_sqlite-desktop-storage, 261125_004_macos-desktop-release, 261125_015_local-only-runtime]
---

# Electron 로컬 실행 기반

## 완료 조건

- [x] Electron에서 대화와 Office 파일 미리보기가 동작한다.
- [x] 포트가 바뀌어도 HTTP와 WebSocket이 올바른 로컬 서버에 연결되고, 앱 세션 인증을 거치지 않은 요청은 거절한다.
- [x] 준비되기 전 상태와 시작 실패를 화면에 표시한다. 앱 종료나 재실행 후 관리 대상 서버가 중복 실행되지 않는다.
- [x] 실행 방식과 런타임 주소 전달 결정을 기록한다.
- [x] Electron 실행과 로컬 인증·채팅·미리보기 검증을 기록한다.

## 최종 사양

- Electron 메인이 실행마다 인증값과 OS가 배정한 `127.0.0.1` 포트를 만들고 FastAPI와 Next.js `standalone` 서버를 자식 프로세스로 시작한다. 빈 프로필에서는 로컬 프로필과 SQLite를 준비한다. [사용 사양](../../../docs/specs/desktop-runtime.md#시작과-종료)
- 렌더러는 preload가 내보낸 `agentKitDesktop.apiPort`로 WebSocket 주소를 정한다. 빌드 시점의 `NEXT_PUBLIC_WS_URL`은 데스크톱 밖에서만 쓴다. [WebSocket 주소](../../../frontend/src/lib/constants.ts)
- 창 닫기는 트레이로 보낸다. 앱 종료와 부모 파이프 종료는 앱이 시작한 서비스를 정리한다.
- 별도 파일 창은 선택한 문서 URL 하나만 읽는다. 그 창에서 다른 앱 API를 호출할 수 없다.
- DB·작업 파일은 Electron 앱 데이터 폴더에 둔다. 파일 수명과 용량 한도는 [002](../progress/261125_002_sqlite-desktop-storage.md), 설치본은 [004](../progress/261125_004_macos-desktop-release.md)에서 다룬다.

## 예외 케이스

- 사이드카가 준비 기록 전에 끝나면 시작을 거절하고 `pooka 시작 실패` 대화 상자를 띄운다.
- 자식을 준비하는 중에 종료하면 렌더러를 열거나 다른 자식을 시작하지 않는다.
- 앱 세션 인증이 없는 UI·API 요청은 403이다.
- 로그인 시 자동 시작과 절전 복귀는 실제 OS별 검증 범위다. [검증 범위](../../../docs/known-limitations.md)

## 결정

- 데스크톱 화면은 Next.js `standalone`으로 제공한다. 인증·첨부·파일 프록시와 미리보기 헤더가 요청 시 실행되는 Next.js 경로를 쓰기 때문이다.
- `output: 'export'`(정적 내보내기) 전환 검토는 2026-11-26 사용자 결정으로 폐기했다.
- 런타임 주소는 빌드 값이 아니라 Electron이 실행 시 preload로 전달한다.

## 검증

- 개발 Electron에서 실제 채팅방, 프로필 조회, 권한 없는 UI·API 요청의 403을 확인했다.
- 실제 DMG 검증에서 Next.js `standalone`의 배포 설정을 자식 프로세스에 전달하도록 고쳤다. 설치본이 개발용 webpack 모듈 없이 기동하고 문서 승인과 앱 재시작을 통과했다. 별도 파일 창의 API 차단, Next.js 포트 종료 뒤 같은 FastAPI로의 재연결을 확인했다. [설치본 검증](../progress/261125_004_macos-desktop-release.md)
- `desktop/runtime.test.cjs`가 준비 기록 대기, 사이드카 시작 실패, 준비 중 종료, 미리보기 창의 경로 제한, UI 자식 종료를 고정한다.
