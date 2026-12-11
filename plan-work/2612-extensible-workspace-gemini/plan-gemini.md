# POOKA 차기 버전 계획: Skills · Plugins(MCP) · Artifacts 통합 아키텍처 (Gemini Version)

- **버전 / 작성 에이전트**: `Gemini Version` (타 에이전트 비교·통합 검토용 기획 초안)
- **작성일**: 2026-12-11
- **기준 커밋**: `develop` (`5c13937`, `v0.1.3-canary.27`)
- **적용 범위**: 차기 메이저/마이너 버전 로드맵 (`v0.2` / `vNext`) — 런타임 확장성, 플러그인·MCP 게이트웨이, 스킬 표준화, 아티팩트·캔버스
- **근거 문서**: [제품 기획서](../../docs/product-plan.md) · [현재 사양](../../docs/specs/README.md) · [통합 구조](../../docs/integration.md) · [디자인 시스템](../../docs/specs/design-system.md) · [ADR 0002](../../docs/adr/0002-subscription-cli-chat.md) · [ADR 0003](../../docs/adr/0003-agent-runtime-contract.md) · [ADR 0004](../../docs/adr/0004-outbound-privacy-boundary.md) · [ADR 0016](../../docs/adr/0016-contextual-right-panel.md) · [ADR 0021](../../docs/adr/0021-agent-page-tool.md) · [ADR 0024](../../docs/adr/0024-codex-page-tool-and-browser-choice.md) · [ADR 0028](../../docs/adr/0028-api-key-chat-runners.md) · [ADR 0033](../../docs/adr/0033-runner-browser-actions.md) · [ADR 0034](../../docs/adr/0034-antigravity-page-tool.md)

---

## 1. 요약 (Executive Summary)

### 배경과 문제 정의
Orca, Claude(Desktop · Claude Code), ChatGPT(Canvas · Apps · Codex) 등 최신 AI 워크스페이스는 단순 텍스트 채팅을 넘어 **Skills(절차·도메인 지침) · Plugins/MCP(외부 도구·데이터 연결 패키지) · Artifacts/Canvas(실시간 미리보기·버전·협업 결과물 패널)**의 3축으로 수렴했다.

반면 현재 POOKA(`v0.1.3-canary.27`)에는 다음 두 가지 구조적 괴리가 존재한다.

1. **실사용 채팅 실행기의 기능 잠금**: 일반 채팅에서 쓰는 `Claude Code`, `Codex`, `Antigravity CLI`는 PII 보호와 권한 격리를 위해 `--setting-sources ""`, `--tools ""`, `--strict-mcp-config`, `--disable-slash-commands`, `--disable apps --disable plugins --disable hooks`, `mcp_servers={}`로 전면 차단되어 있다. 현재 허용된 도구는 사실상 `read_web_page`(브라우저 읽기/조작) 하나뿐이며, **API 키 실행기(`anthropic`/`openai`/`google`)는 도구 자체가 없는 텍스트 전용**이다.
2. **이미 만든 자산의 고립**: POOKA 코드베이스 안에는 이미 **12개의 번들 스킬(`backend/skills/`)**, 보안 가드가 완비된 **OfficeCLI(`backend/app/services/office/`)**, **Archify 다이어그램(`backend/app/services/diagram/`)**, **A2UI 생성형 UI(`backend/app/agents/a2ui.py`)**, 유연 그리드 기반 **우측 미리보기 패널(`FilePreviewPanel`, 내부 컴포넌트명 `Artifact`)**이 구현되어 있다. 그러나 이 자산 대부분이 개발용 데모 에이전트(`AI_MODEL=demo`, `/ws/agent`)에만 묶여 있고 실제 사용자가 쓰는 CLI·API 채팅에는 연결되어 있지 않다.

### 핵심 전략 (Gemini Version의 중심 제안)
> **CLI의 네이티브 플러그인/MCP를 그대로 열지 않는다. POOKA가 "Privacy-Aware MCP & Tool Gateway(프록시 제어 평면)"가 되어 Skills · Plugins(MCP) · Artifacts를 소유하고, 모든 실행기(Claude Code · Codex · Antigravity · API 키)에 동일한 단일 브리지로 투영한다.**

이 전략을 택해야 하는 이유는 POOKA의 제품 약속(**“Bring your agent. Own your workflow.”**)에 직결된다.

| 원칙 | CLI 네이티브 기능 단순 개방 시 문제 | POOKA 제어 평면(Gateway) 방식의 해법 |
| --- | --- | --- |
| **Privacy (ADR 0004)** | 외부 MCP 응답의 개인정보가 가명처리 없이 클라우드 모델로 직행 | 모든 MCP 출력을 `DocumentVault` + 한국어 NER로 가명처리 후 모델에 전달, 인자 복원은 명시적 승인 시에만 수행 |
| **Runtime-Agnostic (ADR 0003)** | `~/.claude` 플러그인은 Codex·Antigravity·API 키에서 동작 불가 | POOKA에 등록한 스킬·플러그인·아티팩트가 4개 실행기 패밀리 전체에서 동일하게 동작 |
| **Approval & Audit (ADR 0021/0033)** | CLI 플러그인이 셸·파일·외부 SaaS를 무음 실행할 위험 | 모든 외부/쓰기 도구 호출을 POOKA 승인 카드·위험 등급·감사 로그로 통제 |
| **Asset Reuse** | 데모 에이전트의 OfficeCLI/Archify/A2UI/Skills가 계속 사장됨 | 기존 내장 도구를 POOKA 1차 플러그인으로 즉시 래핑해 실사용 채팅에 개방 |

---

## 2. 최신 AI 워크스페이스 벤치마크와 POOKA 매핑

