---
id: "261211_P03_extension-usage-events"
date: "2026-12-11"
task: "확장 기능 사용 지표 이벤트 (ADR 0022 범위, Claude 안)"
epic: "2612-agent-extensions-claude"
type: change
status: done
owner: "Claude (claude-opus-5-5)"
inputs:
  - "plan-work/2612-agent-extensions-claude/brief.md"
decisions: ["PD-07", "PD-09", "PD-11", "PD-15", "PD-61", "PD-50", "PD-51", "PD-52", "PD-53", "PD-54", "PD-55", "PD-56"]
spec-target:
  - "docs/adr/0022-opt-in-usage-statistics.md"
  - "docs/specs/desktop-runtime.md"
review: passed (2026-12-11, rounds 3)
handoff: "261211_004_extension-usage-events"
completed-at: "2026-12-11"
links:
  - "backend/app/services/analytics.py"
  - "frontend/src/components/settings/usage-statistics.tsx"
---

# 확장 기능 사용 지표 이벤트

> Claude가 작성한 안이다. 에픽의 다른 문서와 같이 다른 에이전트 안과 비교할 수 있게 출처를 남긴다.

## 문제와 배경

- 확장 기능(스킬, 동봉 도구, 기기 안·원격 연결, 플러그인, 결과물, 권한 5단계, 대화 워크스페이스)이 들어갔지만 사용 통계는 확장 이전 이벤트 8개만 보낸다. 지금은 설치에서 확장을 실제로 쓰는지 알 수 없다. (`backend/app/services/analytics.py` `_EVENTS`, [ADR 0022](../../../docs/adr/0022-opt-in-usage-statistics.md) 이벤트 절)
- 브리프는 사용 통계를 "ADR 0022 범위 안에서 기능별 사용 여부만 센다"로 정하고 이벤트 설계를 별도 기획으로 미뤘다. ([brief.md](../brief.md) 성공 기준)
- 설정 → 확장 화면(`/settings/extensions`)은 `page_view` 경로 목록에 없어 그 주소로 열어도 세지 않는다. (`analytics.py` `_SETTINGS_PAGES`)
- 페이지 읽기(`read_web_page`)는 CLI 실행기에서만 `agent_page_read`로 센다. API 키 실행기의 페이지 읽기는 어느 이벤트로도 세지 않는다. (`backend/app/services/protected_runtime/cli.py`의 `track("agent_page_read", …)`, `backend/app/api/routes/v1/runtime.py`의 API 키 페이지 읽기 경로)
- 동의 문구는 보내는 항목을 나열한다. 이벤트를 더하면 문구와 ADR의 목록을 같이 바꿔야 한다. ADR 0022는 동의 위치를 "설정 → 실행 환경"으로 적었지만 지금 스위치는 설정 → **앱 정보와 저장 공간**에 있다. (ADR 0022 "동의 위치와 안내", `frontend/src/components/workbench/runtime-panel.tsx` `AppSettings`, `docs/specs/desktop-runtime.md` 설정 항목)

## 대상 사용자

- 사용 통계를 켠 설치(정식 패키지 빌드, ADR 0022). 개발 빌드와 `-test` 설치 파일은 대상이 아니다.
- 지표를 읽는 사람: 제품 기획·개발. 목표값은 두지 않는다(PD-07). 아래 질문에 답하는 데만 쓴다.

## 확인하려는 질문

설치 단위 질문이다. GA4의 `client_id`(통계 ID)로 이벤트를 묶어 본다. 통계 ID는 동의를 껐다 다시 켤 때마다 새로 생기므로(ADR 0022), 아래의 "설치 수"는 통계 ID 수이며 실제 설치 수보다 많을 수 있다.

| 번호 | 질문 | 답하는 이벤트와 읽는 법 | 왜 필요한가 |
| --- | --- | --- | --- |
| Q1 | 확장 종류마다 실제로 쓰는 설치가 있는가 | `extension_used`의 `kind`별 설치 수 | 브리프 성공 기준 "기능별 사용 여부" |
| Q2 | 연동은 자동 감지, 한 칸 추가, 플러그인 가져오기 중 어디서 생기는가 | `extension_added`의 `via`별 설치 수 | PD-09의 "서버는 최대 자동화"가 실제 연동을 만드는지 |
| Q3 | 네 실행기 묶음 모두에서 확장이 쓰이는가 | `extension_used`의 `engine`별 설치 수 | 브리프 성공 기준 "네 실행기 묶음에서 같은 확장" |
| Q4 | 결과물이 파일로 이어지는가, 어떤 형식인가 | `artifact_exported`의 `format`별 설치 수, `extension_used{kind: artifact}` 설치 중 내보낸 설치 비율 | 결과 검토·확정 흐름, React 결과물(P04) 내보내기 형식 판단 |
| Q5 | 기본 권한 단계를 바꾸는 설치가 있는가, 어느 단계로 바꾸는가 | `scope: default`인 `permission_level_set`의 `level`별 설치 수. `scope: chat`은 대화별로 따로 본다. 이벤트가 없는 설치는 "바꾸지 않았거나 새 항목 동의 전에 바꿈"으로 보고 단계를 추정하지 않는다 | 기본값 3단계가 맞는지 |
| Q6 | 대화 워크스페이스로 사용자 폴더를 고르는가 | `workspace_folder_chosen{target: chat_custom}`이 있는 설치 수 | 폴더 전환·공유 폴더 기능을 계속 다듬을지 |

