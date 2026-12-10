# 에이전트 브라우저 도구와 동의 기반 사용 통계

2026-12-02 · 계획(독립 검토 반영) · 기준 커밋 `a8d216d`(v0.1.2) · 작업 브랜치 `doooss/tracking-and-browser`

사용자 요청은 세 가지다.

1. v0.1.2를 만들고 로컬에서 확인할 수 있게 한다.
2. 쿠키 동의와 연결한 GA 트래킹을 도입하되 앱 안 사용도 고려한다.
3. Claude Code에서 ego lite(ego-browser)가 인식되지 않는다.

모든 작업은 한 브랜치에 기능별 커밋으로 올린다. 독립 검토는 PR을 나누라고 권했지만, 사용자가 단일 브랜치를 요청했으므로 커밋 단위로 나눈다.

## 1. v0.1.2 릴리스와 로컬 확인

**v0.1.2를 만든 방식**

- 릴리스 GitHub App이 `pooka-dev/pooka`에 설치되어 있지 않다(`GET /repos/pooka-dev/pooka/installation` → 404). 그래서 **Production Release**가 토큰 단계에서 실패한다.
- v0.1.1과 같은 방식으로 워크플로 단계를 사용자 계정으로 실행했다.
  - 기반: `v0.1.2-canary.2`(`a8d216d`)
  - `chore(release): v0.1.2` 커밋 `a0ea357`, 태그, main fast-forward
  - Release 게시
- 게시 이벤트로 **Attach desktop installers**가 자동 시작되었다.

**설치 파일 빌드가 실패한 원인과 조치**

- 두 플랫폼 모두 `desktop/smoke.cjs:1192`에서 실패했다.
  - 작성란 기본 글자가 11px로 바뀌었는데(ADR 0017) 스모크가 12px를 기대했다.
  - 패키지 빌드에서만 도는 검사라 그동안 드러나지 않았다.
- **조치:**
  - 스모크가 `workspace-view-options.json`의 기본값을 읽도록 고쳤다.
  - 수동 실행에 `harness: workflow`를 둬서 v0.1.2를 고친 테스트로 다시 빌드한다.
  - v0.1.1 실패는 develop 스모크로 이전 앱을 검사한 불일치였다. 릴리스 빌드는 태그 안의 테스트(`harness: tag`)를 쓴다.

**남은 일**

1. 설치 파일 첨부가 끝나면 `SHA256SUMS-test`를 대조한다.
2. macOS DMG를 `/Applications`에 설치한다. 기존 앱은 백업한다.
3. README 절차대로 첫 실행을 확인한다.
4. 릴리스 App 설치는 조직 관리자가 해야 한다. 설치하면 **Production Release**가 원래대로 동작한다.

## 2. 에이전트 브라우저 도구(Claude Code v1)

### 문제와 근거

사용자의 Claude Code에는 ego-browser 스킬이 있지만 POOKA의 일반 채팅 실행기에는 다음이 모두 없다([ADR 0002](../adr/0002-subscription-cli-chat.md)).

- **비실시간 경로:** `--setting-sources ""`, `--tools ""`, 빈 MCP 설정
- **실시간 경로:** AskUserQuestion과 `manual` 권한만 있다

그래서 실행기는 브라우저를 알지 못한다. POOKA의 ego lite 읽기 자체는 정상이다(ego-browser 0.6.4.23, example.com 0.5초 `COLLECTED`).

### 결정

**v1은 Claude Code 실시간 입력 경로에만 `read_web_page` 도구 하나를 준다.** 기록은 ADR 0021에 남긴다.

**Codex를 제외하는 이유**

- `dynamicTools`는 실험 API 선택이 필요하다.
- 현재 턴 루프는 서버 요청을 모두 거부하고 개발자 지시도 도구 사용을 막는다.
- Codex에는 실시간 입력 채널이 없다.

**연결 방식**