| 영역 | Claude (Desktop / Code) | ChatGPT / Codex CLI | Orca (ADE) | POOKA 차기 버전 목표 |
| --- | --- | --- | --- | --- |
| **Skills** | `SKILL.md` 점진적 공개(Progressive Disclosure), `/skill`, Skills over MCP | `SKILL.md` + `references/` + `scripts/`, 자동/명시 호출 | `SKILL.md` 저토큰 인덱스 + 다중 에이전트 공유 | **Agent Skills(`SKILL.md`) 표준 채택**, 번들+사용자+로컬 CLI 읽기 전용 가져오기(opt-in), 기본 `scripts=off` |
| **MCP** | `stdio` · Streamable HTTP, MCP Tasks/Elicitation, `.mcpb`/`.dxt` 확장 | `~/.codex/config.toml` `[mcp_servers.*]`, `codex mcp add`, `codex mcp-server` | 외부 MCP 집계 + `orca mcp`(자체 MCP 서버 노출) | **POOKA MCP Gateway(프록시)**로 외부 `stdio`/HTTP MCP 연결 + PII 가명처리·승인 게이트. (후속) `pooka mcp` |
| **Plugins** | `.claude-plugin/plugin.json` (Skills + MCP + Subagents + Hooks 번들) + 마켓플레이스 | `/plugins` 패키지 (Skills + App Connectors + MCP) | 워크스페이스 UI + 에이전트 기능 번들 | **`pooka-plugin.json` + Claude/Codex 플러그인 임포터**, 설치 시 권한 검토 마법사 + OS 키체인 자격증명 |
| **Artifacts / Canvas** | Claude Artifacts (HTML/React/SVG/Mermaid/문서 실시간 실행·버전·공유) | ChatGPT Canvas (문서/코드 사이드 편집, 부분 선택 수정, Diff) | 터미널과 분리된 구조화 프리뷰/리포트/브라우저 인스펙터 | **통합 Artifact & Canvas 패널** (기존 `FilePreviewPanel` + `A2UI` + `WorkbookEditor` + `Archify` + 오프라인 HTML/React/Mermaid/Markdown/Code + 버전/Diff/부분 피드백 + PII 로컬 복원) |
| **격리·오케스트레이션** | 로컬 권한 모드, 서브에이전트, 훅 | read-only/workspace-write 샌드박스, 멀티에이전트 | Git worktree 기반 병렬 워커·감독 | **Outer Loop(POOKA)** 중심 통제 유지: 방 단위 작업공간 격리, 3단계 도구 위험 등급, (후속) 멀티 실행기 비교 |

---

## 3. 현재 코드베이스 자산과 기술적 제약 (As-Is 진단)

실제 코드 감사 기준, 차기 버전 설계가 반드시 고려해야 할 현행 구현과 경계는 다음과 같다.

1. **실행기별 도구 브리지 현황**
   - **Claude Code** (`backend/pipeline/runtime/cli.py`): macOS arm64 `>=2.1.332` 실시간 경로에서 `sdkMcpServers: ["pooka"]` + `control_request`(`mcp_message`, `can_use_tool`) 보유. 단, 현재 초기화 검사에서 `set(tools) <= {"AskUserQuestion", "mcp__pooka__read_web_page"}`로 하드코딩됨.
   - **Codex CLI** (`backend/pipeline/runtime/cli.py`): `codex app-server --listen stdio://` (`>=0.172.0`)에서 `experimentalApi: true` + `dynamicTools` + `item/tool/call` 보유. 단, 실시간 추가 입력 채널이 없고 `read_web_page` 외 서버 요청은 즉시 실행 중단.
   - **Antigravity CLI** (`backend/pipeline/runtime/agy_acp.py`, `agy_mcp_relay.py`): ACP `session/new` `mcpServers` + 32바이트 시크릿 인증 로컬 TCP 릴레이(`pooka-<rand>`) 보유. 단, 현재 `_AGY_PAGE_TOOL_SPEC`은 브라우저 `actions`가 빠져 있고, `session/request_permission`을 POOKA 승인 카드(인자 상세 표시)와 연결하는 일반화 경로가 필요함. 또한 `agy 1.5.x`는 전역 `~/.agents/skills` 텍스트를 읽을 수 있는 잔여 리스크가 ADR 0034에 기록되어 있음.
   - **API 키 실행기** (`backend/app/services/protected_runtime/api_runners.py`): Electron `safeStorage`(OS 키체인/DPAPI) + 백엔드 RAM 주입 구조 완비. PydanticAI `Agent`를 이미 쓰고 있어 **도구 연결 확장성이 가장 높으나**, 현재 `doctor.py`에서 도구·실시간 입력이 비활성화됨.
2. **이미 검증된 보안 인프라 (재사용 대상)**
   - **OfficeCLI 가드** (`backend/app/services/office/guard.py`): 명령 동사·옵션 화이트리스트, 방 작업공간 경로 강제, XML 외부 엔티티/원격 리소스 차단, `flock` + 스냅샷 롤백.
   - **Archify 렌더러** (`backend/app/services/diagram/`): 스펙 150k 제한, 외부 링크·`sources` 제거, 오프라인 SVG/HTML 출력. (참고: 현재 릴리스 빌드 제외 상태 — 차기 버전 번들링 여부 결정 필요)
   - **A2UI 정책 엔진** (`backend/app/agents/a2ui.py`, `frontend/src/lib/a2ui-protocol.ts`): `openUrl`/비밀번호 입력/원격 미디어 차단, 200k 상한, `"AI가 만든 화면"` 점선 테두리 라벨링.
   - **미리보기 iframe CSP** (`backend/app/services/office/facade.py`, `frontend/next.config.ts`): `sandbox allow-scripts; default-src 'none'; connect-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'` (불투명 origin, 네트워크·쿠키·API 완전 차단).
   - **작업 그리드** (`frontend/src/components/layout/workspace-grid.tsx`): `side`/`stacked`/`focus` 반응형 전환, 패널 폭 조절·순서 드래그(`PaneGrip`), Electron 45 `moveBefore` 크래시 회피(`appendChild` + 스크롤/포커스 복원).
   - **슬래시 명령** (`backend/app/db/models/user_slash_command.py`, `frontend/src/components/chat/slash-command-palette.tsx`): SQLite 기반 사용자 정의 명령과 채팅 팔레트 UI 보유.