`/settings/extensions` `page_view`는 질문에 답하려는 것이 아니라 기존 `page_view` 규칙(모든 설정 경로를 템플릿으로 셈)에서 빠진 경로를 채우는 것이다.

## 범위

포함:

- 새 이벤트 5개와 `page_view` 경로 하나 추가, 동의 문구와 ADR 0022 갱신(PD-55)
- 이미 동의한 설치에 보이는 늘어난 항목 알림(PD-50, PD-54)
- 모든 새 이벤트는 백엔드가 만들고, 값은 정해진 목록에서만 고른다(ADR 0022 규칙)

비범위:

- 확장·연결·플러그인·스킬·서버의 이름, 명령, 주소, 호스트, 폴더 경로, 파일 이름 — 어떤 형태로도 보내지 않는다
- 연동 개수와 동기화 폴더 여부(PD-53), 호출 횟수나 시간 같은 양 지표(PD-52), 승인 카드 응답(PD-51)
- 앱 화면(브라우저)에서 직접 보내는 전송, 새 외부 전송 대상
- 기존 `agent_page_read`를 API 키 실행기로 넓히는 일(이번에는 `extension_used{kind: browser}`로 사용 여부만 센다)
- 결과물 게시 이벤트(게시는 PD-61로 제외). React 결과물은 별도 이벤트 없이 `extension_used{kind: artifact}`와 `artifact_exported{format: html|jsx}`로 센다(P04)

## 이벤트 표

모든 이벤트에는 기존처럼 `session_id`와 `engagement_time_msec`가 붙는다. 값이 목록에 없으면 이벤트를 버린다(`_valid`).

**새 항목 동의 기록.** 동의 기록(`analytics.json`)에 동의 문구 버전을 둔다. 지금 동의 기록에는 버전이 없으므로 버전 1로 본다. 업데이트 뒤 사용 통계를 켜면 갱신된 문구를 보고 동의한 것이므로 버전 2로 기록한다. 버전 1 설치는 늘어난 항목 알림을 닫거나 **설정 열기**를 누를 때 버전 2로 바뀐다(PD-50, PD-54). 새 이벤트 5개는 동의 상태가 허용이고 버전이 2인 설치에서만 만든다. 기존 이벤트 8개는 버전과 관계없이 보낸다.

**한 실행에 한 번.** 새 이벤트 가운데 `extension_used`, `extension_added`, `artifact_exported`, `workspace_folder_chosen`은 앱 실행 한 번에 같은 속성 조합을 처음 한 번만 보낸다(PD-52를 같은 이유로 적용, PD-53). 전송 큐에 넣은 조합만 메모리에 기록하고, 사용 통계를 끄면 이 기록도 비운다. 큐가 가득 차거나 전송에 실패해 잃은 이벤트는 그 실행에서 다시 보내지 않는다(통계는 참고용, ADR 0022). `permission_level_set`은 설정 상태를 나타내므로 바꿀 때마다 보낸다.

