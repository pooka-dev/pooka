# ADR 0025 · 사용자의 브라우저 세션으로 읽기: 프로필 선택·가져오기와 읽는 중 로그인

2026-12-02 · 채택 · [ADR 0021](0021-agent-page-tool.md)·[ADR 0024](0024-codex-page-tool-and-browser-choice.md)의 로그인 처리를 바꾼다

## 맥락

에이전트 페이지 읽기와 웹 예약의 목적은 사용자가 이미 로그인한 세션으로 읽는 것이다. 실측해 보니 두 가지가 맞지 않았다.

- 읽기 스크립트는 ego lite 프로필 목록의 첫 항목을 썼다. 이 기기에서 첫 항목은 다른 사람의 프로필(`Profile 3`)이었고, 사용자의 기본 프로필(`Profile 1`)은 두 번째였다. 같은 github.com이 기본 프로필에서는 로그인 상태, 첫 항목에서는 로그아웃 상태로 읽혔다.
- 로그인이 필요하면 페이지 도구는 "로그인 필요"만 모델에 돌려줬다. 사용자가 로그인한 뒤 같은 요청을 처음부터 다시 해야 했다.

평소 쓰는 Chrome 프로필을 직접 자동화할 수는 없다. Chrome 136 이상은 기본 사용자 데이터 폴더에서 원격 디버깅을 막고, 실행 중인 프로필은 잠겨 있다. ego lite는 Chrome·Edge·Brave 등의 프로필을 자기 프로필로 가져오는 공식 명령(`ego-browser import`)을 제공한다.

## 결정

**프로필**

- 설정 → 실행 환경 **브라우저 로그인 세션**과 시작 가이드의 브라우저 단계에서 ego lite 프로필을 고른다. 고르지 않으면 ego lite의 기본 프로필을 쓴다. 고른 프로필이 사라지면 다른 프로필로 바꾸지 않고 `no_profile`로 멈추며, 설정은 그 프로필을 "ego lite에 없는 프로필"로 선택된 채 보여 준다.
- 선택은 사용자 계정의 `browser_profile`에 저장하고, 채팅 페이지 읽기·에이전트 페이지 읽기·웹 예약이 모두 같은 프로필을 쓴다.
- **다른 브라우저의 로그인 가져오기**는 `ego-browser import list`가 찾은 프로필만 보이고, 확인 대화상자를 거쳐 `ego-browser import --browser <b> --profile <dir> --no-default`를 실행한다. `--clear-existing-profiles`는 쓰지 않는다. 가져오기는 한 번에 하나만 실행하고, 새로 생긴 프로필 하나를 읽기에 쓰도록 고른다. 새 프로필을 찾지 못하면 사용자가 목록에서 직접 고르게 안내한다. POOKA는 다른 브라우저의 파일을 직접 읽지 않는다.
- Chrome을 고른 사용자는 지금처럼 POOKA 전용 Chrome 업무 프로필에서 한 번 로그인한다.

**읽는 중 로그인**

- 페이지 도구의 읽기가 로그인이나 보안 확인을 만나면, 실행기의 도구 호출을 열어 둔 채 카드에 **로그인 완료 · 다시 읽기**와 **읽지 않고 계속**을 보인다. 브라우저 창은 사용자에게 넘긴다(ego lite `handOff`, Chrome은 로그인 창을 새로 띄움 · [ADR 0026](0026-headless-chrome-reads.md)).
- 사용자가 완료를 누르면 사용자에게 넘긴 그 탭에서 같은 주소를 다시 열어 읽고, 읽은 뒤 탭을 닫는다. 대기는 한 번에 180초, 한 요청에 두 번까지다. 시간이 지나거나 **읽지 않고 계속**을 누르면 로그인이 필요하다는 도구 오류를 돌려준다.
- 실측: Claude Code 2.1.332의 SDK MCP 도구 호출과 Codex 0.172의 `item/tool/call`은 모두 200초 동안 답을 기다린 뒤 정상으로 턴을 마쳤다.
- 대기 동안 실행 제한은 멈추고 금고는 연장하되, 실행 시작 후 10분 상한은 그대로다. 대기 시간은 금고가 남은 시간에서 60초를 뺀 값을 넘지 않고, 30초가 안 남았으면 기다리지 않고 로그인이 필요하다고 알린다.

## 영향

- 기존 사용자의 ego lite 읽기와 예약은 이제 ego lite 기본 프로필을 쓴다. 이전에 첫 항목 프로필에서 로그인해 둔 사이트는 다시 로그인하거나 설정에서 그 프로필을 골라야 한다.
- 새 API: `GET /runtime/browser-profiles`, `PUT /runtime/browser-profile`, `POST /runtime/browser-profiles/import`, `POST /runtime/rooms/{room}/cli-runs/{run}/page-logins`. 마이그레이션 `0055_browser_profile`이 `users.browser_profile`을 추가한다.
- 가져오기는 사용자의 ego lite에 프로필을 하나 더 만든다. 지우기는 ego lite에서 한다.

[채팅방의 실행기](../specs/protected-runtime.md#채팅방의-실행기) · [데스크톱 사용](../specs/desktop-runtime.md) · [디자인 시스템](../specs/design-system.md)