---

## 4. 목표 아키텍처 (To-Be Architecture)

```mermaid
flowchart TB
    subgraph UI["Electron / Next.js Workspace (ADR 0016)"]
        Composer["작성란 · /skill · 실행기 선택"]
        Approval["통합 승인 카드<br/>(도구 · 인자 · PII 복원 고지 · 위험등급)"]
        ArtifactPane["Artifact & Canvas 패널<br/>(버전 · Diff · 편집 · 오프라인 샌드박스 · A2UI · Office)"]
        Settings["설정 오버레이<br/>(Skills · Plugins/MCP · 권한 · 키체인)"]
    end

    subgraph ControlPlane["POOKA Control Plane (Loopback FastAPI)"]
        SkillReg["Skills Registry<br/>(SKILL.md 점진적 공개)"]
        PluginReg["Plugin & MCP Manager<br/>(stdio · Streamable HTTP · Importer)"]
        ArtifactSvc["Artifact Service<br/>(SQLite 버전 · Room Workspace · PII 복원/재마스킹)"]
        Gateway["POOKA Privacy-Aware Tool Gateway<br/>1) 방/실행기 정책 2) 위험등급/승인<br/>3) 인자 복원 가드 4) 출력 PII 마스킹 5) 감사 로그"]
    end

    subgraph Runners["Runner Adapters (ADR 0003 완성)"]
        Claude["Claude Code<br/>SDK MCP + can_use_tool"]
        Codex["Codex CLI<br/>App Server dynamicTools"]
        Agy["Antigravity CLI<br/>ACP MCP Relay"]
        API["API-Key Runners<br/>PydanticAI Toolset"]
    end

    subgraph Tools["Tools & External MCP Servers"]
        BuiltIn["POOKA 내장 플러그인<br/>OfficeCLI · Archify · kordoc · Browser · Artifact · A2UI"]
        ExtMCP["외부 MCP 서버 (격리 자식 프로세스 / HTTP)<br/>GitHub · Notion · Slack · DB · 사용자 MCP"]
    end

    UI <--> ControlPlane
    SkillReg --> Gateway
    PluginReg --> Gateway
    ArtifactSvc --> Gateway
    Gateway <--> Claude
    Gateway <--> Codex
    Gateway <--> Agy
    Gateway <--> API
    Gateway --> BuiltIn
    Gateway --> ExtMCP
```

---

## 5. 4대 핵심 영역 상세 설계

### 5.1. 공통 기반: POOKA Privacy-Aware Tool Gateway (ADR 0003 완성)

현재 `agent_pages.py`에 `read_web_page` 전용으로 흩어져 있는 승인·가명처리·타임아웃 로직을 **범용 도구 게이트웨이**로 승격한다.

1. **도구 네임스페이스 규칙**
   - `pooka.*`: POOKA 내장 도구 (`load_skill`, `read_web_page`, `office`, `office_files`, `diagram`, `artifact_create`, `artifact_patch`, `artifact_read`, `show_ui`, `workspace_list`, `workspace_read`).
   - `ext.<plugin_id>.<tool_name>`: 외부 MCP 서버에서 프록시된 도구 (실행기에는 네임스페이스/별칭으로 노출, 원본 서버 명령·환경변수는 실행기에 비공개).
2. **동적 화이트리스트와 Fail-Closed 검증 유지**
   - 각 실행 세션 시작 시, POOKA가 **그 방과 실행기에 허용된 도구 목록(`allowed_tool_names`)**을 계산해 어댑터에 전달한다.
   - Claude Code 초기화 프레임(`init.tools`), Codex `item/tool/call`, Antigravity ACP `tool_call`은 여전히 `set(observed) <= allowed_tool_names`를 엄격히 검증해, CLI가 멋대로 켠 네이티브 도구(Bash, Read, 외부 MCP)가 섞이면 즉시 중단한다.
3. **3단계 도구 위험 등급 및 승인 정책**
   - **Tier 0 (자동 허용 · 읽기 전용 로컬)**: `load_skill`, `office_files`, `diagram_reference`, `artifact_list`, `artifact_read`, `workspace_list`. 승인 카드 없이 즉시 실행.
   - **Tier 1 (로컬 쓰기 · 브라우저 읽기 · 아티팩트 생성)**: `artifact_create/patch`, `show_ui`, `office`, `diagram`, `read_web_page`.
     - 아티팩트·다이어그램 생성 및 방 작업공간 문서 초안 작성은 방 설정("이 방에서 자동 허용" 또는 "매번 확인") 선택 가능.
     - 단, `read_web_page` 및 브라우저 조작은 기존 ADR 0021/0033대로 호출별 승인 유지.
   - **Tier 2 (외부 네트워크 · 외부 쓰기 · 로컬 파일 시스템/셸 확장)**: 외부 MCP 서버의 모든 쓰기/전송 도구(이메일 발송, 슬랙 메시지, 이슈 생성, DB 쓰기) 및 민감 읽기 도구.
     - **매 호출마다 POOKA 승인 카드 필수** (대상 플러그인/서버, 호출 도구, 실제 전송 인자, PII 복원 여부, 예상 영향 표시).
     - `60초` 무응답 시 자동 거부 + 실행 타이머 일시 정지(기존 `read_web_page` 승인 타이머 모델 재사용).