| 이벤트 | 질문 | 발생 조건 | 속성과 허용 값 | 개인정보 |
| --- | --- | --- | --- | --- |
| `extension_added` | Q2 | 사용자 조작이 연동됨 목록에 새 항목을 만들었을 때. 앱 실행 한 번에 `kind`·`via` 조합마다 처음 한 번 | `kind`: `skill`, `local_connector`, `remote_connector`, `plugin` · `via`: `discovered`, `single_box`, `plugin_import` | 없음 |
| `extension_used` | Q1, Q3 | 확장 도구가 실제로 실행됐을 때(거절·차단·읽기 전용 거부는 제외). 앱 실행 한 번에 `kind`·`engine` 조합마다 처음 한 번(PD-52) | `kind`: `skill`, `bundled_tool`, `browser`, `local_connector`, `remote_connector`, `artifact` · `engine`: `claude`, `codex`, `agy`, `anthropic`, `openai`, `google` | 없음 |
| `artifact_exported` | Q4 | 결과물 내보내기 요청이 `downloads/`에 파일을 썼을 때(덮어쓴 경우 포함). 앱 실행 한 번에 `format`마다 처음 한 번 | `format`: `md`, `html`, `mmd`, `svg`, `docx`, `xlsx`, `pptx`, `txt`, `jsx` | 없음 |
| `permission_level_set` | Q5 | 사용자가 기본 권한 단계(설정) 또는 대화 권한 단계(작성란)를 이전과 다른 값으로 저장했을 때. 비교 대상은 `default`는 저장돼 있던 기본 단계, `chat`은 그 대화에 적용되던 단계(기본값을 물려받은 경우 그 기본값). 아직 방이 없는 새 대화 작성란에서 고른 단계는 방이 생겨 대화 설정이 저장될 때 기본 단계와 비교한다 | `level`: `1`~`5` · `scope`: `default`, `chat` | 없음 |
| `workspace_folder_chosen` | Q6 | 사용자가 대화 워크스페이스를 바꾸거나 기본 워크스페이스 위치를 바꾼 것이 저장됐을 때. 앱 실행 한 번에 `target`마다 처음 한 번 | `target`: `chat_default`(대화 워크스페이스를 기본 워크스페이스로 되돌림), `chat_custom`(대화 워크스페이스로 사용자 폴더를 고름), `default_root`(설정에서 기본 워크스페이스 위치를 바꿈) | 없음. 경로와 동기화 여부는 보내지 않는다 |
| `page_view` [변경] | - | 기존 규칙 그대로, 경로 목록에 `/settings/extensions` 추가 | `page`: 기존 템플릿 + `/settings/extensions` | 없음 |

`extension_added`의 `kind`·`via`:

- 자동 감지의 **모두 연동**·항목 연동은 `via: discovered`, 한 칸 추가는 `via: single_box`
- 플러그인은 어느 경로로 들어오든 플러그인 하나를 `kind: plugin` 한 건으로 세고, 그 안에서 함께 생긴 스킬·연결은 따로 세지 않는다. 자동 감지가 찾은 플러그인은 `{kind: plugin, via: discovered}`
- 플러그인 가져오기(ZIP, `.mcpb`, 폴더 선택)는 `{kind: plugin, via: plugin_import}`
- Git 주소 가져오기(PD-15)는 지금 코드에 경로가 없다. 그 경로를 만드는 작업에서 `via`를 정하고 ADR 0022 목록에 더한다
- 플러그인이 아닌 단독 `SKILL.md` 폴더나 스킬 ZIP을 가져오면 `{kind: skill, via: plugin_import}`

`extension_used`의 `kind`:

- `skill`: `load_skill`로 스킬 본문을 불러옴(동봉·가져온 스킬 모두)
- `bundled_tool`: `workspace_*`, `office_files`, `kordoc_extract`, `show_ui`
- `browser`: `read_web_page`(모든 실행기). CLI 실행기의 기존 `agent_page_read`는 그대로 둔다
- `local_connector` / `remote_connector`: 기기 안(stdio)·원격(HTTP) 연결 호출
- `artifact`: `create_artifact`

## 사용자 흐름

1. 사용자가 사용 통계를 켠다(기존 흐름: 설정 → 앱 정보와 저장 공간의 **사용 통계** 스위치, 또는 시작 가이드 마지막 단계의 선택 체크박스).
2. 업데이트 전에 이미 켜 둔 설치(동의 기록 버전 1)는 업데이트 뒤 앱 화면을 열면 늘어난 항목 알림을 본다. 닫거나 **설정 열기**를 누르면 버전 2로 기록하고 그때부터 새 이벤트를 보낸다(PD-50, PD-54). 업데이트 뒤 켠 설치는 처음부터 버전 2라 알림 없이 바로 보낸다.
3. 확장을 연동하거나 쓰거나 결과물을 내보내면, 백엔드가 위 표의 이벤트를 큐에 넣고 기존 전송 큐가 20개씩 묶어 보낸다.
4. 사용 통계를 끄면 대기 중인 이벤트를 버린다(기존 동작).

## 수용 기준

### 요구사항: 확장 연동 이벤트 [추가]
시스템은 사용자 조작이 연동됨 목록에 새 항목을 만들면 앱 실행 한 번에 `kind`·`via` 조합마다 처음 한 번 `extension_added`를 보내야 한다. 이름·명령·주소·경로와 개수는 보내지 않는다. (PD-53)