- 실시간 실행의 `initialize` 제어 요청에 `sdkMcpServers: ["pooka"]`를 보낸다.
- `--mcp-config`는 `{"mcpServers":{"pooka":{"type":"sdk","name":"pooka"}}}`이다.
- POOKA가 `mcp_message`(`initialize`, `notifications/initialized`, `tools/list`, `tools/call`)에 직접 답한다.
- 이 경로가 동작함을 확인했다: Claude Code 2.1.332가 초기화 중에 `mcp_message`를 보낸다. 이 확인은 모델을 호출하지 않았다.

**승인**

- 도구 호출은 먼저 `can_use_tool`로 온다. 이것을 승인 단계로 쓴다.
- 채팅에 "Claude Code가 이 페이지를 읽으려 합니다"와 **전체 주소**를 보이고 **읽기 허용 / 거부**를 받는다.
- 60초 안에 답이 없으면 거부로 처리한다. 거부는 모델에 거부로 전달된다.
- 결정은 사용자·방·실행·호출 ID에 묶는다. 저장하는 허용은 없다.

**읽기**

- 승인된 `tools/call`만 `WebReadingService`로 한 번 읽는다.
- 주소 조건은 다음과 같다.
  - 공개 http(s)만 허용한다.
  - **주소 안의 가명 토큰은 되돌리지 않는다.** 토큰이 보이면 도구 오류로 돌려준다.
  - 이동을 마친 최종 호스트가 승인한 호스트와 다르면 본문을 쓰지 않는다.
- 로그인이 필요하면 "로그인 필요"를 모델에 그대로 돌려준다. 이번 버전에서는 카드 안에서 다시 시도하지 않는다.

**보내는 내용**

- 앞 **12,000자**만 쓴다. 사용자 메시지를 바로 보낼 수 있는 한도와 같다.
- 같은 실행의 금고와 NER로 가명처리한다.
- 가명처리가 시간 안에 끝나지 않거나 토큰 모양의 텍스트 때문에 실패하면 보내지 않는다. 이때는 도구 오류로 돌려주고 실행은 계속된다.
- 사용자는 바이트가 아니라 주소를 승인한다. 보낸 가명처리본은 실행의 **전송 내용**에서 볼 수 있다.

**제한**

- 한 실행에서 승인 요청은 5번까지다. 거부도 횟수에 포함한다.
- 한 번에 하나만 처리한다. 동시에 들어온 두 번째 호출은 "한 번에 한 페이지만" 도구 오류로 돌려준다.
- 셸·다른 MCP·사용자 스킬은 계속 끈다.

**시간 제한**

- 승인을 기다리는 동안 채팅 실행 제한(120초)을 멈춘다.
- 금고 유효 시간은 승인 대기만큼 늘리되, 실행 시작 후 10분을 넘지 않는다.

**저장**

- 페이지 본문은 방 기록(프롬프트)에 넣지 않는다. 다음 턴의 최근 대화로 다시 보내지 않기 위해서다.
- 실행 화면에는 "페이지 읽음 · 호스트 · 글자 수"만 남긴다.

**도구가 없는 실행기**

Codex나 실시간 입력이 아닌 Claude Code에서 "ego browser"·"브라우저로"를 쓰면 다음을 안내한다. "이 실행기는 브라우저를 직접 열 수 없습니다. 주소를 붙여 넣으면 이 기기에서 읽어 첨부합니다."

**알려진 한계**

실시간 입력은 처음에 Claude Code 2.1.332 macOS arm64에서만 켰고, 자동 업데이트로 도구가 사라지는 문제 때문에 2026-12-10 2.1.332 이상으로 넓혔다([ADR 0021](../adr/0021-agent-page-tool.md)). 실행 환경 점검에 이 상태를 표시한다.

### 수용 기준

