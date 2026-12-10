# ADR 0034 · Antigravity CLI 페이지 읽기 도구(`agy acp`)

2026-12-10 · 채택 · [ADR 0021](0021-agent-page-tool.md)·[ADR 0024](0024-codex-page-tool-and-browser-choice.md)의 `read_web_page`를 Antigravity CLI로 넓히고 [ADR 0023](0023-antigravity-cli-runner.md)의 "페이지 읽기 도구 없음"을 개정한다

## 맥락

Antigravity CLI(`agy`) 실행기는 인쇄 모드(`--print`)로 모든 도구를 거부하고 도구 단계가 오면 실행을 끝낸다([ADR 0023](0023-antigravity-cli-runner.md)). 인쇄 모드에는 실행마다 MCP 서버를 붙일 방법이 없다. `--settings`는 `mcpServers`를 받지 않고, `agy mcp add`는 사용자 전역 설정에 쓴다.

2026-12-10 이 기기의 `agy` 1.5.28에서 확인한 사실:

- `agy acp`는 stdio JSON-RPC로 Agent Client Protocol을 제공한다. `initialize`는 `protocolVersion: 1`과 `agentCapabilities._meta.antigravity.systemPrompt.append: true`를 보고한다.
- `session/new`의 `mcpServers`에 stdio 서버를 주면 `agy`가 그 프로세스를 띄우고 `server/discover`(오류로 답해도 됨), `initialize`, `tools/list`를 보낸다.
- 모델이 도구를 부르면 `tool_call`(`name: call_mcp_tool`, `ServerName`, `ToolName`, `Arguments`) 알림 뒤에 `session/request_permission`이 온다. 선택지는 `allow_once`·`reject_once`다. 허용하면 MCP `tools/call`이 오고 결과를 기다린다. 75초 늦게 허용해도 그대로 진행했다. 도구 호출은 허용 시점부터 3분 뒤 끝난다. `reject_once`를 고르면 모델 답변 없이 턴이 끝난다.
- `session/set_model`(`<모델>-<노력 수준>`) 뒤에는 `config_option_update`가 `model`과 `thought_level` 현재값을 보고한다. 같은 값으로 바꿔도 온다.
- 기본 에이전트의 `read_file`·`search_web`은 권한 요청 없이 바로 실행됐다. `--gemini-dir`의 `config/agents/<이름>.md`에 `tools: []`인 에이전트를 두고 `--agent`로 고르면 모델에 보이는 도구가 `call_mcp_tool`, `list_resources`, `read_resource`, `manage_task`뿐이었다. 웹 검색·파일 요청에는 할 수 없다고 답했다.
- 작업 폴더의 `.agents/agents/pooka-reader.md`(`tools: [read_file, search_web]`)는 `--gemini-dir`의 같은 이름 에이전트보다 우선해 도구를 열었다. 작업 폴더가 git 저장소 안이면 저장소 최상위까지 올라가며 `.agents`(`.agent`, `_agents`, `_agent`)를 찾았고, 저장소 밖이면 상위 폴더의 것은 쓰지 않았다.
- 빈 `--gemini-dir`에서도 실제 프롬프트가 로그인된 계정으로 실행됐다(macOS 키체인). 이 폴더를 쓰면 사용자 `~/.gemini`의 설정·허용 규칙·훅·MCP 서버가 적용되지 않고, 대화 기록도 이 폴더에 남는다.

## 선택지

1. 지금처럼 Antigravity CLI에는 도구를 주지 않는다.
2. `agy mcp add`로 사용자 전역 설정에 POOKA 서버를 등록한다. 사용자의 다른 `agy` 사용에도 도구가 보이고, 실행이 끝나도 남는다.
3. 페이지 도구를 쓰는 실행만 `agy acp`로 띄우고, 실행마다 상태 폴더·에이전트·MCP 서버를 준다.

## 결정

3번을 채택한다. 페이지 도구가 없는 실행은 지금의 인쇄 모드를 그대로 쓴다.

**실행**