#### 시나리오: 자동 감지에서 모두 연동
- 조건: 사용 통계가 켜져 있고 새 항목 동의 기록(버전 2)이 있다. 발견됨에 스킬 30개와 기기 안 연결 8개가 있고 그중 연결 2개는 실패한다
- 행동: **모두 연동**을 누른다
- 결과: `{kind: skill, via: discovered}`와 `{kind: local_connector, via: discovered}`가 한 번씩 나간다

#### 시나리오: 한 칸 추가로 원격 연결
- 조건: 사용 통계가 켜져 있고 새 항목 동의 기록(버전 2)이 있다
- 행동: 한 칸에 원격 MCP 주소를 붙여 **확인** → **추가**한다
- 결과: `{kind: remote_connector, via: single_box}` 한 번. 주소와 호스트는 이벤트에 없다

#### 시나리오: 플러그인 ZIP 가져오기
- 조건: 사용 통계가 켜져 있고 새 항목 동의 기록(버전 2)이 있다. ZIP 안에 스킬 3개와 연결 1개가 있다
- 행동: ZIP을 끌어다 놓고 **가져오기**를 누른다
- 결과: `{kind: plugin, via: plugin_import}` 한 번만 나간다

### 요구사항: 확장 사용 이벤트 [추가]
시스템은 확장 도구가 실행되면 앱 실행 한 번에 `kind`·`engine` 조합마다 처음 한 번 `extension_used`를 보내야 한다. 전송 큐에 넣은 조합만 기록하며, 새 항목 동의 기록(버전 2) 전에 실행된 조합은 기록하지 않는다. (PD-52, PD-54)

#### 시나리오: 같은 실행 중 여러 번 사용
- 조건: 사용 통계가 켜져 있고 새 항목 동의 기록(버전 2)이 있다. Claude Code로 대화하고, 기기 안 연결의 승인 카드는 모두 허용한다
- 행동: 기기 안 연결 도구를 세 번 호출하고, Codex로 바꿔 한 번 더 호출한다
- 결과: `{kind: local_connector, engine: claude}`와 `{kind: local_connector, engine: codex}`가 한 번씩 나간다

#### 시나리오: 승인 거절
- 조건: 사용 통계가 켜져 있고 새 항목 동의 기록(버전 2)이 있다. 권한 2단계에서 승인 카드가 뜬다
- 행동: **거절**한다
- 결과: `extension_used`는 나가지 않는다

#### 시나리오: 알림을 보기 전 사용
- 조건: 업데이트 전에 동의한 설치(버전 1)이고 알림을 아직 닫지 않았다. Claude Code로 대화한다
- 행동: 스킬을 쓴 뒤 알림을 닫고, 같은 실행에서 스킬을 한 번 더 쓴다
- 결과: 첫 사용은 아무것도 보내지 않는다. 두 번째 사용에서 `{kind: skill, engine: claude}`가 한 번 나간다

#### 시나리오: API 키 실행기의 페이지 읽기
- 조건: 사용 통계가 켜져 있고 새 항목 동의 기록(버전 2)이 있다. OpenAI API 키 실행기로 대화한다
- 행동: 실행기가 `read_web_page`로 페이지를 읽는다
- 결과: `{kind: browser, engine: openai}` 한 번. 주소는 없다

### 요구사항: 결과물 내보내기 이벤트 [추가]
시스템은 결과물 내보내기 요청이 `downloads/`에 파일을 쓰면 앱 실행 한 번에 형식마다 처음 한 번 `artifact_exported`를 보내야 한다. 덮어쓴 경우도 내보낸 것으로 본다.

#### 시나리오: Mermaid를 SVG로
- 조건: 사용 통계가 켜져 있고 새 항목 동의 기록(버전 2)이 있다
- 행동: Mermaid 결과물을 SVG로 두 번 내보내고, Markdown 결과물을 HTML로 한 번 내보낸다
- 결과: `{format: svg}`와 `{format: html}`이 한 번씩 나간다. 결과물 제목과 파일 이름은 없다

### 요구사항: 권한 단계 이벤트 [추가]
시스템은 기본 또는 대화 권한 단계가 이전과 다른 값으로 저장되면 `permission_level_set`을 보내야 한다.

#### 시나리오: 작성란에서 단계 변경
- 조건: 사용 통계가 켜져 있고 새 항목 동의 기록(버전 2)이 있다. 대화 권한이 3단계다
- 행동: 작성란 **권한**에서 2단계를 고르고, 다시 2단계를 고른다
- 결과: `{level: "2", scope: chat}`가 한 번만 나간다

### 요구사항: 워크스페이스 폴더 이벤트 [추가]
시스템은 대화 워크스페이스나 기본 워크스페이스 위치가 바뀌면 앱 실행 한 번에 `target`마다 처음 한 번 `workspace_folder_chosen`을 보내야 한다. 경로와 동기화 여부는 보내지 않는다. (PD-53)

