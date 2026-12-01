# 에이전트 브라우저 도구와 동의 기반 사용 통계

2026-12-02 · 계획 · 기준 커밋 `a8d216d`(v0.1.2) · 작업 브랜치 `doooss/tracking-and-browser`

사용자 요청은 세 가지다.

1. v0.1.2를 만들고 로컬에서 확인할 수 있게 한다.
2. 쿠키 동의와 연결한 GA 트래킹을 도입하되 앱 안 사용도 고려한다.
3. Claude Code에서 ego lite(ego-browser)가 인식되지 않는다.

## 1. v0.1.2 릴리스와 로컬 확인

**현재 상태**

- **Production Release 실패:** 릴리스 GitHub App이 `pooka-dev/pooka`에 설치되어 있지 않다(`GET /repos/pooka-dev/pooka/installation` → 404). 그래서 최근 실행 세 번이 토큰 단계에서 실패했다.
- **v0.1.1:** 실패 직후 같은 단계를 사용자 계정으로 실행해 만들었다.
- **v0.1.2:** 같은 방식으로 만들었다.
  - 기반은 `v0.1.2-canary.2`(`a8d216d`)이다.
  - `chore(release): v0.1.2` 커밋을 만들고 태그를 달아 main에 fast-forward했다.
  - Release를 게시했다. 사용자 토큰이라 `release: published` 이벤트가 발생했다.
  - 그 이벤트로 **Attach desktop installers**가 자동 시작되었다.

**남은 일**

1. 설치 파일 첨부가 끝나면 다음을 차례로 한다.
   1. `SHA256SUMS-test`를 대조한다.
   2. macOS DMG를 내려받아 `/Applications`에 설치한다. 기존 앱은 덮기 전에 백업한다.
   3. README 절차대로 첫 실행을 확인한다.
2. 지난 태그를 수동으로 빌드하면 develop의 스모크 테스트가 그 태그의 앱을 검사한다. v0.1.1 실행이 이 불일치로 실패했다(`desktop/smoke.cjs:953`). 릴리스 태그를 빌드할 때는 태그 안의 테스트를 쓰도록 `desktop-package.yml`에 `harness` 입력을 추가한다.
3. 릴리스 App 설치는 조직 관리자가 해야 한다. 설치하면 **Production Release**가 원래대로 동작한다. [데스크톱 릴리스](../desktop-release.md)

## 2. 에이전트 브라우저 도구

### 문제

사용자의 Claude Code에는 ego-browser 스킬이 설치되어 있다(`~/.claude/skills/ego-browser`). 하지만 POOKA는 일반 채팅 실행기를 다음 조건으로 실행한다([ADR 0002](../adr/0002-subscription-cli-chat.md), [ADR 0004](../adr/0004-outbound-privacy-boundary.md)).

- **Claude Code:** `--setting-sources ""`, `--tools ""`, 빈 MCP 설정, `--disable-slash-commands`.
- **Codex:** `shell_tool`과 MCP를 끈다.

그래서 사용자 스킬·셸·네트워크가 없다. "ego browser로 확인해줘"라고 해도 실행기는 브라우저를 알지 못한다. [ADR 0018](../adr/0018-chat-attachments-and-page-reads.md)의 **페이지 읽기**는 사용자가 직접 고른 주소만 첨부한다. 대화 중에 에이전트가 필요한 페이지를 스스로 확인할 수는 없다.

ego-browser 런타임은 정상이다. ego-browser 0.6.4.23에서 `profiles`·`taskSpace`·`takeOverTaskSpace`·`listTaskSpaces`가 모두 있다.

### 선택지