4. **양방향 PII 경계 (POOKA 고유 차별화)**
   - **인자(모델 → 도구)**: 기본적으로 가명 토큰(`[P1#a7]`)이 포함된 인자는 **외부 MCP로 전송 차단**한다. 단, 사용자가 승인 카드에서 원문 복원을 명시적으로 확인한 경우(ADR 0033의 브라우저 입력 방식 확장) 또는 로컬 내장 도구(`office`, `diagram`, `artifact_*`)인 경우에만 해당 호출 범위에서 제한적으로 복원한다.
   - **출력(도구 → 모델)**: 모든 외부 MCP 및 로컬 읽기 도구의 반환 텍스트는 실행 금고(`DocumentVault`) + 한국어 NER를 통과해 가명처리된 뒤 모델에 전달된다(최대 길이·NER 타임아웃 제한, 실패 시 fail-closed 오류 반환).

---

### 5.2. Skills 시스템 (`SKILL.md` 표준화 + 점진적 공개)

1. **표준 포맷 (Agent Skills 호환)**
   - Claude Code · Codex · Orca · Antigravity가 공통 채택한 디렉터리 구조(`<skill-slug>/SKILL.md` + 선택적 `references/*.md`, `assets/`)를 1급 표준으로 채택한다.
   - 프론트매터 확장 필드(선택): `pooka.required_tools`, `pooka.privacy_tier`, `pooka.runners`, `pooka.category`.
2. **3계층 스킬 소스**
   - **Built-in Skills**: 기존 `backend/skills/`의 12개 스킬(`officecli-*`, `archify`, `kordoc`, `ego-browser`)을 데모 전용에서 해방시켜 모든 실행기에서 사용 가능하게 전환.
   - **POOKA User / Room Skills**: `<app_data>/skills/`에 저장. 설정 → **스킬** 화면에서 생성·편집·가져오기(ZIP/폴더)·활성화 관리. 방별로 켤 스킬 프리셋 지정 가능.
   - **로컬 CLI 스킬 가져오기 (Opt-in Mirror)**: `~/.claude/skills/`, `~/.codex/skills/`, `~/.agents/skills/`를 읽기 전용으로 스캔해 목록을 보여주고, 사용자가 선택한 스킬만 POOKA 관리 공간으로 복사(또는 동기화)한다. `scripts/`가 포함된 스킬은 **"지침만 사용됨(스크립트 비활성)"** 배지를 표시한다.
3. **점진적 공개(Progressive Disclosure)와 호출 UX**
   - 모든 실행기의 시스템/개발자 지시에는 활성화된 스킬의 **이름 + 한 줄 설명 인덱스**만 주입(스킬당 ~40~60 토큰).
   - 실행기가 작업에 맞는 스킬이 필요하면 `pooka.load_skill(name, file?)` 도구를 호출해 본문과 `references/`를 필요할 때만 읽는다.
   - 사용자는 기존 슬래시 명령 팔레트(`slash-command-palette.tsx`)에서 `/스킬이름`으로 직접 스킬을 지정할 수 있다(기존 단순 프롬프트 치환 슬래시 명령과 통합 관리, 칩 형태로 작성란에 부착).
4. **보안 제약**
   - `scripts/` 자동 실행은 **기본 영구 비활성**(`scripts=False` 유지). 스크립트 실행이 필요한 도구는 반드시 선언적 권한을 가진 **Plugin(MCP)**으로 패키징해야 한다.
   - `required_tools`가 해당 방/실행기에서 꺼져 있으면 스킬 인덱스에서도 자동으로 숨겨 모델의 헛호출을 방지한다.

---

### 5.3. Plugins & MCP 생태계 (Proxy-in-the-Middle)

1. **Plugin 번들 규격 (`pooka-plugin.json`)**
   - 단일 패키지에 **Skills + MCP Server 정의 + 권장 승인 정책(Tier) + 아이콘/설명 + 선택적 Artifact/A2UI 템플릿**을 묶는다.
   - **호환성 어댑터(Importer)**:
     - Claude Code 플러그인(`.claude-plugin/plugin.json`)
     - Codex MCP 설정(`~/.codex/config.toml`의 `[mcp_servers.*]`)
     - Claude Desktop 확장(`.mcpb` / `.dxt`) 및 표준 `mcp.json`
   - 가져오기 시 **권한 검토 마법사**를 띄워 실행 명령(`npx`, `uvx`, 바이너리), 접근 경로, 외부 도메인, 환경변수(API 키)를 사용자가 확인하고 승인해야 활성화된다.
2. **POOKA MCP Client Manager (`backend/app/services/mcp/`)**
   - **지원 전송 방식**: `stdio`(로컬 자식 프로세스) 및 `Streamable HTTP`(원격/로컬 HTTP MCP, OAuth/Bearer 헤더 지원).
   - **Skills over MCP 지원**: 연결된 MCP 서버가 제공하는 `resources` / `prompts` / skill 메타데이터를 읽어 POOKA Skill Registry에 자동 연결(단, 원격 지침 주입에 대한 프롬프트 인젝션 경고 및 출처 라벨링 적용).
   - **프로세스·자격증명 격리**:
     - `stdio` MCP 서버는 `create_subprocess_exec`(no shell), 독립 프로세스 그룹, 최소 환경변수 화이트리스트, 유휴 타임아웃/크래시 재시작 한도로 실행.
     - MCP 서버용 토큰/API 키는 Electron `safeStorage`(macOS Keychain / Windows DPAPI)에 암호화 저장하고 백엔드 RAM에서만 해당 MCP 서버로 주입(CLI 실행기 환경변수에는 절대 노출 금지).