#### 시나리오: 사용자 폴더로 전환
- 조건: 사용 통계가 켜져 있고 새 항목 동의 기록(버전 2)이 있다
- 행동: 워크스페이스 칩에서 Dropbox 안 폴더를 고르고 동기화 확인을 승인한다
- 결과: `{target: chat_custom}` 한 번

### 요구사항: 확장 설정 화면 집계 [변경]
- 현재 사양: `docs/adr/0022-opt-in-usage-statistics.md` (이벤트 절 `page_view`)

시스템은 `page_view`를 서버가 아는 경로 템플릿으로만 바꿔 보내야 한다. 템플릿은 `/chat`, `/chat/:room`, `/dashboard`, `/settings`와 설정 경로 `/settings/{runtime, browser, documents, masking, app, account, profile, appearance, notifications, slash-commands, extensions}`다. 원래 경로·쿼리·방 ID는 보내지 않는다. 채팅 위에 여는 설정은 경로가 바뀌지 않아 보내지 않고 `?settings=` 쿼리도 보내지 않는다.

#### 시나리오: 설정 → 확장 페이지
- 조건: 사용 통계가 켜져 있다
- 행동: `/ko/settings/extensions`를 연다
- 결과: `{page: /settings/extensions}` 한 번

#### 시나리오: 채팅 위에서 연 설정
- 조건: 사용 통계가 켜져 있다
- 행동: 채팅 화면에서 설정 → 확장을 연다(`?settings=extensions`)
- 결과: `page_view`가 나가지 않는다

### 요구사항: 동의 위치와 문구 [변경]
- 현재 사양: `docs/adr/0022-opt-in-usage-statistics.md` (동의 위치와 안내), `frontend/src/components/settings/usage-statistics.tsx`

시스템은 사용 통계 동의를 설정 → **앱 정보와 저장 공간**의 **사용 통계** 스위치와 시작 가이드 마지막 단계의 선택 체크박스(기본 해제)로 받아야 한다. 두 곳은 같은 안내 문구를 보인다. 문구는 보내는 항목, 보내지 않는 항목, 전송 대상(Google Analytics), Google(미국)이 접속 IP를 볼 수 있다는 점, 끄면 이후 전송을 멈추고 이 기기의 통계 ID를 지우지만 이미 보낸 데이터는 Google 정책에 따라 보관된다는 점을 적는다. 문구는 아래 그대로다(PD-56). 둘째 문단은 지금 문구를 유지한다.

- 한국어: "켜면 앱 열기, 화면 종류, 실행기 연결, 첨부·페이지 읽기·문서 확정·예약 만들기 횟수와 확장 기능 종류별 연동·사용(실행기별), 결과물 내보내기 형식, 권한 단계, 워크스페이스 폴더 종류만 Google Analytics로 보냅니다. 메시지, 파일 이름, 주소, 방 제목, 계정 정보, 확장·연결·플러그인의 이름과 주소, 폴더 경로는 보내지 않습니다."
- 영어: "When on, POOKA sends Google Analytics only app opens, screen types, runner connections, counts of attachments, page reads, document approvals and schedules created, plus which types of extensions are added and used (per runner), artifact export formats, permission levels and workspace folder types. Messages, file names, addresses, room titles, account details, extension, connector and plugin names or addresses, and folder paths are never sent."

#### 시나리오: 설정과 시작 가이드에서 문구 확인
- 조건: 정식 패키지 빌드, 이 설치의 사용 통계가 미정이다(시작 가이드 체크박스는 미정일 때만 보인다)
- 행동: 새 로컬 프로필에서 시작 가이드 마지막 단계를 보고, 설정 → 앱 정보와 저장 공간의 **사용 통계**를 본다
- 결과: 두 곳에 위 문구가 같은 언어로 보이고, 시작 가이드 체크박스는 해제된 상태다

### 요구사항: 늘어난 항목 알림 [추가]
시스템은 동의 기록이 버전 1인 설치(업데이트 전에 켠 설치)에서 앱 화면을 열면 늘어난 항목 알림을 오른쪽 아래에 보여야 한다. 알림은 저절로 사라지지 않고, **닫기**나 **설정 열기**를 누르면 동의 기록을 버전 2로 바꾼다. 그 전에는 새 이벤트 5개를 만들지 않고(대기시키지 않음), 기존 이벤트 8개는 계속 보낸다. 기록은 동의와 같은 곳에 두어 같은 설치의 다른 계정에게는 다시 보이지 않는다. (PD-50, PD-54, PD-56)

