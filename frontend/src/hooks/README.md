# 공용 훅

여러 화면에서 쓰는 React 수명 주기와 상호작용 훅이 있다. [`useControllableState`](use-controllable-state.ts)는 제어형과 비제어형 상태를 연결하고, [`useCopyToClipboard`](use-copy-to-clipboard.ts)는 복사 상태를 제공한다. [`useWebSocket`](use-websocket.ts)은 소켓 연결과 이벤트 수신을 담당한다.

현재 인증, 채팅방, 공유, 슬래시 명령의 일부 HTTP 요청도 이곳에 있다. 신규 HTTP 서버 상태 훅과 이전하는 기존 훅은 [도메인 레이어](../domain/README.md)에 둔다. 화면 입력, 포커스, 연결 같은 생명주기 훅은 여기서 관리한다.