1. 사용자 스킬과 셸을 연다. 실행기가 `ego-browser`를 직접 실행하고, 가명처리하지 않은 메일·업무 화면이 그대로 모델로 간다. 보안 규칙과 충돌한다.
2. 지금처럼 **페이지 읽기**만 둔다. 에이전트는 계속 브라우저를 쓰지 못한다.
3. **POOKA가 소유한 `read_web_page` 도구 하나만 실행기에 준다.** 도구 호출은 POOKA가 받는다. 그 뒤의 과정은 다음과 같다.
   - 사용자 승인을 거친다.
   - 사용자가 고른 브라우저(ego lite 또는 Chrome 업무 프로필)로 페이지를 읽는다.
   - 같은 실행의 금고와 NER로 가명처리한 텍스트만 도구 결과로 돌려준다.

### 결정(제안)

3번. 새 ADR 0021로 [ADR 0002](../adr/0002-subscription-cli-chat.md)의 "도구 없음"에 이 예외를 기록한다.

**도구 전달**

- **Codex:** App Server의 `thread/start` `dynamicTools`로 `read_web_page(url)`를 등록한다. `item/tool/call` 요청에는 POOKA가 응답한다.
- **Claude Code:** 실시간 입력 경로(`--input-format stream-json`)에서 `--mcp-config`에 `{"type":"sdk","name":"pooka"}`를 준다. `mcp_message` 제어 요청에는 POOKA가 응답한다.
  - `--tools`에는 `mcp__pooka__read_web_page`만 더한다.
  - 실시간 입력을 쓰지 않는 조합에서는 도구를 주지 않는다. 그 경우 지금처럼 **페이지 읽기**를 쓴다.

**호출 흐름**

1. 모델이 `read_web_page({url})`를 호출한다.
2. POOKA가 주소의 가명 토큰을 기기 안에서 원래 값으로 되돌린다. 이어서 [웹 읽기 주소 검사](../../backend/app/services/web_reading.py)를 적용한다. 공개 http(s)만 허용하고 내부망·이 기기 주소는 거부한다.
3. 채팅에 승인 카드를 띄운다. 예: "Claude Code가 이 페이지를 읽으려 합니다 · `mail.google.com/mail/u/0/`".
   - 선택지는 **읽기 허용**과 **거부**다.
   - 5분 안에 답이 없으면 거부로 처리한다.
   - 같은 실행에서 같은 호스트를 다시 읽을 때는 **이 대화에서 이 사이트 허용**을 고를 수 있다.
4. 허용하면 `WebReadingService`로 한 번 읽는다. 로그인 화면이면 "로그인 필요"를 돌려주고, 카드에 **브라우저에서 로그인한 뒤 다시 읽기**를 둔다.
5. 결과는 앞 32,000자를 실행 금고로 가명처리한 텍스트다. 실행기에 이것만 보낸다. 원문은 방의 CLI 기록에 기기 안에서만 남는다.

**제한**

- 실행 하나에 최대 5회 읽는다.
- 한 번에 하나만 읽는다.
- 쿠키·세션·파일 경로·스크린샷은 실행기로 보내지 않는다.
- 셸·다른 MCP·사용자 스킬은 계속 끈다.

### 사용자 흐름과 수용 기준

1. Claude Code 방에서 "ego browser로 오늘 메일에서 참가 확정 행사 알려줘"를 보낸다.
2. 실행 활동에 `페이지 읽기 승인 대기` 카드가 나타나고 포커스는 작성란에 남는다. 카드의 **읽기 허용**은 키보드로 도달할 수 있다.
3. **읽기 허용**을 누르면 카드가 `읽는 중 → 읽음(글자 수)`로 바뀌고, 모델 응답이 이어진다.
4. **거부**하면 모델은 "사용자가 읽기를 거부"를 받고 대안을 안내한다.
5. 로그인 페이지면 `로그인 필요`를 보인다. 브라우저 창에서 로그인한 뒤 같은 카드의 **다시 읽기**로 재시도한다.
6. 전송 내용 확인 패널에는 도구 결과로 보낸 가명처리본이 보인다.

## 3. 동의 기반 사용 통계

### 현재 상태

