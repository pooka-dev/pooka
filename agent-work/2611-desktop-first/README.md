# pooka 로컬 전용 데스크톱 에픽

- **상태** `progress`
- **계획일** 2026-11-25
- **첫 배포 대상** macOS Apple Silicon 단일 사용자

[v1 데스크톱·백엔드 진행 체크포인트](v1-checkpoints.md)에서 확인된 구현, 검증 근거와 다음 작업을 확인한다.

[데스크톱 실행·출고 계획](../../plans/desktop-delivery/README.md)에서 병렬 작업, 설치본의 대표 업무와 OS별 검증 순서를 확인한다.

[PL-001 Mac 일반 공개 역산 계획](../../plans/001-macos-release/README.md)에서 이 에픽의 구현 작업이 파일 보호·AI 입출력·예약 복구·Mac 출고의 어느 검증에 쓰이는지 확인한다.

## 제품 목표

사용자가 기기에서 자료를 읽고, 선택한 모델이나 에이전트로 검토한 뒤 같은 채팅방에서 출처가 있는 Office 파일을 확정한다. 문서와 반복 웹 업무의 실행·저장은 사용자 기기에서 관리한다. [제품 목표와 대표 업무](../../docs/product-plan.md#제품-목표)

## 배경

현재 저장소에는 로컬 Next.js·FastAPI 채팅, SQLite, A2UI 결과물 카드, OfficeCLI·kordoc·Archify 연동이 있다. `.hwp`와 `.hwpx` 첨부는 백엔드에서 Markdown으로 추출해 모델에 전달하며 사용자가 원본을 다운로드할 수 있다. 별도 로컬 명령으로 Archify를 MCP에 연결할 수 있다. Electron 설치본, 채팅의 실행기, 저장 한도와 예약 수집은 방 작업 화면에 연결되어 있다. 기능별 검증 내역과 보류 사항은 아래 태스크에 기록한다. [현재 동작](../../docs/specs/README.md) · [첨부파일 처리](../../docs/file-processing.md#hancom-attachments) · [로컬 Archify MCP](../../docs/integration.md#local-cli-agents)

## 사용자 흐름

1. 실행 환경 점검(Runtime Doctor)이 Claude Code·Codex CLI와 ego-lite의 설치·연결 상태를 표시한다. 앱에 포함된 OfficeCLI·kordoc·Archify·ego-browser 스킬은 필요한 도구가 준비됐을 때 활성화한다. 외부 프로그램이 필요한 경우 공식 설치 링크를 안내한다.
2. 사용자는 `문서 검토`, `웹 조사` 같은 작업 유형별로 실행기와 모델의 순서를 저장한다. 이번 작업에서 직접 고른 실행기는 저장된 순서보다 우선한다. 앱은 필요한 도구와 보호 모드 조건을 충족하는지 확인하고 최종 선택과 이유를 표시한다.
3. HWP/HWPX를 첨부하면 로컬 kordoc이 본문과 표를 추출한다. 기본 경로는 모델 없이 사용자가 근거를 보고 값을 입력한다. 사용자가 연결한 로컬 모델은 원문을 기기 안에서 처리한다. 외부 실행을 허용한 작업은 선택된 문맥을 기기에서 검사·가명처리한 뒤 전송한다. [ADR 0005](../../docs/adr/0005-model-free-defaults.md) 보호 모드에서는 격리와 실제 전송을 검증한 CLI를 사용한다.
4. 승인 작업은 원본에서 새 XLSX 사본을 만들고 지정한 셀 값만 교체한다. 일반 Office 편집과 미리보기는 OfficeCLI가 담당한다. 외부 응답의 토큰은 앱이 기기에서 복원한다. 사용자는 결과 카드에서 변경 내용과 출처를 확인하고 초안을 확정한다. 대표 파일 카드에 확정본 하나를 표시하고, 이전 초안·확정본은 버전 기록에서 열거나 복원할 수 있다.
5. 반복 조사할 때는 페이지 목록에서 출처를 골라 채팅방에 저장하고, 확인할 항목과 실행 주기를 설정한다. 같은 방에서 다음 실행과 로그인 대기 상태, 변경 내용을 확인한다.

## 실행 구조

[Unified IR·Excel JSON Patch 계약](progress/261125_016_document-contracts.md) · [여섯 계층의 책임, FE·BE 계약과 평가](agent-pipeline.md) · [Archify 전체 파이프라인](../../.archify/architecture-agent-pipeline-20261125-142704/agent-pipeline.html)

```mermaid
flowchart LR
  U[Electron 채팅 · 원문·변경안 검토]
  subgraph P[루프백 FastAPI와 로컬 데이터]
    I[L1 수집·추출] --> E[L2 정규화·엔티티 연결]
    E --> G[L3 개인정보 전송 검사]
    G <-->|작업별 토큰 대응표| V[(RAM 금고)]
    G -->|실행 정책과 문맥| R[L4 실행기 조정]
    R <-->|보호 문서 선택| M[로컬 LLM]
    R --> D[L5 검증·복원·로컬 초안]
    D -->|초안 저장 · 승인 후 확정| S[L6 SQLite·확정본·피드백]
    S -.->|승인한 별칭과 보호 설정| E
  end
  U <-->|로컬 상태와 사용자 결정| P
  R <-->|허용된 가명 문맥과 변경안| X[외부 모델 또는 검증된 CLI]
```

### 데스크톱

- Electron 메인이 번들된 Next.js `standalone`과 FastAPI의 시작·종료 및 준비 상태를 관리한다. 앱과 서버는 루프백에서만 연결하고, 런타임 포트·세션 인증·허용 출처를 실행 시점에 정한다. 외부 페이지는 앱의 파일 접근·IPC 권한과 분리된 브라우저 세션에서 연다.
- 설치본은 Next.js `standalone` 서버를 쓴다. 정적 내보내기는 쓰지 않는다(2026-11-26 결정). 채팅은 assistant-ui와 AG-UI, 문서 검토는 A2UI, 화면 부품은 shadcn/ui와 [pooka 디자인 시스템](../../plans/design-system/README.md)을 쓴다. [로컬 실행](done/261125_001_electron-local-runtime.md) · [채팅·문서 검토](progress/261125_013_agent-pipeline-frontend.md)
- 앱이 보관하는 데이터는 SQLite와 로컬 파일에 저장한다. 대화·설정·페이지 목록·예약·실행 기록과 파일의 위치·크기·버전 관계는 SQLite에서 관리한다. 원본 첨부·초안·확정본·웹 스냅샷·미리보기는 앱 데이터 폴더에 파일로 보관한다. [015 로컬 실행과 SQLite 기반](done/261125_015_local-only-runtime.md)
- 사용자가 앱 데이터 폴더에 허용할 용량을 설정하고 항목별 사용량을 확인한다. 한도를 넘기거나 디스크 공간이 부족하면 새 데이터 저장을 멈추고 정리를 안내한다. 원본, 확정본과 이력은 사용자 선택에 따라 정리한다. [002 데스크톱 저장 및 용량 한도](progress/261125_002_sqlite-desktop-storage.md)
- 앱 세션 인증에 쓰는 값은 실행마다 교체한다. 보호 모드의 토큰 대응표는 작업 세션 메모리에 둔다.
- 첫 배포본은 macOS Apple Silicon에서 코드 서명과 공증, 클린 설치와 버전 업데이트를 검증한다. 번들에는 앱 구동에 필요한 Python·Node와 문서 런타임을 포함한다. 로컬 모델 실행기는 사용자가 선택해 연결할 수 있다.

### 실행기와 스킬

- 일반 채팅은 FastAPI에서 Claude Code 또는 Codex를 실행한다. 채팅 설정에서 실행기와 노력 수준을 고른다. 응답·취소·오류를 같은 방에 표시한다. [구독형 CLI 정책](../../docs/specs/protected-runtime.md)
- 실행기와 모델을 별도로 표시한다. 선택한 실행기가 모델 지정을 지원할 때만 모델을 고를 수 있다. 작업 요청 전에는 사용자가 정한 우선순위와 해당 작업에서 승인한 전송 범위에 따라 다음 후보를 검토한다. 요청을 보낸 뒤에는 실행기·모델·세션을 고정하고 오류를 표시한다.
- 스킬은 앱이 관리하는 지시 파일이다. 현재 앱의 OfficeCLI·Archify 스킬을 재사용하고 HWP/HWPX 추출과 ego-lite 읽기·로그인 인계를 추가한다. 외부 CLI에는 어댑터를 통해 필요한 스킬 지시와 작업에 허용된 도구만 연결한다. 받은 파일, 추출본, 로컬 복원 결과의 접근 범위는 역할에 맞춰 분리한다. [008 기본 스킬과 문서 작업](progress/261125_008_bundled-skills-and-office-workflow.md)
- 첫 연결 도구는 Archify다. 로컬 stdio MCP에서 기존 렌더러와 기본 스킬을 제공하고 결과를 지정한 폴더에 저장한다. CLI 실행 이벤트와 세션 보기는 022에서 다룬다. [009 로컬 Archify](done/261125_009_local-archify-mcp.md)

### 모델과 개인정보

- 일반 채팅은 구독형 CLI를 기본으로 실행한다. 기기 내 모델은 보호 문서 작업에서 별도 연결한다.
- 로컬 LLM을 실행하기 어려운 Windows PC는 루프백 FastAPI에 경량 PII 게이트웨이를 두는 경로를 검증한다. 문서 구조·규칙·사전과 CPU NER로 기기에서 검사하고, 사용자가 허용한 외부 추론 결과를 로컬에서 복원한다. [경량 게이트웨이 설계와 성능 목표](lightweight-pii-gateway.md)
- 보호 모드는 기기 내 탐지 결과를 `[P1#a7]` 같은 실행별 토큰으로 치환한다([ADR 0004](../../docs/adr/0004-outbound-privacy-boundary.md)). 작업 안에서 동일성이 확인된 대상에 토큰을 재사용하고, 모델이 응답에서 토큰을 보존하도록 지시한다. 현재 로컬 모델 연결은 범용 답변 생성과 분리된 개인정보 탐지용이다. [보호 실행 금고와 토큰](../../backend/app/services/protected_runtime/privacy.py) · [규칙 탐지](../../backend/app/services/pii/rules.py)
- 클라우드 추론을 선택한 보호 모드에서는 입력·첨부·대화 이력·도구 결과를 전송 직전에 검사한다. 필수 탐지기가 응답하지 않거나 결과가 잘못되면 전송을 중단한다. 제품에서는 탐지한 개인정보에 대한 가명처리로 안내하고, 한글 자료에서 누락과 오탐을 평가한다.
- 모델 응답에서 현재 금고에 등록된 토큰만 로컬 화면과 허용된 문서 생성에 복원한다. 외부 검색어와 브라우저에서 읽은 본문·스크린샷은 각 전송 경계에서 검사한다. 최종 복원 후 작업이 완료되거나 취소·실패·만료되면 금고를 정리한다. 앱에 저장된 원본과 산출물은 별도의 파일 보존 정책을 따른다. [도구 인자 복원](../../backend/app/agents/pii_capability.py)
- Presidio는 한국어 개인정보 탐지 후보로 비교한다. 순번 토큰, 로컬 금고, 토큰 일치 복원은 기존 구현을 활용한다. 암호화 금고로 작업을 재개하는 방식은 재개 요구가 확인되면 별도 결정으로 검토한다. [PII 태스크](progress/261125_003_local-pii-and-model-routing.md) · [Presidio 가명처리 예제](https://presidio.dataprivacystack.org/samples/python/pseudonymization/)
- 네이티브 CLI는 기기에서 실행돼도 외부 추론을 사용할 수 있다. 보호 모드 후보의 기준은 로컬 파일 격리, 세션 문맥, 도구 반환값과 실제 외부 요청 제어를 검증한 실행 방식이다. 검증 전 보호 작업은 화면에 표시된 앱 내 실행 경로에서 진행한다.

### 웹 검색과 로그인 사이트 읽기

- **공개 자료 검색**은 로컬 앱에서 시작한다. 사용자가 허용한 검색 제공자나 브라우저로 공개 자료를 찾고 제목과 원문 URL을 채팅과 문서에 남긴다. 로그인으로 열리지 않는 결과는 원문 링크를 표시하고, 로컬 브라우저에서 로그인하거나 접근 권한이 있는 자료를 첨부해 이어간다. [005 로컬 브라우저 태스크](progress/261125_005_desktop-browser.md)
- **로그인 사이트 읽기**는 기기의 브라우저에서 진행한다. 데스크톱 브라우저 기능의 우선 검증 후보는 ego-lite다. 로그인이 필요하면 작업을 멈추고 사용자에게 창과 제어권을 넘긴다. 사용자가 로그인하고 계속하기를 누르면 같은 Space의 현재 페이지를 확인하고 그 단계부터 읽기를 재개한다. 이미 별도 headless 세션에서 공개 페이지를 확인했다면 대상 URL과 작업 단계만 로컬로 넘긴다. 계정과 세션 쿠키는 로컬 브라우저에 둔다. [005 로컬 브라우저 태스크](progress/261125_005_desktop-browser.md) · [ego-lite Space 문서](https://lite.ego.app/document/en/docs/space)

### 채팅방별 웹 모니터링

- 내 페이지 목록에 이름, URL, 읽을 범위를 저장한다. 채팅방과 수동 작업에서 목록의 필요한 출처를 골라 재사용한다. 반복 작업에는 대상 페이지, 확인할 내용, 실행 주기와 시간대, 모델을 지정한다.
- 로컬 앱이 실행 중일 때 예약을 확인한다. 지정한 브라우저 프로필에서 페이지를 읽어 직전 성공한 결과와 비교하고, 변경 요약과 출처를 예약을 만든 채팅방에 남긴다. 채팅방이 닫힌 동안 완료한 실행도 나중에 조회할 수 있다. 화면에서 지난 실행, 다음 실행, 로그인 대기와 오류 상태를 확인한다.
- 변경이 없는 실행은 외부 호출 없이 `SKIPPED_NO_CHANGE`로 남긴다. 로그인 인계와 재개는 `WAITING_AUTH` 체크포인트를 쓰고, 종료·절전 중 놓친 예약은 묶어서 보여준 뒤 사용자 확인을 받는다. 작업과 스킬·실행 조건의 반복 설정은 `Task`·`Skill`·`Trigger` 정의로 관리한다. [010 예약 실행](progress/261125_010_chat-room-web-monitoring.md)
- 기본 요약은 모델 없이 바뀐 줄을 기록하는 `diff`다. 로컬 모델은 선택해 연결한다. 외부 요약 동의는 하루 동안 유효하다([ADR 0006](../../docs/adr/0006-schedule-run-boundary.md), 구현 전). 이미 로그인한 구독형 CLI를 반복 작업에 지정한 경우, 전송 경계를 검증한 연결에 한해 실행에 필요한 변경분을 로컬에서 검사·가명처리해 보낸다. 모델이 사용할 문맥은 해당 작업의 조건과 발췌 범위로 제한하고, 복원은 결과를 로컬에 저장할 때 적용한다. [010 채팅방별 웹 모니터링](progress/261125_010_chat-room-web-monitoring.md)
- 사용자는 채팅방에 쌓인 웹 변경에서 Office 수정안을 만들 수 있다. 수정안에는 원문 출처와 영향을 받는 셀이나 문단을 표시한다. 사용자가 확인한 초안을 확정본으로 반영하고, 복원은 버전 기록에서 수행한다. [008 문서 작업과 버전 관리](progress/261125_008_bundled-skills-and-office-workflow.md)

### 배포 범위

사용자 기기에 설치하는 Electron 앱을 배포한다. Next.js와 FastAPI는 기기에서 실행하고 SQLite와 로컬 파일에 저장한다. 외부 연결 범위는 사용자가 선택한 모델·CLI·검색 제공자와 읽을 웹사이트다. [로컬 전용 배포 결정](../../docs/adr/0001-local-only-runtime.md)

## 기능별 완료 기준

문서 E2E는 합성 HWP 공지 한 건과 Excel 현황표에서 시작한다. 016의 계약과 011의 평가 자료를 재사용해 기능별로 결과를 확인한다.

- 깨끗한 macOS Apple Silicon 환경에 설치하고 열 수 있다. 설치본에서 CLI 준비 상태와 노력 수준 선택, 파일 추출·미리보기·다운로드를 검증한다.
- 실제 HWP 또는 HWPX 첨부에서 한글 본문·표를 읽고, 사용자가 선택한 모델로 만든 요약을 Word로 저장한다. 앱 재시작과 업데이트 후 대화·원본·결과물에 접근할 수 있다.
- 검증한 외부 CLI에 가명 자료를 보내고 JSON 변경안을 받아 Excel 사본에 적용한다. 합성 자료에 심은 개인정보의 실제 송신 누출은 0건이며 기준 파일의 수식을 모두 보존한다. 같은 양식에서 초안 두 개를 검토하고 승인한 한 파일을 조회한다. 실패·취소 시 직전 확정본을 보존하고 이전 판을 복원한다.
- 설정한 저장 한도에 도달했을 때 새 저장을 차단하고, 기존 원본과 확정본 조회·내보내기·사용자 정리가 가능한지 확인한다.
- 실행 환경 점검에서 CLI 설치 유무와 안내를 확인한다. 지원 후보 중 한 개 이상으로 합성 자료 요청·스트리밍·후속 질문·취소와 보호 실행을 검증한다. CLI가 없는 환경에서는 앱 내 에이전트로 문서 흐름을 검증한다.
- 보호 모드에서 송신 본문 검사, 필수 탐지 실패 시 전송 차단, 로컬 토큰 복원과 완료·취소·만료 후 금고 정리를 검증한다.
- 포털 로그인 만료에서 사용자 인계·재개를 거쳐 신규 공지 변경분을 얻고 원래 채팅방의 `DRAFT_READY`까지 확인한다.
- Windows 8 GB 환경에서 Electron 트레이 상주와 자동 실행, 유휴 300 MB 이하·문서 처리 피크 700 MB 이하 목표를 실측한다. 기능과 제한을 약 15초 데모 GIF, 평가 결과, 실행 가이드에 기록하고 서드파티 고지를 설치본과 함께 제공한다.

## 작업

[Phase 1·2 모듈 E2E 보고서](phase-1-2-e2e-report.md) · [Phase 1·2 잔여 작업](phase-1-2-remaining.md)에서 이번 작업의 경로별 검증과 출고 기준을 확인한다.

| id | 제목 | 상태 |
| --- | --- | --- |
| [261125_001_electron-local-runtime](done/261125_001_electron-local-runtime.md) | Electron 로컬 실행 기반 | done |
| [261125_002_sqlite-desktop-storage](progress/261125_002_sqlite-desktop-storage.md) | 데스크톱 SQLite와 파일 저장 | progress |
| [261125_003_local-pii-and-model-routing](progress/261125_003_local-pii-and-model-routing.md) | 로컬 PII와 모델 전송 경계 | progress |
| [261125_004_macos-desktop-release](progress/261125_004_macos-desktop-release.md) | macOS 설치본과 첫 사용 검증 | progress |
| [261125_005_desktop-browser](progress/261125_005_desktop-browser.md) | 로컬 브라우저 읽기와 사용자 로그인 후 재개 | progress |
| [261125_006_hosted-mode](drop/261125_006_hosted-mode.md) | 독립 호스팅 웹 배포와 공개 검색 | drop |
| [261125_007_cli-agent-runtime](progress/261125_007_cli-agent-runtime.md) | 작업 유형별 실행기 우선순위 | progress |
| [261125_008_bundled-skills-and-office-workflow](progress/261125_008_bundled-skills-and-office-workflow.md) | 기본 스킬과 Office 문서·버전 관리 | progress |
| [261125_009_local-archify-mcp](done/261125_009_local-archify-mcp.md) | 로컬 CLI용 Archify 도구 연결 | done |
| [261125_010_chat-room-web-monitoring](progress/261125_010_chat-room-web-monitoring.md) | 채팅방별 로컬 웹 모니터링 | progress |
| [261125_011_agent-pipeline-eval](progress/261125_011_agent-pipeline-eval.md) | 에이전트 파이프라인 평가 세트와 측정 | progress |
| [261125_012_agent-pipeline-backend](drop/261125_012_agent-pipeline-backend.md) | 데스크톱 에이전트 파이프라인 백엔드 | drop |
| [261125_013_agent-pipeline-frontend](progress/261125_013_agent-pipeline-frontend.md) | 프런트엔드 에이전트 작업·문서 검토 흐름 | progress |
| [261125_014_assistant-ui-prototype](done/261125_014_assistant-ui-prototype.md) | assistant-ui 채팅 및 예약 실행 목업 | done |
| [261125_015_local-only-runtime](done/261125_015_local-only-runtime.md) | 로컬 전용 실행과 SQLite 기반 | done |
| [261125_016_document-contracts](progress/261125_016_document-contracts.md) | 공통 문서 표현과 타입이 지정된 JSON 변경안 | progress |
| [261125_017_pooka-project-name](done/261125_017_pooka-project-name.md) | 프로젝트 이름을 pooka로 변경 | done |
| [261125_018_subscription-cli-chat](done/261125_018_subscription-cli-chat.md) | 구독형 CLI 중심의 일반 채팅 | done |
| [261125_019_ui-ux-planning-workspace](done/261125_019_ui-ux-planning-workspace.md) | UI/UX 설계 작업공간 | done |
| [261125_020_current-screen-inventory](done/261125_020_current-screen-inventory.md) | 현재 화면 역기획 | done |
| [261125_021_schedule-prompt-result](drop/261125_021_schedule-prompt-result.md) | 예약시간 · 프롬프트 · 결과 | drop |
| [261125_022_agent-runtime-contract](progress/261125_022_agent-runtime-contract.md) | 교체 가능한 에이전트 런타임 계약 | progress |
| [261125_023_zero-ui-workspace](progress/261125_023_zero-ui-workspace.md) | 현재 화면에서 업무별 선택과 반복 입력 줄이기 | progress |
| [261125_024_design-system](progress/261125_024_design-system.md) | pooka 디자인 시스템 적용 | progress |
| [261125_025_agent-stage-apis](progress/261125_025_agent-stage-apis.md) | 에이전트 라이브러리 병렬 개발과 단계별 API 평가 계획 | progress |
| [261125_026_product-landing](done/261125_026_product-landing.md) | pooka 랜딩과 교체 가능한 서비스 소개 | done |
| [261126_001_agent-corpus-green](done/261126_001_agent-corpus-green.md) | v1 테스트셋의 재현된 오답 수정 | done |
| [261126_002_protected-docx-output](pending/261126_002_protected-docx-output.md) | 보호 근거에 결합한 DOCX 결과 | pending |
| [261126_003_bundled-skill-packaging](progress/261126_003_bundled-skill-packaging.md) | 설치본의 기본 스킬 패키징과 도구 연결 | progress |
| [261126_004_windows-light-pii-gateway](pending/261126_004_windows-light-pii-gateway.md) | 저사양 Windows 경량 PII 경로 | pending |
| [261126_005_windows-desktop-release](pending/261126_005_windows-desktop-release.md) | Windows 설치본과 트레이 실측 | pending |
| [261126_010_cli-session-view](done/261126_010_cli-session-view.md) | 실행 중 CLI 세션 보기 | done |
| [261126_011_stage-eval-contracts](done/261126_011_stage-eval-contracts.md) | 단계 평가 앱과 공용 계약 패키지 | done |
| [261126_020_daily-summary-consent](progress/261126_020_daily-summary-consent.md) | 예약 외부 요약의 하루 단위 동의와 방문 화면 기본 보관 | progress |
| [261126_021_cli-pii-roundtrip-e2e](progress/261126_021_cli-pii-roundtrip-e2e.md) | 실제 Claude Code·Codex의 개인정보 가명처리 왕복 E2E (NAT-07) | progress |
| [261126_022_agent-chat-basics](progress/261126_022_agent-chat-basics.md) | CLI 에이전트 채팅 기본 경험(보내기 한 번, 단계별 가명 처리 표시, 가명 처리된 에이전트 요청 카드, 실행기 어댑터 · MVP Claude) | progress |
| [261126_023_file-pseudonymization](progress/261126_023_file-pseudonymization.md) | Phase 1 파일 가명 사본과 복원 · Phase 2 이미지 보호(F4) | progress |
| [261126_012_native-cli-round-trip](../manual-task/261126_012_native-cli-round-trip.md) | 로그인한 Claude Code·Codex 실제 왕복 기록 (NAT-01·NAT-06) (수동) | pending |
| [261127_001_stage-ports-and-fixtures](progress/261127_001_stage-ports-and-fixtures.md) | 공용 단계 포트와 합성 픽스처 | progress |
| [261127_002_workbook-reader-stage](progress/261127_002_workbook-reader-stage.md) | L1 Excel 읽기 독립 교체 | progress |
| [261127_003_document-source-stage](progress/261127_003_document-source-stage.md) | L1 한글·문서 추출 단계 | progress |
| [261127_004_document-entity-stage](progress/261127_004_document-entity-stage.md) | L2 문서 정규화와 엔티티 연결 | progress |
| [261127_005_document-proposal-stage](progress/261127_005_document-proposal-stage.md) | L5 응답·제안 검증과 Excel 초안 계약 | progress |
| [261127_006_document-publication-stage](progress/261127_006_document-publication-stage.md) | L6 문서 게시·승인·복구 단계 | progress |
| [261127_007_protected-workflow-integration](progress/261127_007_protected-workflow-integration.md) | 보호 문서 단계 조립과 제품 HTTP 검증 | progress |
| [261127_008_privacy-stage-integration](progress/261127_008_privacy-stage-integration.md) | L3 개인정보 보호 준비·금고 조립 | progress |
| [261127_009_local-runtime-stage-integration](progress/261127_009_local-runtime-stage-integration.md) | L4 로컬 실행기·발신 조립 | progress |
| [261127_010_browser-capture-stage](progress/261127_010_browser-capture-stage.md) | 브라우저 수집 단계 분리 | progress |
| [261127_011_web-snapshot-comparison](progress/261127_011_web-snapshot-comparison.md) | 웹 스냅샷 비교 단계 분리 | progress |
| [261127_012_schedule-worker-assembly](progress/261127_012_schedule-worker-assembly.md) | 로컬 예약 워커와 게시 경계 조립 | progress |
| [261127_013_schedule-task-registration](progress/261127_013_schedule-task-registration.md) | 채팅 예약 제안과 명시적 등록 | progress |
| [261127_014_eval-console-backend](done/261127_014_eval-console-backend.md) | 개발 평가 콘솔의 백엔드 지원 | done |
| [261127_015_image-prompt-masking](progress/261127_015_image-prompt-masking.md) | 이미지의 영구 가림과 보호 프롬프트 치환자 | progress |
| [261127_016_module-benchmarks](done/261127_016_module-benchmarks.md) | 모듈별 오픈소스 후보와 로컬 벤치마크 | done |
| [261127_017_html-report-templates](done/261127_017_html-report-templates.md) | 프로젝트 HTML 보고서와 네 가지 양식 | done |
| [261127_018_user-journey-verification](progress/261127_018_user-journey-verification.md) | Phase 1·2 사용자 흐름 실검증 | progress |
| [261127_019_desktop-checklist-cycle](progress/261127_019_desktop-checklist-cycle.md) | 데스크톱 기획 대조와 마감 체크리스트 한 사이클 | progress |
| [261127_020_phase-mocks](done/261127_020_phase-mocks.md) | Phase 1·2 독립 목업과 인계 테스트 | done |
| [261127_002_release-bundle-audit](done/261127_002_release-bundle-audit.md) | 첫 릴리즈 번들 의존성과 재배포 구성 | done |
| [261127_003_private-prerelease](done/261127_003_private-prerelease.md) | macOS 테스트용 비공개 프리릴리즈 | done |
| [261127_004_prerelease-feedback](done/261127_004_prerelease-feedback.md) | 프리릴리즈 피드백과 설치본 문서 실습 | done |
| [261127_005_macos-signing-pipeline](progress/261127_005_macos-signing-pipeline.md) | macOS 안정판 서명·공증 실행 경로 | progress |
| [261127_006_windows-package-regression](done/261127_006_windows-package-regression.md) | Windows 패키징 워크플로 회귀 복구 | done |
| [261127_007_desktop-first-use](done/261127_007_desktop-first-use.md) | 빈 채팅의 문서 작업 진입 | done |
| [261127_008_document-commit-visibility](done/261127_008_document-commit-visibility.md) | 승인 응답 직후 확정본 조회 일관성 | done |
| [261127_009_private-rc2](done/261127_009_private-rc2.md) | 첫 사용 피드백을 반영한 비공개 RC 2 | done |
| [261127_010_product-e2e-ci](progress/261127_010_product-e2e-ci.md) | 소스 CI에서 제품 작업대 재현 | progress |

2026-11-27 KST에 모듈 벤치마크(261127_016), HTML 보고서 양식(261127_017), 페이즈별 목업(261127_020)의 검증을 마쳤다.

**016 문서 계약**의 합성 픽스처와 응답 검증을 다른 작업에서 함께 사용한다. 025(012 통합)와 013은 002·003·007·008의 필요한 부분을 합성 HWP·Excel 한 쌍의 추출→가명처리→CLI→사본 패치→승인으로 연결한다. 011의 폭넓은 평가와 005·010의 웹 수집·반복은 같은 계약을 재사용한다. 001과 004의 설치 검증은 015의 SQLite 개발 실행을 사용한다.

**025 병렬 개발 계획**은 백엔드 단계 구현(012의 수용 기준을 제품 통합 관문으로 이어받음)과 011의 평가를 연결한다. 구현을 마친 평가 앱과 계약 패키지는 261126_011, 세션 보기는 261126_010에 기록했다. 공용 계약과 합성 예제에서 보호 문서, 일반 CLI, 웹 수집·비교, 예약을 병렬 구현·평가한다. 통과한 라이브러리는 조립에서 하나씩 교체하며 첫 제품 통합은 보호 문서로 검증한다.

## 첫 macOS 릴리즈 작업 순서

첫 후보는 macOS Apple Silicon용 `0.1.0`이다. 설치 직후에는 키 없이 데모와 로컬 문서 검토를 재현한다. 일반 공개 판단은 같은 서명·공증 후보에서 네 릴리즈 에픽의 통과 여부를 확인한다. [공개 역산 계획](../../plans/001-macos-release/README.md)

사용자 모델·계정과 브라우저가 필요한 기능은 [현재 지원 및 검증 범위](../../docs/known-limitations.md)를 릴리즈 노트에 연결한다. 위의 에픽 완료 기준은 기능별 검증에 계속 적용한다.

| 순서 | 담당 작업 | 통과 증거 |
| --- | --- | --- |
| 1 | [004 설치 후보](progress/261125_004_macos-desktop-release.md) · [001 로컬 런타임](done/261125_001_electron-local-runtime.md) · [015 SQLite 기반](done/261125_015_local-only-runtime.md) | 잠금 파일로 설치하고 arm64 DMG를 빌드한다. 마운트한 앱의 첫 실행, 데모 채팅, 종료와 재시작을 재현한다. |
| 2 | [008 문서 작업](progress/261125_008_bundled-skills-and-office-workflow.md) · [016 문서 계약](progress/261125_016_document-contracts.md) · [013 검토 화면](progress/261125_013_agent-pipeline-frontend.md) · [002 로컬 저장](progress/261125_002_sqlite-desktop-storage.md) | 설치본에서 HWP와 Excel을 열어 근거가 붙은 변경을 승인하고 결과를 다시 연다. 데모 DOCX를 미리 보고 내려받는다. 기준표 구조, 이전 버전과 저장 실패 동작은 계약·회귀 검사에서 확인한다. |
| 3 | [003 보호 실행](progress/261125_003_local-pii-and-model-routing.md) · [007 CLI](progress/261125_007_cli-agent-runtime.md) · [011 평가](progress/261125_011_agent-pipeline-eval.md) · [007 보호 문서 통합](progress/261127_007_protected-workflow-integration.md) | 합성 자료의 실제 송신 본문, 필수 검사 실패 시 발신 차단, 승인된 사본의 셀 값과 수식 보존을 확인한다. 재현한 CLI·계정·검체 범위를 기록한다. |
| 4 | [005 로컬 브라우저](progress/261125_005_desktop-browser.md) · [010 예약](progress/261125_010_chat-room-web-monitoring.md) | 합성 포털의 로그인 대기, 같은 세션 재개, 변경 없음과 변경분, 원래 방의 초안 도달을 확인한다. 실제 ego-lite와 테스트 대역으로 확인한 항목을 구분해 표시한다. |
| 5 | [002 릴리즈 번들 감사](done/261127_002_release-bundle-audit.md) · [009 Archify](done/261125_009_local-archify-mcp.md) | 배포 후보의 잠금 파일, 실제 번들 구성과 고지를 대조하고, 수정한 구성으로 설치본 검증을 다시 실행한다. |
| 6 | [004 공개 배포 검증](progress/261125_004_macos-desktop-release.md) | 서명·공증·Gatekeeper, 기존 데이터가 있는 다른 Mac의 재설치, 최종 DMG 해시와 릴리즈 노트를 확인한다. 공개 업로드는 검증한 산출물로 별도 진행한다. |

Windows 8 GB 메모리·트레이 실측, 독립 한국어 정확도 평가와 실제 외부 포털·계정의 지원 확대는 해당 작업에 남긴다. 기존 합성 결과와 macOS 측정치를 첫 릴리즈의 측정 범위와 함께 공개한다.

서명 환경을 준비하는 동안 검증한 macOS 설치 후보를 [비공개 RC 1](done/261127_003_private-prerelease.md)과 [첫 사용 피드백을 반영한 비공개 RC 2](done/261127_009_private-rc2.md)로 배포했다. 이후 Windows CI에서 앱 기동·Word 데모·NSIS 생성을 확인했다. [Windows 패키징 회귀](done/261127_006_windows-package-regression.md) · [소스 작업대 CI](progress/261127_010_product-e2e-ci.md)

## 통합 검증 기록

2026-11-25 기준으로 실제 Claude Code의 격리 검사를 포함한 백엔드 테스트 503개가 통과했다. 모델을 별도로 켜야 하는 테스트 1개는 전체 실행에서 건너뛰고 오프라인 Qwen 환경에서 별도로 통과했다. 프런트엔드는 단위 테스트 68개, 실제 Chromium 시나리오 4개를 통과했다. 최종 macOS DMG를 읽기 전용으로 마운트해 HWP 5 근거 → Excel 승인 → 트레이 화면 해제·복귀 → 앱 재실행 후 파일 재열기를 확인했다. [설치 검증](progress/261125_004_macos-desktop-release.md) · [메모리와 플랫폼 검증 범위](../../docs/known-limitations.md)

2026-11-26 문서 정리 후 루트의 `make test`에서 백엔드 테스트 1008개가 통과하고 9개를 건너뛰었다.

## 백로그

- **사이트에 쓰기와 제출**. 읽기 검증 후 폼 제출·업로드의 필요 범위를 결정한다. 전송 대상과 데이터를 사용자에게 보여주고 로컬에서 확인받는다.
- **이미지 공지와 픽셀 보호**. [브라우저 태스크](progress/261125_005_desktop-browser.md)에 연결해 RapidOCR의 로컬 텍스트 추출과 픽셀 마스킹을 검증한다. 전송을 허용한 마스킹 이미지에서만 외부 분석을 검토한다.
- **Windows 설치와 완전 오프라인 모드**. [Windows 설치본 태스크](pending/261126_005_windows-desktop-release.md)에서 Windows 런타임·트레이와 [경량 게이트웨이](lightweight-pii-gateway.md)의 자원 예산을 확인한다. 완전 오프라인 추론·미리보기는 모델과 자산을 로컬에 준비할 수 있는지 검증한다.
- **사내 모델 엔드포인트**. Ollama·vLLM에서 추론 경로 교체, 접근 권한, 인터넷 차단 환경의 문서 작업을 확인한다. 데이터 이동은 선택한 엔드포인트의 실제 위치를 기준으로 표시한다.
- **터미널 CLI의 선택 프록시**. 텍스트 프록시는 구현됐다([사양](../../docs/specs/protected-runtime.md#터미널용-텍스트-프록시)). CLI별 `BASE_URL` 지원, 도구·파일 경계와 직접 통신 가능성은 각각 검증한다.

## 회고

<!-- 에픽 완료 시 실제 배포와 검증에서 배운 점, 남은 사양과 후속 작업을 기록한다. -->