- `agy acp --gemini-dir <앱 데이터>/agy-runs/run-<임의> --agent pooka-reader --disable-telemetry --sandbox`를 다른 실행기와 같은 제한된 환경으로 실행한다. 작업 폴더는 방 폴더가 아니라 실행마다 새로 만드는 빈 임시 폴더(`pooka-agy-work-*`)다. 페이지 도구에는 파일이 필요 없다. 시작 전에 그 폴더와 파일 시스템 최상위까지의 모든 상위 폴더에(저장소 표시가 `.git`·`.hg`·`.jj` 무엇이든) `.agents`·`.agent`·`_agents`·`_agent`가 있는지 보고, 있으면 `agy`를 띄우지 않고 실패로 끝낸다. 작업 공간의 에이전트나 MCP 설정이 POOKA의 에이전트·서버를 대신하지 못하게 하기 위해서다.
- 상태 폴더는 실행마다 새로 만들고(0700) 실행이 끝나면 지운다. 가명처리한 대화 기록도 함께 지워진다. 비정상 종료로 남은 폴더는 하루가 지나면 다음 실행이 지운다.
- 폴더에는 `tools: []`인 `pooka-reader` 에이전트와, 인쇄 모드와 같은 거부 규칙(`read_file`, `write_file`, `command`, `read_url`)과 터미널 샌드박스를 켠 `settings.json`을 둔다.
- 순서: `initialize`(프로토콜 1과 시스템 문구 추가 지원 확인) → `session/new`(POOKA MCP 서버 하나, `_meta.antigravity.systemPrompt.append`로 도구 사용 규칙) → `session/set_model`. 고른 모델·노력 수준이 `availableModels`에 없거나 뒤따르는 `config_option_update`가 같은 값을 보고하지 않으면 프롬프트를 보내지 않는다. 턴 중에 다른 값을 보고하면 실행을 끝낸다.

**POOKA MCP 서버**

- `session/new`의 서버는 앱과 같은 Python으로 실행하는 고정 모듈 `pipeline/runtime/agy_mcp_relay.py`다(`python -I -B`). 표준 라이브러리만 쓰고, 받은 줄을 이 실행의 `127.0.0.1` 임의 포트로 전달하고 답을 돌려줄 뿐이다.
- 연결은 실행마다 만든 비밀값(32바이트)을 첫 줄로 보내야 받는다. 비밀값과 포트는 `session/new`의 서버 환경 변수로만 넘긴다. 한 실행에 연결은 하나만 받고, 연결된 뒤에는 수신을 닫는다. 인증하지 못한 연결은 8개까지만 받는다.
- 서버 이름은 실행마다 `pooka-<임의 12자>`로 정하고 시스템 문구에도 그 이름을 쓴다. `ServerName`이 이 이름인 호출만 POOKA 호출로 본다. 다른 곳에서 정의한 `pooka` 서버는 다른 도구로 다뤄 실행을 끝낸다.
- MCP 메시지는 백엔드가 직접 답한다. 도구는 `read_web_page(url)` 하나이고, 다른 메서드는 `Method not found`다.
- 앱 프로세스 안 서버(Claude Code의 SDK MCP) 방식은 `agy`가 stdio·HTTP 서버만 받아 쓸 수 없다. 루프백 HTTP MCP 서버는 Streamable HTTP를 백엔드에 따로 구현하고 인증 헤더를 `agy`에 맡겨야 해, 줄 단위로 중계하는 고정 모듈을 골랐다.

**승인과 거부**

- `session/request_permission`이 `call_mcp_tool`·이 실행의 서버 이름이고 비어 있지 않은 `toolCallId`가 있으면 ADR 0021·0024와 같은 승인 카드(실행기 이름, 전체 주소, 브라우저 선택)를 보인다. 60초 자동 거부, 실행당 5회(거부 포함), 한 번에 하나, 주소 검사, 가명처리, 12,000자 한도, 저장 제외도 같다.
- 사용자의 결정과 관계없이 `agy`에는 `allow_once`로 답하고, 거부·한도 초과·알 수 없는 도구는 POOKA 서버가 오류 결과로 돌려준다. `reject_once`는 모델 답변 없이 턴을 끝내므로 쓰지 않는다. 승인하지 않은 주소나 다른 도구 이름의 `tools/call`은 브라우저를 열지 않고 오류로 답한다.
- 그 밖의 권한 요청, POOKA 서버가 아닌 `tool_call`·`tool_call_update`, `fs/*`·`terminal/*` 같은 클라이언트 요청, `toolCallId`가 없는 도구 알림, `session/new`의 시작 모드나 이후 모드가 `default`가 아닌 경우, 실측하지 않은 알림은 권한 요청을 `cancelled`로 답하고 `session/cancel`을 보낸 뒤 실행을 실패로 끝낸다. 실패한 실행의 본문은 저장하지 않는다.