1. Claude Code 방에서 "ego browser로 https://example.com 내용 요약해줘"를 보낸다. 승인 카드에 전체 주소가 보이고 포커스는 작성란에 남는다.
2. **읽기 허용**을 누르면 카드가 `읽는 중 → 읽음(글자 수)`로 바뀌고 응답이 그 내용을 반영한다. 전송 내용에는 가명처리본이 보인다.
3. **거부**하거나 60초가 지나면 모델은 거부를 받고 실행은 정상 종료한다.
4. 승인 대기 중 **중지**하면 실행이 중단되고 브라우저는 열리지 않는다.
5. 6번째 요청, 동시 요청, 가명 토큰이 든 주소, 내부망 주소는 브라우저를 열지 않고 도구 오류로 끝난다.

## 3. 동의 기반 사용 통계(데스크톱, 마지막 단계)

### 결정

GA 스크립트는 앱 화면에 넣지 않는다. 동의한 설치에서만 백엔드가 GA4 Measurement Protocol로 허용 목록의 이벤트를 보낸다. ADR 0022에 기록하고 [ADR 0001](../adr/0001-local-only-runtime.md)과 AGENTS.md "Desktop changes"를 고친다. 프로젝트가 정한 제3자 자동 전송은 이번이 처음이다.

**동의와 식별자**

- 계정이 아니라 **설치** 단위다.
- 앱 데이터 폴더의 `analytics.json`에 `consent`(`granted`/`denied`), 무작위 `client_id`, 동의 시각을 둔다.
- 철회하면 `client_id`를 지우고 대기 중인 전송을 버린다.
- 기본은 미정이며, 미정이면 보내지 않는다.

**동의 문구에 넣을 것**

- 보내는 항목
- Google이 접속 IP를 볼 수 있다는 점
- 국외 이전(Google, 미국)
- 철회해도 이미 보낸 데이터는 Google 정책에 따른다는 점

**설정 위치**

- 설정 → 실행 환경 **사용 통계** 스위치(구현 때 기기 설정이 모인 실행 환경으로 옮김)
- 새 프로필의 시작 가이드 마지막 단계의 선택 체크박스(기본 해제)
- 웹 화면과 `localStorage` 경로는 두지 않는다.
- 웹 쿠키 배너의 분석 토글 기본값이 켜짐이라 유효한 동의가 아니다. 이 기본값은 끔으로 바로 고친다.

**이벤트**

| 이벤트 | 값 |
| --- | --- |
| `app_open` | `app_version`, `platform`. 백엔드 시작 시 보낸다. |
| `page_view` | 서버의 경로 템플릿 목록과 맞는 값만. 원래 경로는 받지 않는다. |
| `runner_connected` | `engine` |
| `attachment_added` | `kind`, `count` |
| `agent_page_read` | `result` |
| `document_approved` | 없음 |
| `schedule_created` | `kind` |

- 러너·문서·예약·페이지 읽기 이벤트는 백엔드에서 만든다.
- 모든 이벤트에 `session_id`와 `engagement_time_msec`를 넣는다.

**설정 주입**

- `ANALYTICS_MEASUREMENT_ID`와 `ANALYTICS_API_SECRET`은 정식 패키지 빌드에만 넣는다. 런타임 설정 파일이다.
- 테스트 빌드(`release-installers`의 `-test`)와 개발 환경은 끈다.
- 앱에 든 API secret은 추출될 수 있어 가짜 이벤트를 막지 못한다. ADR에 적는다.
- 설정이 없으면 동의 UI도 숨긴다.

**사람이 할 일**

GA4 속성을 만들고 측정 ID와 Measurement Protocol API secret을 발급한다.

### 수용 기준

1. 미정·거부 상태에서는 외부 요청이 0건이다.
2. 동의하면 허용 목록의 이벤트·필드만 간다. 목록 밖 값은 거부한다.
3. 철회하면 대기 중인 전송을 버리고 `client_id`를 지운다.
4. 설정이 없는 빌드에는 동의 UI가 없다.

## 4. 브라우저 안정화(완료한 범위)

