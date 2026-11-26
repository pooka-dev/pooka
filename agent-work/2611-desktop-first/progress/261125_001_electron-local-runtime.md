---
id: 261125_001_electron-local-runtime
date: 2026-11-25
task: electron-local-runtime
epic: 2611-desktop-first
status: progress
started-at: 2026-11-25
related-code:
  - frontend/next.config.ts
  - frontend/src/lib/constants.ts
  - frontend/src/hooks/use-chat.ts
  - frontend/src/app/api/auth/login/route.ts
  - backend/cli/commands.py
  - backend/app/api/routes/v1/agent.py
spec: [docs/specs/desktop-runtime.md]
adr: docs/adr/0001-local-only-runtime.md
review: 2026-11-25 독립 통합 검토와 회귀 검사, 외부 환경 검증 범위는 본문 참조
acceptance:
  - Electron에서 관리하는 Next.js와 FastAPI로 데모 채팅과 파일 미리보기가 동작한다
  - HTTP와 WebSocket은 실행 시 정한 루프백 주소와 앱 세션 인증을 사용한다
  - 시작 실패와 재실행을 처리하고 앱 종료 시 실행한 프로세스를 정리한다
links: [261125_015_local-only-runtime]
---

# Electron 로컬 실행 기반

## 목표

Electron에서 기존 Next.js 화면과 FastAPI를 함께 띄워 채팅·미리보기 흐름을 재사용한다. 현재 프런트엔드의 WebSocket 주소는 빌드 시점에 들어가므로 런타임에 달라지는 주소를 전달하는 경로가 필요하다. [Next.js 설정](../../../frontend/next.config.ts) · [WebSocket 주소](../../../frontend/src/lib/constants.ts)

Electron 메인에서 로컬 Next.js와 FastAPI로 이어지는 실행 경로를 기획서에서 확인할 수 있다. [목표 아키텍처](../README.md#실행-구조)

## 범위

- Electron 메인의 프로세스 수명 관리와 초기화 상태, Next.js `standalone`, FastAPI, 로컬 프로필 부트스트랩을 연결한다.
- 데스크톱 화면의 Next.js `output: 'export'` 전환을 검증한다. 현재 로컬 앱은 요청 시 실행되는 인증·첨부·파일 프록시와 미리보기 정책을 사용한다. 인증, 첨부·다운로드, 채팅 HTTP·WebSocket, 미리보기 헤더와 동적 탐색을 루프백 FastAPI 및 Electron에 연결한 뒤, 정적 빌드로 같은 흐름을 검증한다. 이 경로의 동등성이 확인될 때까지 `standalone`으로 개발한다. [Next.js 정적 내보내기 제약](https://nextjs.org/docs/app/guides/static-exports#unsupported-features)
- 두 서버를 루프백에 바인딩하고 앱 세션 인증과 허용 출처를 적용한다. 렌더러는 필요한 IPC만 사용한다.
- [015의 SQLite 개발 런타임](../progress/261125_015_local-only-runtime.md)을 이어받아 Electron 앱 데이터 폴더에 DB와 작업 파일을 둔다. 파일 수명과 용량 한도는 002, 패키징은 004에서 다룬다.

## Acceptance

- [ ] Electron에서 `AI_MODEL=demo` 대화와 Office 파일 미리보기가 동작한다.
- [ ] 포트가 바뀌어도 HTTP와 WebSocket이 올바른 로컬 서버에 연결되고, 앱 세션 인증을 거치지 않은 요청은 거절한다.
- [ ] 준비되기 전 상태와 시작 실패를 화면에 표시한다. 앱 종료나 재실행 후 관리 대상 서버가 중복 실행되지 않는다.

## 체크리스트

- [ ] 실행 방식과 런타임 주소 전달 결정을 기록한다.
- [ ] Electron 실행과 로컬 인증·채팅·미리보기 검증을 기록한다.

## 2026-11-25 구현과 검증

**Electron 트레이와 자식 프로세스.** 빈 프로필에서 Electron이 실행별 인증값과 동적 루프백 포트를 생성한다. Next.js 채팅과 FastAPI 로컬 프로필을 준비하고 사이드카 종료를 감지한다. 창 닫기는 트레이로 보내고 앱 종료·부모 파이프 종료는 서비스를 정리한다.

개발 Electron에서 실제 채팅방, 프로필 조회, 권한 없는 UI·API 요청 403을 검증했다. 기기별 자동 시작과 절전 복귀는 실제 OS에서 추가 검증한다. [사용 사양](../../../docs/specs/desktop-runtime.md) · [검증 범위](../../../docs/known-limitations.md)

실제 DMG 검증에서 Next standalone의 배포용 설정을 자식 프로세스에 전달하도록 수정했다. 설치본에서 개발용 webpack 모듈 없이 기동하고 문서 승인과 앱 재시작을 통과했다. 별도 파일 창은 선택한 문서 URL 하나만 읽으며 해당 창에서 다른 앱 API 요청이 차단됨을 확인했다.

## 2026-11-26 야간 진행

작업별 결과와 결정 필요 사항: [야간 진행 결과](../reports/261126-overnight/261125_001_electron-local-runtime.md)