**시간**

- 승인 대기와 읽기 시간은 ADR 0021처럼 실행 제한에서 뺀다.
- `agy`가 도구 호출을 3분 뒤 끝내므로, 허용 시점부터 165초 안에 결과를 보낸다. 로그인 대기는 남은 시간에서 30초를 뺀 만큼만 기다리고, 165초가 지나면 시간 제한 오류를 먼저 보내고 늦게 끝난 읽기 결과는 버린다. `tools/call`이 왔을 때 남은 시간이 5초 미만이면 브라우저를 열지 않고 같은 오류로 답한다.
- 허용했지만 `agy`가 부르지 않은 호출은 그 도구 호출이 `completed`·`failed`로 끝나거나 호출 시간이 지나면 버려, 다음 요청을 "한 번에 하나"로 막지 않는다.

**점검**

- Runtime Doctor는 `agy acp --help`에 `--gemini-dir`, `--agent`, `--disable-telemetry`, `--sandbox`가 있고, 임시 상태 폴더에서 `initialize`만 보내 위 지원을 확인했을 때 `page_tool`을 켠다. 모델 호출은 하지 않는다. 확인에 성공한 결과만 실행 파일 경로·버전마다 앱 실행 동안 기억하고, 실패는 다음 점검에서 다시 확인한다.
- 채팅 화면은 `page_tool`이 켜진 Antigravity CLI에 `page_tool: true`를 보내고, "주소를 붙여 넣으라"는 안내를 보이지 않는다.

## 영향

- `agy acp`의 메시지 형식, 에이전트 정의, 도구 이름이 바뀌면 실행이 실패로 끝난다. 도구를 쓰지 않는 Antigravity 실행(인쇄 모드)은 영향이 없다.
- Antigravity CLI가 기본 에이전트 규칙 일부를 계속 적용할 수 있다. 사용자 `GEMINI.md`·훅은 별도 상태 폴더라 적용되지 않는다. 작업 폴더는 빈 임시 폴더라 프로젝트 지시서가 없다. 임시 폴더의 상위 어디에든 `.agents` 등이 있는 기기에서는 이 도구로 실행할 수 없다.
- 남은 위험: `agy` 1.5.x는 사용자 전역 스킬을 `~/.agents/skills`에서 읽는다. `--gemini-dir`이 이 위치를 바꾸는지는 확인하지 않았으므로 사용자의 스킬 문구가 모델 맥락에 들어갈 수 있다. 에이전트에 도구가 없고 POOKA 밖 도구 호출은 실행을 끝내므로 도구는 계속 막힌다.
- 이 경로의 가명처리 대화는 실행이 끝나면 지워진다. 인쇄 모드의 기록은 ADR 0023처럼 남는다.
- 최종 응답 본문을 다시 보내 주는 필드가 없어 인쇄 모드의 "최종 응답 = 스트림 본문" 검사는 하지 않는다. 대신 턴이 `end_turn`으로 끝나야 저장한다.
- Windows에서 빈 `--gemini-dir`로 로그인이 유지되는지는 확인하지 않았다. 실패하면 로그인 오류로 실행이 끝난다.
- 실행마다 `agy`의 내장 파일(약 3MB)을 새 상태 폴더에 풀어 시작이 1~2초 늘 수 있다.

[채팅방의 실행기](../specs/protected-runtime.md#채팅방의-실행기) · [실행 코드](../../backend/pipeline/runtime/agy_acp.py)