- 한국어: "사용 통계 항목이 늘었습니다. 확장 기능 종류별 연동·사용(실행기별), 결과물 내보내기 형식, 권한 단계, 워크스페이스 폴더 종류를 더 보냅니다. 이름·주소·경로는 보내지 않습니다." · **설정 열기** · **닫기**
- 영어: "Usage statistics now include more items: which types of extensions are added and used (per runner), artifact export formats, permission levels and workspace folder types. Names, addresses and paths are never sent." · **Open settings** · **Close**
- **설정 열기**는 지금 화면 위에 설정을 열고(앱의 다른 설정 바로가기와 같은 방식) 앱 정보와 저장 공간의 사용 통계 항목에 초점을 둔다. 화면 경로가 바뀌지 않으므로 `page_view`는 나가지 않는다.

#### 시나리오: 업데이트 전 동의한 설치
- 조건: 업데이트 전에 사용 통계를 켰다(버전 1)
- 행동: 업데이트 뒤 앱을 열어 한 칸 추가로 원격 연결을 하나 추가하고, 알림의 **닫기**를 누른 뒤 기기 안 연결을 하나 추가한다. 앱을 다시 연다
- 결과: 첫 실행에서 알림이 보인다. 원격 연결 추가는 아무것도 보내지 않고, 닫은 뒤의 기기 안 연결 추가는 `{kind: local_connector, via: single_box}`를 보낸다. 다시 열면 알림이 보이지 않는다

#### 시나리오: 알림을 두고 앱 종료
- 조건: 알림이 보인다
- 행동: 알림을 누르지 않고 앱을 끈 뒤 다시 연다
- 결과: 알림이 다시 보이고, 그때까지 새 이벤트는 나가지 않는다

#### 시나리오: 업데이트 뒤 처음 동의
- 조건: 사용 통계가 미정이다
- 행동: 갱신된 문구를 보고 사용 통계를 켠다
- 결과: 동의 기록이 버전 2로 저장되어 알림 없이 새 이벤트도 바로 나간다

#### 시나리오: 알림에서 설정으로 가서 끔
- 조건: 알림이 보인다
- 행동: **설정 열기**를 누르고 사용 통계를 끈다
- 결과: 이후 어떤 이벤트도 나가지 않고 통계 ID가 지워진다(기존 동작). 다시 켜면 새 문구로 동의한 것이므로 알림 없이 보낸다

## 성공 기준

- 측정 안 함: PD-07에 따라 목표값을 두지 않는다. 출시 조건은 다음과 같다.
  - "확인하려는 질문" 표의 Q1~Q6마다 적어 둔 이벤트·속성이 GA4에서 설치 수로 집계된다. 속성의 맞춤 측정기준 등록과 시험 설치 수신 확인은 사람 작업 [`manual-task/261211_M01_ga4-extension-dimensions.md`](../../manual-task/261211_M01_ga4-extension-dimensions.md)로 한다
  - 새 이벤트의 모든 속성 값이 정해진 목록 안에 있고, 이름·주소·경로·개수가 들어간 이벤트가 0건이다(백엔드 테스트로 확인)
  - 동의 문구, ADR 0022 이벤트 목록, `_EVENTS`가 같은 목록을 가리킨다

## 예외 상황

| 상황 | 기대 동작 |
| --- | --- |
| 사용 통계 미정·거부, 또는 전송 설정이 없는 빌드 | 아무 이벤트도 만들지 않고 알림도 보이지 않는다(기존 동작) |
| 동의 기록이 버전 1(알림을 닫기 전) | 기존 이벤트 8개만 보내고 새 이벤트는 만들지 않는다. 한 실행 한 번 기록도 남기지 않는다 |
| 모두 연동 중 일부 실패 | 새로 생긴 항목의 `kind`만 센다. 모두 실패하면 이벤트 없음 |
| 플러그인 가져오기에서 하위 스킬·연결 일부 실패 | 플러그인 행이 생겼으면 `{kind: plugin}` 한 건. 가져오기가 실패해 플러그인 행이 없으면 이벤트 없음 |
| 워크스페이스 폴더 선택 취소, 동기화 확인 거절, 옮기기 실패 | 워크스페이스가 바뀌지 않았으므로 이벤트 없음 |
| 이미 연동된 항목을 다시 연동 | 새 항목이 아니므로 세지 않는다 |
| 실행기를 알 수 없는 실행(데모 모델 등) | `extension_used`를 보내지 않는다 |
| 도구가 실행됐지만 오류로 끝남 | 실행은 했으므로 `extension_used`를 센다(성공 여부는 보내지 않음) |
| 앱 재시작 | 한 실행 한 번 기록은 메모리에만 두고 새 실행에서 다시 센다 |
| 같은 실행에서 사용 통계를 껐다 다시 켬 | 끌 때 한 실행 한 번 기록을 비운다. 다시 켜면 새 통계 ID와 버전 2로 시작해 처음 쓰는 조합부터 다시 보낸다 |
| 오프라인·전송 실패 | 기존 큐 규칙대로 처리하고 앱 동작에 영향이 없다 |
| 결과물 형식이 목록에 없음 | 이벤트를 버린다 |
| 한 설치에 계정이 여럿 | 동의와 버전 기록은 설치 단위다. 먼저 연 계정에서 알림을 닫으면 다른 계정에는 보이지 않는다 |
| 알림이 떠 있는 동안 설정 화면에서 사용 통계를 끔 | 알림을 닫는다. 동의 기록은 거부로 바뀐다. 다시 켜면 버전 2로 기록해 알림 없이 보낸다 |