- **앱 쿠키 배너:** `frontend/src/components/marketing/cookie-banner.tsx`에 있다. `localStorage["cookie.consent"]`에 `essential/analytics/functional`을 저장한다. 데스크톱(Electron)과 공개 홈(`/`)에서는 의도적으로 숨긴다. 분석 동의를 읽는 코드는 없다.
- **분석 코드:** 앱 어디에도 없다.
  - Next CSP가 외부 스크립트와 전송을 막는다(`frontend/next.config.ts`).
  - Electron은 앱 주소 밖의 요청을 모두 취소한다(`desktop/main.cjs` `webRequest`).
  - ADR 0001과 AGENTS.md는 데이터를 기기에 두라고 한다.
- **랜딩(`pooka-landing`):** GTM과 Consent Mode v2가 있다(`packages/tracking`). 동의 배너 UI만 없다. 이 저장소는 이번 브랜치 범위 밖이며 후속으로 남긴다.

### 결정(제안)

GA 스크립트를 앱 화면에 넣지 않는다. **백엔드가 GA4 Measurement Protocol로 허용된 이벤트만 보낸다.** 새 ADR 0022에 기록한다.

**왜 백엔드인가**

- 외부 스크립트가 인증 토큰이 있는 앱 화면에서 실행되지 않는다. Electron과 CSP의 경계도 그대로 유지된다.
- 보낼 수 있는 이벤트와 값을 백엔드 스키마 한 곳에서 고정한다. 메시지·파일명·주소·방 제목은 보낼 수 없다.

**동의와 식별자**

- 동의는 사용자 설정 `analytics_consent`(`granted` | `denied` | 미정)에 둔다. 기본은 미정이며 미정이면 보내지 않는다.
- 동의할 때 기기 안에서 무작위 `analytics_id`(UUID)를 만들고, 철회하면 지운다. 계정 ID·이메일은 보내지 않는다.

**동의 위치**

- **데스크톱:** 시작 가이드 2단계에 선택 체크박스 **사용 통계 보내기(선택)**를 둔다. 기본 해제다. 설정 → 계정에도 **사용 통계** 스위치를 둔다.
- **웹:** 쿠키 배너의 분석 선택을 같은 설정에 저장한다. 로그인 전에는 `localStorage`에 두고 로그인 후 반영한다.

**이벤트 허용 목록**

| 이벤트 | 값 |
| --- | --- |
| `app_open` | `app_version`, `platform`(`desktop`/`web`) |
| `page_view` | 경로 템플릿(`/chat`, `/settings/runtime` 등). ID는 `:id`로 바꾼다. |
| `runner_connected` | `engine` |
| `attachment_added` | `kind`(`file`/`page`), `count` |
| `agent_page_read` | `result`(`allowed`/`denied`/`login`/`error`) |
| `document_approved` | 없음 |
| `schedule_created` | `kind` |

**설정과 확인**

- 설정은 `ANALYTICS_MEASUREMENT_ID`와 `ANALYTICS_API_SECRET`이다. 없으면 전송과 동의 UI를 모두 끈다.
- 디버그 확인은 `ANALYTICS_DEBUG=true`로 `/debug/mp/collect`에 보내 검증 응답을 받는다.
- 전송은 백그라운드 큐로 하며 실패해도 앱 동작에 영향을 주지 않는다. 최대 20개씩 묶어 보낸다.

**사람이 할 일**

GA4 속성을 만든다. 데이터 스트림의 측정 ID와 Measurement Protocol API secret을 발급해 빌드 환경에 넣는다.

### 수용 기준

1. 동의하지 않은 상태에서 앱을 쓰면 외부 요청이 0건이다. 백엔드 테스트로 확인한다.
2. 동의하면 `app_open`과 `page_view`가 허용된 필드만으로 전송된다. 허용 목록 밖의 이벤트·필드는 거부한다.
3. 철회하면 큐를 비우고 `analytics_id`를 지운다. 이후 전송은 0건이다.
4. 설정이 없는 빌드에는 동의 UI가 보이지 않는다.