3. **1차 내장 플러그인 (Phase 1에서 즉시 제공)**
   - `pooka-office`: 기존 `OfficeService` + `ArgumentGuard` (`docx`/`xlsx`/`pptx` 생성·편집·미리보기)
   - `pooka-diagram`: 기존 `DiagramService` (Archify 10종 다이어그램 HTML/SVG)
   - `pooka-browser`: 기존 `WebReadingService` + 브라우저 조작(ADR 0021/0024/0033/0034)
   - `pooka-hancom`: `kordoc` 기반 HWP/HWPX 구조 추출
   - `pooka-workspace`: 방 작업공간 내 첨부파일·생성파일 목록/부분 읽기/검색 (안전한 파일 도구 대체)
4. **UI 관리 화면 (설정 오버레이 확장)**
   - 설정 좌측 메뉴에 **스킬** · **플러그인 및 MCP** 항목 추가(`settings-view.tsx`).
   - 각 MCP 서버의 연결 상태(Doctor 연동), 노출 도구 목록, 도구별 승인 정책(자동 허용 / 매번 확인 / 차단), PII 복원 허용 여부(기본 꺼짐), 호출 로그를 한 화면에서 제어.

---

### 5.4. Artifacts & Interactive Canvas (우측 패널 통합 진화)

현재 POOKA의 `FilePreviewPanel`(코드 내부명 `Artifact`)과 `A2UI`, `WorkbookEditor`, `Diagram`을 **하나의 일관된 버전 관리형 Artifact 체계**로 통합한다.

1. **통합 데이터 모델 (`artifacts` & `artifact_versions`)**
   - 방(`conversation_id`)에 소속되며, 실행기(`claude`/`codex`/`agy`/`api`)를 교체해도 그대로 유지·편집된다.
   - 필드: `id`, `conversation_id`, `slug`, `title`, `kind`, `mime_type`, `current_version`, `created_by_runner`, `pii_restored` 여부, `origin` (`assistant` | `user_edit` | `approved_document`).
   - 버전 테이블: `version_no`, `content_path`(방 작업공간 파일), `summary`, `diff_from_prev`, `source_message_id`, `created_at`.
2. **지원 아티팩트 유형**

| 유형 (`kind`) | 렌더링 / 편집 방식 | 보안 경계 |
| --- | --- | --- |
| `document/markdown` | **Canvas 모드**: 렌더링 미리보기 + 직접 편집 + 문단 드래그 선택 후 `"선택 영역 수정 요청"` + 버전 Diff | 원격 이미지 차단(`markdown-content.impl.tsx` 규칙 유지) |
| `document/code` | **Canvas 모드**: 구문 강조 + 직접 편집 + 줄 범위(`[L12-L30]`) 지정 수정 요청 + Diff + 복사/저장 | 텍스트 편집 전용 (임의 코드 로컬 실행 없음) |
| `visual/svg` · `visual/mermaid` · `visual/archify` | 인터랙티브 줌/팬 뷰어 + SVG/PNG/HTML 내보내기 | `PREVIEW_CSP` sandbox iframe, 외부 링크/URL 제거 |
| `visual/html` · `visual/react` | **라이브 인터랙티브 아티팩트**: 단일 HTML 또는 React+Tailwind+Recharts+Lucide 컴포넌트 실시간 렌더링 | `sandbox="allow-scripts"` (**`allow-same-origin` 절대 금지**), `connect-src 'none'`, 외부 CDN 차단 — 로컬 번들 런타임(오프라인 ESM/UMD 번들)만 주입 |
| `office/docx` · `office/xlsx` · `office/pptx` | 기존 OfficeCLI HTML 미리보기 + `WorkbookEditor`(XLSX) + `VerifiedCellChange` 승인 흐름과 연결 | 기존 `ArgumentGuard` + `PREVIEW_CSP` + 승인본/초안 분리 유지 |
| `ui/a2ui` | 기존 A2UI (`basic`, `office_v1`, `document_review_v1`) 카드/폼을 CLI·API 실행기에도 개방 | 기존 `check_ui_policy` + `sanitizeA2uiMessages` + `"AI가 만든 화면"` 점선 테두리 |

3. **실행기 연동 방식 (Tool-First + Fallback)**
   - **기본 경로 (도구 지원 실행기 전체)**: `pooka.artifact_create(title, kind, content)`, `pooka.artifact_patch(id, edits)`, `pooka.artifact_read(id, range?)`, `pooka.show_ui(a2ui_payload)`.
     - 전체 재출력 대신 `artifact_patch`로 필요한 부분만 수정해 토큰·지연 시간 절감.
     - 생성/패치 진행 중 채팅에는 컴팩트한 **아티팩트 상태 카드**(제목, 버전 `v2`, 변경 요약, **패널에서 열기**)를 두고, 우측 Artifact 패널이 자동으로 열리거나 갱신됨.
   - **폴백 경로 (도구 미지원 구버전 CLI)**: 일반 마크다운 코드 블록/HTML 블록에 **"아티팩트로 열기"** 버튼을 제공해 원클릭 승격.
4. **Artifact 내 PII 복원 및 재마스킹 수명주기**
   - 모델이 `artifact_create`에 `[P1#a7]` 토큰을 넣어 보고서/HTML/문서를 생성하면, POOKA가 현재 실행의 `DocumentVault`로 **로컬 파일 저장 시점에 원문을 복원**하고 화면에 표시한다(방 별칭/문서 승인 정책 준수).
   - 이후 사용자가 Canvas에서 특정 문단을 선택해 후속 수정을 요청하거나 모델이 `artifact_read`를 호출하면, POOKA가 해당 내용을 **다시 `DocumentVault` + NER로 가명처리한 뒤** 모델에 전달한다.