- **실패 이유:** 실패 수집에 이유 코드를 붙인다(`timeout`, `no_profile`, `browser_unreachable`, `space_gone`, `chrome_start`, `exit` 등).
- **진단 기록:** 오류 출력 끝 2KB를 앱 데이터 폴더 `logs/browser.log`(256KB 순환, 개인정보 필터)에 남긴다. 패키지 앱은 백엔드 stderr를 버리기 때문이다.
- **채팅 안내:** 채팅 페이지 읽기는 시간 초과·프로필 없음·브라우저 시작 실패를 구분해 안내한다.
- **마감과 종료:** 각 수집에 50초보다 먼저 끝나는 마감을 넘긴다. Chrome 호스트 시작(12초)도 그 안에서 기다린다. 시간이 넘으면 하위 프로세스 그룹을 종료한다.
- **실행 환경 점검:** `ego-browser --version`을 실행해 업데이트 뒤 깨진 설치를 구분한다. 브라우저를 띄우는 `profiles()`는 점검에서 부르지 않는다.
- **남은 일:** 읽기 시점 대기와 로그인 감지 범위 조정은 실제 실패 기록이 쌓이면 범위를 정한다.

## 5. Antigravity CLI(`agy`) 실행기와 추가 요청(2026-12-02)

### 추가 요청과 결정

1. **작성란 포커스:** 입력칸 테두리 대신 작성란 전체를 옅게 강조한다. 완료.
2. **가명 복원:** 모델이 토큰을 `**P1#ab**`, `[**P1#ab**]`, `\[P1#ab\]`처럼 Markdown으로 바꾸면 실행이 실패했다. 발급한 토큰의 안쪽이 그대로면 복원한다. 완료.
3. **터미널 재연결:** 연결을 해제한 뒤 **터미널에서 연결** 한 번으로 공식 로그인 명령을 연다. 완료.
4. **`agy` 실행기:** 세 번째 일반 채팅 실행기로 붙인다. 완료, [ADR 0023](../adr/0023-antigravity-cli-runner.md).

### `agy` 실측(1.5.20, 1.5.21에서 재확인)

| 항목 | 결과 |
| --- | --- |
| 출력 | `--print --output-format stream-json`이 `init`(모델) → `step_update`(`agent_response`의 `text_delta`, `tool` 단계) → `result`(`status`, `response`)를 낸다. |
| 모델 | `agy models`가 `id<TAB>이름`을 준다. `gemini-4-neon-low`처럼 노력 수준이 붙은 ID는 `--effort`와 함께 쓸 수 없다. 기본 ID(`gemini-4-neon`) + `--effort low`는 동작한다. |
| 인증 | 로그인 정보가 `~/.gemini/antigravity-cli`와 키체인에 함께 있다. 임시 `HOME`에서는 로그인되지 않는다. 로그인 전에는 `agy models`가 "Please sign in"을 낸다. 로그인은 `agy`를 인수 없이 터미널에서 실행해 한다. |
| 도구 차단 | `--settings`는 `permissions`, `enableTerminalSandbox`만 받는다. `permissions.deny: ["*"]`는 파일을 읽었다(실패). `deny: ["read_file(*)", "read_file(/)", "write_file(*)", "command(*)", "mcp(*)", "read_url(*)"]`로는 파일 읽기·웹 열기·셸 실행 시도에서 도구 호출이 0건이었고 카나리아도 노출되지 않았다. |
| 기타 | `--mode plan`은 `--disable-slash-commands`와 함께면 효과가 없다고 경고한다. 사용자 훅(`hooks.json`)과 `GEMINI.md`를 끄는 설정은 없다. 대화 기록은 `agy`가 자체 폴더에 남긴다. |

### 결정

- **실행:** `agy`를 Codex·Claude Code와 같은 비실시간 경로로 실행한다.
  - 사용하는 인수: `--print=<가명처리본>`, `--output-format stream-json`, `--disable-slash-commands`, 위 거부 규칙의 `--settings`, `--print-timeout`
  - 환경 변수는 POOKA의 제한된 CLI 환경을 쓴다.