## 근거

- PD-07 (목표값 없음), PD-09 (자동화 우선 순서), PD-11 (React 결과물은 P04에서 기획), PD-61 (게시 제외), PD-15 (플러그인 받는 곳), PD-50~56 (기존 동의 처리, 승인 응답, 사용 빈도, 개수·동기화 제외, 알림 형태, ADR 갱신 방식, 문구)
- [ADR 0022](../../../docs/adr/0022-opt-in-usage-statistics.md): 설치 단위 동의, 백엔드 전송, 정해진 목록 값, 금지 항목
- [브리프](../brief.md) 성공 기준 "기능별 사용 여부만"
- 코드: `backend/app/services/analytics.py`(`_EVENTS`, `_SETTINGS_PAGES`, `track`), `backend/app/services/tool_gateway/types.py`(`ToolKind`), `backend/app/services/artifacts/service.py`(`export_formats_for_kind`), `backend/app/api/routes/v1/extensions.py`(연동·가져오기 경로), `frontend/src/components/settings/usage-statistics.tsx`(동의 문구), `frontend/src/components/workbench/runtime-panel.tsx`(`AppSettings`), `frontend/src/components/workbench/desktop-setup-guide.tsx`(시작 가이드 체크박스)

## 사양 반영 대상

- `docs/adr/0022-opt-in-usage-statistics.md`: 이벤트 목록(새 5개, `page_view` 경로), 동의 위치(앱 정보와 저장 공간), 동의 문구 버전과 늘어난 항목 알림, 한 실행 한 번 규칙, 알림 기록용 API (PD-55)
- `docs/specs/desktop-runtime.md`: 설정 → 앱 정보와 저장 공간의 사용 통계 설명에 늘어난 항목 알림 동작을 적는다

## 미정 항목

- 없음 (PD-50~56 확정, 2026-12-11)

## 체크포인트

- [x] CP-01 관련 결정 기록, 확정 정책, inputs를 읽고 근거 목록을 만든다
  - 근거: PD-07·09·11·16, ADR 0022, brief.md 성공 기준, analytics.py `_EVENTS`·`_SETTINGS_PAGES`, usage-statistics.tsx·runtime-panel.tsx·desktop-setup-guide.tsx, 확장·결과물·권한·워크스페이스 경로 코드
- [x] CP-02 문제, 대상 사용자, 범위를 근거와 함께 작성한다
  - 근거: 위 문제와 배경, 확인하려는 질문 Q1~Q6(답하는 이벤트·읽는 법 포함), 범위·비범위
- [x] CP-03 사용자 흐름, 수용 기준, 예외 상황을 작성한다
  - 근거: 이벤트 표, 요구사항 8개와 시나리오, 예외 14건
- [x] CP-04 미정 항목을 결정 기록에 등록하고 사람에게 확인한다
  - 근거: PD-50(기존 동의 유지 + 한 번 알림), PD-51(승인 응답 세지 않음), PD-52(실행당 종류·실행기별 1회), PD-53(개수·동기화 제외), PD-54(닫을 때까지 유지하는 알림), PD-55(ADR 0022 본문 갱신), PD-56(문구 확정) 사용자 확정 2026-12-11
- [x] CP-05 spec-review 독립 검토를 통과한다
  - 근거: 새 컨텍스트 검토 3회. 1회차 수정 필요(major 4·minor 5), 2회차 수정 필요(major 1·minor 7), 3회차 통과(minor 6 반영)

## 변경 기록