5. **UX 및 디자인 시스템 정합성 (`design-system.md` · ADR 0016)**
   - 기존 도킹 패널(`preview`)을 **Artifact 패널**로 확장해 `side`/`stacked`/`focus` 배치, 좌측 경계 너비 조절, `PaneGrip` 순서 이동, `Escape` 포커스 복귀, Electron 45 `appendChild` 규칙을 그대로 따른다.
   - 모든 AI 생성 인터랙티브 화면/A2UI에는 기존 디자인 시스템의 **점선 테두리 + `"AI가 만든 화면"` 라벨**을 일관 적용해 앱 네이티브 UI(특히 승인 카드·설정)와 혼동되지 않게 한다.

---

## 6. 실행기별 호환성 및 선행 작업 매트릭스

| 실행기 | 브리지 프로토콜 | Skills | 내장/외부 MCP | Artifacts / A2UI | 핵심 기술 과제 |
| --- | --- | --- | --- | --- | --- |
| **Claude Code** (`>=2.1.332`) | SDK MCP (`control_request` / `mcp_message`) + `can_use_tool` | ✅ 인덱스 + `load_skill` | ✅ `pooka` SDK MCP 다중 도구 | ✅ `artifact_*` + `show_ui` | 1) `_claude` init 도구 화이트리스트를 동적 `allowed_tool_names` 기반으로 일반화<br/>2) Windows/Linux 지원 범위 확인(현재 실시간 경로 macOS arm64 한정 -> 검증 후 확대) |
| **Codex CLI** (`>=0.172.0`) | App Server `dynamicTools` + `item/tool/call` | ✅ `developerInstructions` + `load_skill` | ✅ `dynamicTools` 다중 도구 | ✅ `artifact_*` + `show_ui` | 1) `experimentalApi` 변경 추적용 계약 테스트 추가<br/>2) 다중 도구 이름 매핑 및 도구 호출 중 승인 대기 흐름 일반화 |
| **Antigravity CLI** (`agy acp`) | ACP `session/new` `mcpServers` + `agy_mcp_relay.py` | ✅ `systemPrompt.append` + `load_skill` | ✅ ACP `pooka-<rand>` 다중 도구 | ✅ `artifact_*` + `show_ui` | 1) ACP `session/request_permission` → POOKA 통합 승인 카드(인자/동작 표시) 연결 (ADR 0034의 읽기 전용 제약 해소)<br/>2) 180초 MCP 타임아웃 내 승인 대기/도구 실행 예산 관리<br/>3) `agy` 전역 `~/.agents/skills` 격리 여부 업스트림 확인 |
| **API 키 실행기** (`anthropic` / `openai` / `google`) | PydanticAI `Agent` Toolset | ✅ system instructions + `load_skill` | ✅ `PookaToolGateway` 직접 바인딩 | ✅ `artifact_*` + `show_ui` | 1) `api_runners.py`에 다중 턴 도구 루프 + 비동기 승인 대기(`asyncio.Event`) 연결<br/>2) 도구 호출 토큰 사용량을 `api_turn_usage`에 누적 기록 |

---

## 7. 단계별 실행 로드맵 (Phased Delivery Plan)

큰 변경이므로 4개 마일스톤으로 나누어 각 단계마다 **독립 출시·검증 가능**하게 구성한다.

### Phase 0: 공통 도구 게이트웨이와 런타임 계약 정립 (기반 공사)
- **목표**: `read_web_page` 전용 경로를 범용 `PookaToolGateway`로 리팩터링하고 ADR 0003 공통 이벤트/승인 계약을 완성한다.
- **주요 작업**:
  - `backend/app/services/tool_gateway/` 신설: `ToolDefinition`, `ToolPolicy`, `ApprovalCoordinator`, `PiiToolBridge`(출력 마스킹 + 승인된 인자 복원), 감사 로그.
  - 기존 `agent_pages.py`를 `PookaToolGateway` 위의 첫 번째 프로바이더(`pooka-browser`)로 이전(기존 테스트 100% 회귀 통과).
  - 4개 실행기 어댑터(`cli.py`, `agy_acp.py`, `api_runners.py`)를 동적 `allowed_tool_names` + `PookaToolGateway`에 연결.
  - `doctor.py`에 실행기별 도구 브리지 역량(`multi_tool`, `approval_card`, `live_input`) 진단 항목 추가.
- **검증 기준**: 4개 실행기 모두에서 `read_web_page` 및 합성 테스트 도구(`echo_masked`)가 동일한 승인 카드·PII 마스킹·fail-closed 검사를 통과.

### Phase 1: Skills 표준화 & POOKA 내장 플러그인 개방 (즉각적 사용자 체감 가치)
- **목표**: 데모에 갇혀 있던 POOKA 내장 도구(OfficeCLI · Archify · kordoc · 방 작업공간)와 `SKILL.md`를 실제 채팅 실행기 전체에 개방한다.
- **주요 작업**:
  - `backend/app/services/skills/` 신설: `SKILL.md` 파서(frontmatter + `references/`), 3계층 로더(번들 / `<app_data>/skills` / 로컬 CLI 읽기 전용 임포트), `pooka.load_skill` 도구.
  - 내장 플러그인 래퍼: `pooka-office`(기존 `OfficeService`/`ArgumentGuard`), `pooka-diagram`(Archify — 릴리스 번들링 재검토 포함), `pooka-workspace`(방 파일 목록/읽기).
  - 프런트엔드: 설정 → **스킬** 화면, 작성란 `/skill` 통합 팔레트, 방별 활성 스킬 토글.