- **도구 시도 처리:** `tool` 단계가 하나라도 보이면 실행을 중단한다.
- **모델:** 노력 수준 접미사를 묶어 모델 하나와 노력 수준 목록으로 보인다. 실행할 때는 `--model <기본 ID> --effort <수준>`을 쓴다.
- **연결:** 앱 안 로그인 명령이 없으므로 **터미널에서 연결**(인수 없는 `agy`)만 둔다. 연결 해제 명령도 없어 버튼을 두지 않는다.
- **알려진 한계(ADR에 기록):**
  - 사용자 훅과 `GEMINI.md`가 실행에 적용될 수 있다. POOKA의 제한된 환경 변수에서는 Orca 상태 훅이 동작하지 않는다.
  - 가명처리한 대화가 `agy` 대화 기록에 남는다.
  - 실시간 입력과 페이지 읽기 도구는 지원하지 않는다.

## 6. Codex 페이지 읽기와 브라우저 선택, 읽기 안정화(2026-12-02)

### 요청

- ego lite뿐 아니라 Chrome으로도 에이전트가 페이지를 읽게 한다.
- Codex와 Claude Code가 같은 브라우저 세션(로그인 상태)을 쓴다.
- 에이전트 브라우저 읽기를 안정화한다.

### 실측

| 항목 | 결과 |
| --- | --- |
| Codex 0.172 | `initialize`에 `capabilities.experimentalApi: true`를 주면 `thread/start`의 `dynamicTools`를 받는다. 모델이 도구를 부르면 서버 요청 `item/tool/call`(`threadId`, `turnId`, `callId`, `tool`, `arguments`)이 오고, `{contentItems: [{type: "inputText", text}], success}`로 답하면 턴이 이어져 완료된다. 셸·앱·MCP는 지금처럼 꺼진 상태로 확인했다. |
| ego lite · korea.kr | 사이트가 알림 권한을 요청하자 ego lite가 작업을 사용자에게 넘겨 스크립트가 결과 없이 끝났다(`no_result`). 탐색 전에 `Page.addScriptToEvaluateOnNewDocument`로 알림·위치·푸시 요청을 거부하면 프롬프트 없이 3,147자를 읽었다. |
| gov.kr(SPA) | `plus.gov.kr`로 스크립트 이동한다. 탐색 직후 1,041자, 1초 뒤 1,858자다. 이 페이지는 `body`가 두 개로 파싱되어 "선택자가 하나일 때만" 규칙에 걸려 ego lite가 `INCOMPLETE`였다. 승인한 호스트와 다른 `plus.gov.kr`이라 페이지 도구는 본문을 버렸다. |
| Chrome 업무 프로필 | example.com, korea.kr, 네이버 뉴스는 1~2초에 읽었다. 앱을 다시 시작해도 남는 Chrome 호스트가 이전 스크립트를 계속 써서 처음 측정(gov.kr 411자)이 틀렸다. gov.kr은 자동 브라우저로 판단해 "서비스 접속이 차단되었습니다" 페이지로 보낸다. |
| ego lite 시간 | 권한 스크립트를 넣는 호출의 3초 보호 타이머가 남아 프로세스가 3.2초 뒤에 끝났다. 타이머를 지우자 0.9~1.9초로 돌아왔다. |

### 결정