## 4. 브라우저 안정화

[조사 결과](#조사-근거) 실패 원인이 기록되지 않아 증상을 진단할 수 없다. 다음 순서로 고친다.

1. **진단**
   - `POOKA_RESULT`에 `reason`(단계)을 더한다.
   - stderr 끝 2KB를 백엔드 로그에 남긴다. 화면에는 보내지 않는다.
   - 상태를 세분화한다: `NODE_MISSING`, `SPACE_GONE`, `TIMEOUT`.
2. **시간 제한**
   - Python의 50초 안에서 하위 스크립트에 남은 마감을 넘긴다.
   - Chrome 클라이언트가 호스트 시작(12초)을 기다리도록 맞춘다.
   - ego `goto`에 제한을 둔다.
   - 종료할 때는 프로세스 그룹 전체를 끝낸다.
3. **점검(doctor)**
   - ego lite는 PATH 확인 대신 `ego-browser --version`과 `profiles()`를 실제로 실행해 "앱 실행 필요/프로필 없음"을 구분한다.
   - Chrome은 실행 파일과 `playwright-core` 위치를 함께 확인한다.
4. 읽기 시점과 로그인 감지 개선(내용 안정 대기, 대상 영역 안 감지)은 2번 도구가 생긴 뒤 실제 실패 기록으로 범위를 정한다.

## 작업 순서와 검증

1. CI `harness` 입력 → 브라우저 진단·시간 제한·점검(4) → 에이전트 도구(2) → 사용 통계(3) 순서로 작업한다. 문서·ADR·테스트를 같이 갱신한다.
2. 각 단계마다 다음을 실행하고 PR 본문 `## Verification`에 기록한다.
   - 백엔드: `uv run --directory backend pytest` 관련 파일, `ruff`
   - 프런트엔드: `npm run type-check`·`lint`·`test:run`
   - 관련 E2E
3. 실행기 도구는 앱을 실제로 실행해 확인한다. 가짜 CLI로 승인·거부·로그인 필요를 확인한다. 실제 Claude Code·Codex로 한 번씩 확인하며, 이때는 사용자 계정 사용량을 쓴다.

## 미정과 확인 방법

- **Claude 실시간 입력:** 현재 Claude Code 2.1.332 macOS arm64에서만 실시간 입력을 켠다. 다른 조합은 2단계 도구를 받지 못한다. 확장은 해당 버전에서 제어 프로토콜을 검증한 뒤 정한다.
- **GA 자격 정보:** GA4 측정 ID와 API secret은 사용자가 발급해야 한다. 발급 전에는 디버그 엔드포인트와 테스트 더블로만 확인한다.
- **랜딩 동의 배너:** 랜딩(`pooka-landing`)의 동의 배너는 별도 저장소 작업으로 남긴다.

## 조사 근거

- **브라우저 계층:**
  - 오류가 `BROWSER_ERROR`로 합쳐진다(`backend/app/services/monitoring/browser.py`).
  - stderr를 버린다(`browser.py:117`).
  - Chrome 호스트 시작 12초와 클라이언트 대기 10초가 어긋난다(`chrome-host.mjs:16`, `chrome-client.mjs:55-59`).
  - ego 프로필은 첫 번째로 고정되어 있다(`read-page.mjs:2`).
  - doctor는 PATH만 확인한다(`backend/app/services/protected_runtime/doctor.py`).
- **실행기 격리:** `backend/pipeline/runtime/cli.py`의 Claude 인수(`--tools`, `--setting-sources`, `--mcp-config`)와 Codex `--disable shell_tool`.
- **실행기 도구 지원:**
  - Codex App Server 0.172의 `DynamicToolSpec`과 `item/tool/call`.
  - Claude Code 2.1.332의 SDK MCP(`type:"sdk"`, `mcp_message`).
