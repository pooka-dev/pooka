# ADR 0023 · Antigravity CLI(`agy`) 일반 채팅 실행기

2026-12-02 · 채택 · [ADR 0002](0002-subscription-cli-chat.md)의 실행기 목록에 세 번째 실행기를 더한다

## 맥락

일반 채팅은 사용자가 설치하고 로그인한 Claude Code 또는 Codex를 텍스트 전용으로 실행한다([ADR 0002](0002-subscription-cli-chat.md)). 사용자는 Google 계정의 Antigravity CLI(`agy`)도 같은 방식으로 쓰기를 원했다. `agy` 1.5.21의 실측 결과는 [계획](../plans/agent-browser-and-usage-analytics.md#5-antigravity-cliagy-실행기와-추가-요청2026-12-02)에 있다.

- `--print --output-format stream-json`은 `init`(모델) → `step_update`(`text_delta`, `tool` 단계) → `result`를 낸다.
- `--settings`는 `permissions`와 `enableTerminalSandbox`만 받는다. `deny: ["*"]`로는 파일 읽기를 막지 못했고, 도구별 거부 규칙으로는 막았다.
- 로그인 정보는 `~/.gemini/antigravity-cli`와 키체인에 있다. 별도 로그인·로그아웃 명령은 없고, 인수 없는 `agy`를 터미널에서 실행해 로그인한다.
- 사용자 훅과 `GEMINI.md`를 끄는 설정은 없다. 대화 기록은 `agy`가 자체 폴더에 남긴다.

## 선택지

1. 지원하지 않는다.
2. 실시간 입력과 도구를 포함해 Claude Code와 같은 수준으로 붙인다. `agy`에는 도구 호출마다 응답하는 제어 채널이 없다.
3. Codex·Claude Code의 비실시간 경로와 같은 텍스트 전용 실행기로 붙이고, 도구 시도는 실행 실패로 다룬다.

## 결정

3번을 채택한다.

**실행**

- 가명처리한 본문을 `--print=<본문>`으로 넘긴다. 대시로 시작하는 본문도 인수로 해석되지 않는다.
- 함께 쓰는 인수: `--output-format stream-json`, `--disable-slash-commands`, `--print-timeout 110s`, `--model <기본 ID>`, `--effort <수준>`, `--settings`
- `--settings`는 `read_file(*)`, `read_file(/)`, `write_file(*)`, `command(*)`, `mcp(*)`, `read_url(*)`를 거부하고 터미널 샌드박스를 켠다.
- 자식 프로세스는 다른 실행기와 같은 제한된 환경 변수와 방 작업 폴더를 쓴다.
- 실측한 이벤트(`init`, `step_update`, `result`)와 단계(`user_input`, `agent_response`)만 받는다. `init` 전에 다른 이벤트가 오거나, `init`의 모델이 요청한 모델과 다르거나, `tool` 단계나 알 수 없는 이벤트·단계가 오거나, `result`가 성공이 아니거나, 스트림 본문과 `result.response`가 다르면 실행을 실패로 끝낸다. 실패한 실행의 본문은 저장하지 않는다.
- 모델을 고르지 않은 요청도 앱 기본 모델(`gemini-4-neon`)이 그 노력 수준을 지원하는지 실행 전에 확인한다.

**모델과 점검**

- `agy models`의 `gemini-4-neon-low`처럼 노력 수준이 붙은 ID를 모델 하나와 노력 수준 목록(low → max 순)으로 묶는다. 기본 모델은 `gemini-4-neon`, 기본 노력 수준은 medium이다.
- Runtime Doctor는 `--help`에 위 인수가 모두 있는지 확인한다. 로그인 확인은 `agy models`가 성공하는지로 한다.

**연결**

- 앱 안 **연결**과 **연결 해제**는 두지 않는다. **터미널에서 연결**이 인수 없는 `agy`를 운영체제 터미널에서 실행한다([ADR 0019](0019-in-app-cli-account-connection.md)).
- 설정에는 로그인 해제를 `agy`에서 직접 하라는 안내를 표시한다.
- 2026-12-06 개정: `agy` 1.5.25의 `agy acp --login`으로 Google 계정을 앱 안에서 연결하고 로그인 방식을 고르게 했다. [ADR 0030](0030-antigravity-in-app-login.md)

## 영향

- 실행기 우선순위, 방 활동 표시, 사용 통계의 `runner_connected` 값에 `agy`가 추가된다.
- 알려진 한계:
  - 사용자 훅(`hooks.json`)과 `GEMINI.md`가 실행에 적용될 수 있다. POOKA는 이를 끌 수 없다.
  - 가명처리한 대화가 `agy`의 대화 기록에 남는다. 방을 삭제해도 그 기록은 지우지 않는다.
  - 실시간 입력과 실행 중 질문은 지원하지 않는다. 페이지 읽기 도구([ADR 0021](0021-agent-page-tool.md))는 2026-12-10 개정으로 `agy acp` 경로에서 지원한다. [ADR 0033](0033-antigravity-page-tool.md)
- `agy`가 출력 형식이나 설정 키를 바꾸면 Doctor가 **업데이트 안내**를 표시하고 실행하지 않는다.

[채팅방의 실행기](../specs/protected-runtime.md#채팅방의-실행기) · [데스크톱 사용](../specs/desktop-runtime.md)