- **검증 기준**: Claude Code / Codex / Antigravity / API 키 방에서 "HWP 공지 읽고 요약 보고서 docx와 아키텍처 다이어그램 만들어줘"를 PII 유출 없이 끝까지 수행.

### Phase 2: Artifacts & Interactive Canvas (결과물 경험 혁신)
- **목표**: 우측 패널을 버전 관리·직접 편집·인터랙티브 미리보기가 가능한 통합 Artifact & Canvas로 진화시킨다.
- **주요 작업**:
  - Alembic 마이그레이션: `artifacts`, `artifact_versions` 테이블 추가.
  - `backend/app/services/artifacts/` 신설: 생성/패치/버전 비교/내보내기 + `DocumentVault` 연동 PII 복원/재마스킹.
  - `pooka.artifact_create/patch/read` 및 `pooka.show_ui`(A2UI) 도구를 `PookaToolGateway`에 등록.
  - 프런트엔드: `FilePreviewPanel`을 **Artifact & Canvas 패널**로 업그레이드(버전 드롭다운, Diff 뷰, Markdown/Code 인라인 편집 및 부분 선택 피드백, 오프라인 React/Tailwind/Recharts/Mermaid 샌드박스 번들).
  - 기존 `OfficeDocument`, `Diagram`, `WorkbookEditor`를 Artifact 패널의 뷰어로 통합.
- **검증 기준**:
  - 채팅에서 생성한 인터랙티브 HTML/React 대시보드와 Markdown 보고서가 우측 패널에 즉시 렌더링되고, 네트워크 요청 0건(`connect-src 'none'`) 및 불투명 origin을 E2E로 검증.
  - 실행기를 Claude Code → Codex로 바꾼 뒤 같은 아티팩트 `v1 → v2` 부분 수정(`artifact_patch`) 및 Diff 확인 동작.

### Phase 3: 외부 MCP 서버 & Plugin 생태계 (확장성 완성)
- **목표**: 사용자가 외부 MCP 서버와 Claude/Codex 플러그인을 POOKA의 보안 경계 안에서 설치·사용할 수 있게 한다.
- **주요 작업**:
  - `backend/app/services/mcp/` 신설: MCP Python SDK 기반 멀티 클라이언트 매니저(`stdio` + `Streamable HTTP`), 자식 프로세스 샌드박스·환경변수 정제, 헬스체크·재연결, Skills over MCP 로더.
  - `backend/app/services/plugins/` 신설: `pooka-plugin.json` 매니페스트, Claude Code/Codex/`.mcpb` 임포터.
  - Electron `safeStorage` 확장(`desktop/main.cjs`): 플러그인/MCP 자격증명 키체인 저장 및 백엔드 RAM 주입.
  - 프런트엔드: 설정 → **플러그인 및 MCP** 화면, 권한 검토 마법사, Tier 2 범용 승인 카드(서버명·도구·인자·PII 복원 여부 고지).
- **검증 기준**: 외부 `stdio` 및 HTTP MCP 서버를 등록했을 때 ① 자격증명이 CLI 프로세스 환경변수에 노출되지 않고, ② MCP 응답에 포함된 합성 주민번호·전화번호가 모델 전달 전 가명처리되며, ③ 쓰기 도구 호출 시 승인 없이 실행되지 않음을 자동화 테스트로 증명.

### Phase 4: 후속 검토 후보 (vNext+1, 이번 범위 밖 명시)
- **개발자용 로컬 프로젝트 폴더 모드 (Opt-in)**: 지식 업무 방(기본, 방 작업공간 격리)과 분리된 별도 방 유형으로 로컬 Git 폴더 연결 + 명시적 비보호 경고 배너 제공.
- **Outer-Loop Hooks & 멀티 실행기 오케스트레이션 (Orca 패턴)**: 같은 방 자료에 대해 Claude Code · Codex · Antigravity에 병렬 질의·비교하거나, 예약/문서 승인 전후에 POOKA 수준 훅 실행.
- **POOKA를 로컬 MCP 서버로 노출 (`pooka mcp`)**: 기존 `archify-mcp`를 확장해 외부 IDE/Orca가 POOKA 방 자료·아티팩트를 안전하게 조회.

---

## 8. 의도적 비범위 (Non-Goals & 보안 레드라인)

차기 버전에서도 아래 경계는 **절대 양보하지 않는다**.

1. **CLI 네이티브 MCP/플러그인/셸 직접 패스스루 금지**: `--strict-mcp-config`, `mcp_servers={}`, `--disable hooks`, `--disable shell_tool` 격리를 풀지 않는다. 모든 확장은 반드시 `PookaToolGateway`를 경유한다.
2. **스킬 내 임의 스크립트 무검증 실행 금지**: `SKILL.md`는 지침과 참조 문서만 제공한다. 실행 코드가 필요하면 권한 선언이 강제되는 MCP/Plugin 경로를 사용한다.
3. **Artifact 샌드박스의 외부 네트워크/앱 API 접근 금지**: 인터랙티브 HTML/React 아티팩트는 `sandbox="allow-scripts"`(`allow-same-origin` 금지) + `connect-src 'none'`을 유지하며 외부 CDN 로딩을 허용하지 않는다.
4. **클라우드 호스팅·원격 아티팩트 퍼블리싱 제외**: ADR 0001(로컬 전용 배포)에 따라 공개 URL 공유 대신 로컬 파일 내보내기(단일 HTML/SVG/PDF/Office/ZIP)를 제공한다.
5. **무음 PII 복원 금지**: 외부 MCP 서버로 나가는 인자에 가명 토큰이 있으면 사용자의 명시적 승인 없이는 원문으로 되돌리지 않는다.