- 2026-12-11 전체: 초안 작성 (요청: 사용자 "Phase 4 백로그 기획 진행", 작성: Claude)
- 2026-12-11 범위·흐름·수용 기준·예외: PD-50~52 반영, 늘어난 항목 알림 요구사항 추가 (요청: 사용자 결정)
- 2026-12-11 spec-review 1회차(수정 필요) 반영:
  - 수용(major) 플러그인 가져오기 세는 법: 플러그인 1건 `{kind: plugin, via: plugin_import}`, 하위 항목 제외, ZIP·.mcpb·폴더 같은 `via`, 단독 스킬은 `kind: skill`. 시나리오 추가 (AI 판단)
  - 수용(major) `count`·`synced` 제거 (요청: 사용자 결정 PD-53)
  - 수용(major) 동의 [변경] 요구사항 전체 재작성: 위치(앱 정보와 저장 공간, 시작 가이드 기본 해제), 전송 대상, 철회 안내, 한국어·영어 원문, 시작 가이드 시나리오 (요청: 사용자 결정 PD-55·56)
  - 수용(major) 알림 형태·위치·기록 시점·설치 단위·기록 전 이벤트 버림 (요청: 사용자 결정 PD-54)
  - 수용(minor) 문구에 실행기별·연동 반영, 영어 알림에 added 반영 (PD-56)
  - 수용(minor) API 키 실행기 페이지 읽기: `extension_used{kind: browser}` 추가 (AI 판단)
  - 수용(minor) 중복 방지 기록은 실제로 보낸 조합만, 알림 전·동의 전은 기록하지 않음. 시나리오 추가 (AI 판단)
  - 수용(minor) 질문 표에 답하는 이벤트·읽는 법 추가, Q5 기본값 해석, `/settings/extensions`는 질문과 분리해 기존 규칙의 빈 경로로 설명, 채팅 위 설정 시나리오 추가 (AI 판단)
  - 수용(minor) 덮어쓴 내보내기도 셈, 모든 시나리오 조건에 동의·알림 기록 명시 (AI 판단)
  - 확인 필요 반영: 사양 반영 대상 절 추가(ADR 0022, desktop-runtime.md)

- 2026-12-11 spec-review 2회차(수정 필요) 반영:
  - 수용(major) 업데이트 전·뒤 동의 구분: 동의 기록에 문구 버전(1·2)을 두고 새 이벤트는 버전 2에서만 만든다고 정의, 흐름·알림·예외·시나리오를 같은 말로 맞춤 (AI 판단, PD-50·54 구체화)
  - 수용(minor) 시작 가이드 시나리오 조건에 "사용 통계 미정" (AI 판단)
  - 수용(minor) 플러그인은 어느 경로든 한 건, 자동 감지 `discovered`, Git 주소 `single_box` (AI 판단, PD-15)
  - 수용(minor) 예외 추가: 플러그인 하위 항목 일부 실패, 폴더 선택 취소·동기화 거절·옮기기 실패, 같은 실행에서 껐다 켬 (AI 판단)
  - 수용(minor) Q5 읽는 법: `scope` 분리, 이벤트 없는 설치는 추정하지 않음, "이전 값" 비교 대상 정의 (AI 판단)
  - 수용(minor) 양 지표 제거: `extension_added`·`artifact_exported`·`workspace_folder_chosen`도 한 실행에 같은 조합 한 번(PD-52·53과 같은 이유). `permission_level_set`은 설정 상태라 바꿀 때마다 (AI 판단)
  - 수용(minor) 시나리오 결과 구체화(연동 행동 추가, `engine: claude`) (AI 판단)
  - 확인 필요 반영: GA4 맞춤 측정기준 등록·수신 확인을 사람 작업 M01로, **설정 열기**는 화면 위 설정(page_view 없음)으로 정함 (AI 판단)

- 2026-12-11 spec-review 3회차(통과, minor 6) 반영: Git 주소 `via` 규칙 삭제(코드 경로 없음, PD-15 근거 추가), 한 실행 한 번 기록은 큐에 넣은 조합 기준·잃은 이벤트는 재전송 없음, "설치 수"는 통계 ID 수로 정정, `target` 값 정의, 시나리오에 승인 조건, 새 대화의 대화 권한 비교 시점, CP-03 예외 수 정정 (AI 판단)

- 2026-12-11 이벤트 표: `artifact_exported.format`에 `jsx` 추가 (P04 React 결과물 JSX 내보내기, PD-65. 개발 작업 004에도 반영)
- 2026-12-11 비범위·Q4·근거: 게시(PD-16) 언급을 PD-61(게시 제외)로 정리, React 결과물은 기존 이벤트로 센다고 명시 (최종 일관성 검토 반영, AI 판단)

## 재개 메모

- 완료(2026-12-11): plan-analyze 높음 0·중간 0·낮음 1(PD-50에 PD-54 세부 연결 제안), 개발 작업 `agent-work/2612-agent-extensions/261211_004_extension-usage-events.md`(pending)로 넘김. 사람 작업 `manual-task/261211_M01_ga4-extension-dimensions.md`는 구현 뒤 진행