- **공용 승인 채널:** Claude Code 전용이던 페이지 요청·승인·읽기 흐름을 실행기 공용으로 바꾼다. 승인 카드, 60초 자동 거부, 실행당 5회, 한 번에 하나, 주소 검사, 가명처리, 12,000자 한도는 그대로다.
- **Codex:** 페이지 도구를 쓰는 Codex 실행만 실험 API를 켜고 `read_web_page` 하나를 `dynamicTools`로 준다. `item/tool/call`이 오면 승인 카드를 띄우고, 허용하면 읽은 가명처리본을, 거부하면 실패 응답을 돌려준다. 다른 서버 요청은 지금처럼 실행을 중단한다. Runtime Doctor는 실측한 0.172.0 이상에서만 도구를 켠다.
- **같은 세션:** 두 실행기 모두 이 사용자의 같은 브라우저 프로필(ego lite의 첫 프로필 또는 POOKA Chrome 업무 프로필)로 읽는다. 한 번 로그인하면 다른 실행기와 예약도 같은 로그인을 쓴다.
- **브라우저 선택:** 승인 카드에 읽을 브라우저(ego lite / Chrome)를 고르는 목록을 둔다. 기본값은 설정의 브라우저이고, 고른 값은 그 한 번의 읽기에만 쓴다.
- **이동 허용:** 승인한 호스트의 하위 도메인으로 이동한 본문은 쓴다(`www.gov.kr` → `plus.gov.kr`). 다른 사이트와 상위 도메인은 계속 거부한다.
- **차단 사이트:** 자동 브라우저 차단을 우회하지 않는다. 차단 안내문이 읽히면 사용자가 다른 브라우저를 고른다.
- **안정화:**
  - 탐색 전에 알림·위치·푸시 권한 요청을 거부하는 스크립트를 넣는다(두 브라우저 공통).
  - 채팅 읽기는 본문 글자 수가 0.5초 간격으로 같아질 때까지 최대 6초 기다린 뒤 읽는다.
  - 그래도 브라우저 권한 창 때문에 멈추면 `browser_prompt` 사유로 "브라우저에서 권한 요청을 처리한 뒤 다시 시도하세요"를 안내한다.
  - 채팅 읽기는 선택자 대신 문서 전체(`document.body`)를 읽는다.
  - Chrome 호스트가 스크립트 버전을 보고하고, 사용자 탭과 로그인 대기가 없으면 업데이트 뒤 새 호스트로 바꾼다.

**상태:** 완료. [ADR 0024](../adr/0024-codex-page-tool-and-browser-choice.md). 실제 Codex + Chrome으로 korea.kr을 승인·읽기·답변까지 11초에 확인했고, ego lite는 네 사이트를 0.9~1.9초에 모두 읽었다.

### 수용 기준

1. Codex 방에서 "https://example.com 제목 알려줘"를 보내면 승인 카드가 뜨고, 허용하면 응답이 페이지 내용을 반영한다.
2. 거부·60초 초과·6번째 요청·토큰이 든 주소는 Codex에도 실패로 돌아가고 실행은 정상 종료한다.
3. 카드에서 Chrome을 고르면 Chrome 업무 프로필로 읽는다. Codex에서 로그인한 사이트를 Claude Code도 로그인 상태로 읽는다.
4. ego lite로 korea.kr을 읽으면 권한 프롬프트 없이 본문을 읽는다. gov.kr은 ego lite로 1,800자 이상을 읽는다.

## 7. 사용자의 브라우저 세션(2026-12-02)

### 요청

에이전트가 사용자의 로그인 세션으로 읽어야 한다. 로그인이 필요하면 사용자가 로그인하게 하고, 기존 프로필을 고르면 그 프로필을 바로 쓰게 한다.

### 실측

| 항목 | 결과 |
| --- | --- |
| ego lite 프로필 순서 | `profiles()`가 `Profile 3`(다른 사람), `Profile 1`(사용자 기본, `isDefault`), `Profile 2` 순서로 준다. 읽기 스크립트는 첫 항목을 써서 다른 사람의 프로필로 읽었다. github.com은 `Profile 1`에서 로그인 상태, `Profile 3`에서 로그아웃 상태였다. |
| 다른 브라우저 프로필 | `ego-browser import list`가 Chrome의 `Default`·`Profile 2`·`Profile 6`을 찾는다. `import --browser chrome --profile <dir> --no-default`는 기존 프로필을 두고 새 프로필을 더한다. |
| 평소 Chrome 프로필 | Chrome 136 이상은 기본 사용자 데이터 폴더의 원격 디버깅을 막고, 실행 중인 프로필은 잠겨 있다. 직접 자동화하지 않는다. |
| 도구 호출 대기 | 도구 답을 200초 미뤘을 때 Claude Code 2.1.332와 Codex 0.172 모두 기다렸다가 정상으로 턴을 마쳤다. |