---

## 9. 신규 ADR 및 사양 갱신 계획

| 구분 | 대상 문서 | 내용 |
| --- | --- | --- |
| **신규 ADR** | `docs/adr/0035-pooka-tool-gateway-and-mcp-proxy.md` | CLI 네이티브 MCP 차단 유지 + POOKA Proxy-in-the-Middle 아키텍처, 3단계 위험 등급, 양방향 PII 경계 |
| **신규 ADR** | `docs/adr/0036-agent-skills-and-plugin-packaging.md` | `SKILL.md` 표준화, 3계층 소스, `scripts=off` 원칙, `pooka-plugin.json` 및 Claude/Codex 임포터 |
| **신규 ADR** | `docs/adr/0037-versioned-artifacts-and-offline-sandbox.md` | 통합 Artifact 버전 모델, PII 복원/재마스킹, 오프라인 React/HTML/Mermaid 샌드박스 CSP 정책 |
| **ADR 개정** | `0002`, `0003`, `0016`, `0028`, `0034` | 다중 도구 허용 범위, API 실행기 도구 지원, 우측 Artifact 패널, Antigravity 승인 카드 연결 반영 |
| **사양 갱신** | `protected-runtime.md`, `desktop-runtime.md`, `design-system.md`, `integration.md` | 신규 설정 화면, 승인 카드, 도구 게이트웨이, Artifact 패널 동작 명세 반영 |

---

## 10. 사람 결정이 필요한 핵심 미정 항목 (`PD` 후보)

타 에이전트(Claude Code, Codex 등)의 기획안과 비교한 뒤 아래 6가지를 확정하면 바로 상세 스펙(`spec-write`)과 Phase 0 착수가 가능하다.

1. **`PD-CAND-01` (차단) 외부 MCP 서버의 PII 복원 정책**
   - 선택지 A: 기본 차단, 호출별 승인 카드에서 사용자가 "원문으로 전달 허용" 체크 시에만 복원 (권장)
   - 선택지 B: 외부 MCP 인자는 어떤 경우에도 원문 복원 불허 (완전 가명만 허용)
2. **`PD-CAND-02` (차단) 인터랙티브 React/HTML 아티팩트 범위와 번들 크기**
   - 선택지 A: HTML + SVG + Mermaid + Markdown + Code + A2UI 먼저 지원(Phase 2a), React/Tailwind 오프라인 번들러(esbuild-wasm 또는 사전 번들 런타임)는 Phase 2b 분리 (권장 — 설치본 용량·보안 검증 부담 최소화)
   - 선택지 B: Phase 2부터 React+Tailwind+Recharts 라이브 실행을 기본 포함
3. **`PD-CAND-03` (차단) Archify 릴리스 빌드 포함 여부**
   - 현재 `docs/integration.md`상 Archify(22MB, Node.js 필요)는 프로덕션 릴리스 빌드에서 제외되어 있음. Phase 1에서 `pooka-diagram`을 정식 내장 플러그인으로 열 때 릴리스 번들에 포함할지, kordoc과 공유하는 Node 런타임으로 선택 설치할지 결정 필요.
4. **`PD-CAND-04` (비차단) 로컬 CLI(`~/.claude`, `~/.codex`, `~/.agents`) 스킬·MCP 자동 감지 방식**
   - 선택지 A: 설정 화면에서 사용자가 "가져오기"를 눌렀을 때만 스캔해 복사 (권장 — 투명성·예측 가능성)
   - 선택지 B: 시작 시 자동 스캔해 "발견된 스킬/MCP N개" 배지로 제안
5. **`PD-CAND-05` (비차단) Claude Code 실시간 다중 도구 경로의 플랫폼 우선순위**
   - 현재 Claude Code 실시간/도구 경로는 `macOS arm64`만 활성화. 차기 버전에서 Windows x64까지 동시 확대할지, macOS 먼저 열고 Windows는 별도 검증 후 열지 결정 필요.
6. **`PD-CAND-06` (비차단) 플러그인 배포 채널**
   - 선택지 A: vNext는 로컬 폴더/ZIP/Git URL + Claude/Codex 임포트 + 큐레이션된 공식 JSON 카탈로그(읽기 전용)로 시작 (권장)
   - 선택지 B: 외부 공개 마켓플레이스(MCP Registry 등) 직접 검색·원클릭 설치까지 포함

---

## 11. 타 에이전트 기획안과 비교 시 확인 포인트 (Gemini Version 요약)

다른 에이전트들이 작성할 기획안과 비교할 때 본 **Gemini Version**의 핵심 입장은 다음 4가지다.

1. **보안 모델**: "CLI 설정을 열어주기"가 아니라 **"POOKA가 MCP Client이자 단일 가상 MCP Server(Proxy)가 되는 구조"**를 절대 원칙으로 삼는다.
2. **실행 속도(Quick Win)**: 외부 MCP 마켓보다 먼저 **이미 코드베이스에 구현된 OfficeCLI · Archify · kordoc · `backend/skills/` · A2UI · `FilePreviewPanel`을 실사용 채팅 실행기 4종에 연결하는 것(Phase 0~1)**이 가장 빠르고 확실한 제품 가치 상승이다.
3. **실행기 형평성**: Claude Code · Codex뿐 아니라 **Antigravity CLI(ACP)**와 **API 키 실행기(PydanticAI)**까지 처음부터 동일한 `PookaToolGateway` 1급 시민으로 설계한다.
4. **아티팩트 차별화**: 단순 프리뷰가 아니라 **방 단위 버전 관리 + PII 로컬 복원/재마스킹 + 오프라인 무네트워크 샌드박스 + 실행기 교체 후 연속 편집**을 POOKA만의 강점으로 세운다.