### 결정

[ADR 0025](../adr/0025-user-browser-session.md)

- 설정과 시작 가이드에서 ego lite 프로필을 고른다. 고르지 않으면 ego lite 기본 프로필을 쓴다. 채팅 읽기·에이전트 읽기·웹 예약이 같은 프로필을 쓴다.
- 다른 브라우저 프로필은 확인 후 ego lite의 공식 가져오기로 들여오고, 새 프로필을 읽기에 쓴다.
- 에이전트 읽기가 로그인을 만나면 도구 호출을 열어 둔 채 **로그인 완료 · 다시 읽기**를 기다린다(180초, 두 번).

**상태:** 완료. 실제 ego lite로 기본 프로필 선택(github.com 로그인 상태)을 확인했다. 가져오기와 읽는 중 로그인은 가짜 ego lite·가짜 Codex로 시험했다. 사용자의 ego lite에 프로필을 더하고 로그인 창을 넘기는 일이라 실제 실행은 사용자가 확인한다.

## 8. 창 없는 읽기(2026-12-02)

**요청:** 읽기는 모두 창 없이 하고, 로그인이 필요할 때만 사용자에게 창을 보여 로그인하게 한다.

**실측**

- ego lite는 창 없는 실행 옵션이 없고 에이전트 탭이 보이는 상태로 렌더된다.
- 창 없는 Chrome은 0.4초에 뜨고 example.com·korea.kr·네이버 뉴스를 그대로 읽었다. gov.kr은 창 유무와 관계없이 차단했다.

**결정:** 사용자가 기본 브라우저는 ego lite로 유지하기로 했다. Chrome은 창 없이 읽고 로그인 때만 같은 프로필로 창을 띄운다. [ADR 0026](../adr/0026-headless-chrome-reads.md)

**상태:** 완료. 실제 Chrome으로 다음 순서를 확인했다.

1. 창 없는 읽기
2. 로그인 필요 → 창 표시
3. 로그인 뒤 같은 탭에서 회원 본문 읽기
4. 창 자동 종료
5. 다음 읽기는 다시 창 없이, 로그인 상태 유지

## 작업 순서와 검증

1. 완료: CI `harness`와 스모크 기대값 수정, 브라우저 진단.
2. 진행: Claude 도구 v1. 금고 연장, 실시간 경로의 SDK MCP, 승인 카드, 도구가 없는 실행기 안내 순서다.
3. 마지막: 사용 통계와 ADR 0022.
4. 각 단계마다 관련 백엔드 테스트, `ruff`, 프런트엔드 `type-check`·`lint`·`test:run`, 관련 E2E를 실행한다.
5. 실행기 도구는 가짜 CLI로 승인·거부·시간 초과·동시 호출을 확인한다. 실제 Claude Code 실시간 경로로 example.com을 한 번 확인하며, 이때 사용자 계정 사용량을 쓴다.

## 조사 근거

- **실행기:**
  - `backend/pipeline/runtime/cli.py`: `_claude` 인수, 실시간 `ClaudeContinuation`, `ClaudeQuestion.parse`의 `can_use_tool` 처리, Codex 턴 루프의 서버 요청 거부
  - `backend/app/services/protected_runtime/cli.py`: `_RUN_SECONDS = 120`, `anext` 주위의 `timeout_at`
  - `backend/pipeline/privacy/document.py`: 금고 `ttl=180`
- **브라우저:** `backend/app/services/monitoring/browser.py`, `read-page.mjs`, `chrome-client.mjs`, `backend/app/services/web_reading.py`, `backend/app/services/protected_runtime/doctor.py`
- **통계:**
  - `frontend/src/components/marketing/cookie-banner.tsx`: 분석 토글 기본 켜짐, 데스크톱에서 숨김
  - `desktop/main.cjs`: 앱 주소 밖 요청 취소
  - `desktop/runtime.cjs`: 백엔드 stderr 폐기
