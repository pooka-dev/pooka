---
id: "261126_022_agent-chat-basics"
date: "2026-11-26"
task: "agent-chat-basics"
epic: "2611-desktop-first"
status: progress
started-at: 2026-11-26
related-code:
  - backend/alembic/versions/0039_room_cli_preferences.py
  - backend/app/api/routes/v1/runtime.py
  - frontend/src/components/chat/chat-controls.tsx
  - frontend/src/components/workbench/cli-thread.tsx
  - frontend/src/components/workbench/cli-session-panel.tsx
  - backend/app/services/protected_runtime/cli.py
  - backend/app/services/protected_runtime/session_view.py
spec: [docs/specs/protected-runtime.md]
adr: docs/adr/0002-subscription-cli-chat.md (2026-11-26 개정)
review: 2026-11-26 작성란·방 설정 구현 범위 독립 리뷰 2회. 전체 채팅 인터랙션 리뷰는 후속 단계에서 진행.
acceptance:
  - 동의 체크·확인 대화상자 없이 실행기를 고르고 보내기 한 번으로 전송한다
  - 이전 턴이 있으면 최근 대화를 기본으로 포함하고, 방마다 마지막 실행기·노력 수준을 이어받는다
  - 채팅 안에서 가명 처리 → 실행 명령·가명 입력 → CLI 가명 출력 → 복원 → 결과를 단계별로 보이고, 끝나면 한 줄 요약으로 접는다
  - 에이전트의 질문·선택지·입력·권한 요청을 UI 카드로 답하고, 요청과 답은 모두 가명 처리를 거친다
  - 공통 요청 모델과 실행기 어댑터로 여러 에이전트를 같은 방에서 처리한다(MVP Claude Code)
  - 권한 모드·요청 종류·추론 정도를 공급자 값 그대로 쓰고(기본 권한은 자동 모드), 실행 환경 점검에서 실행기별 지원 기능 보고서로 확인한다
  - 실행 중 추가 입력, 요청에 대한 답, pooka 중계 도구의 입력·결과를 같은 실행 금고로 가명 처리한다
  - Phase 1에서 첫 입력·후속 질문과 실행 중 추가 입력·요청 답변을 발신 전에 가로채고 가명 처리했는지 실제 전달 내용으로 검증한다
  - 긴 입력은 전송 전에 안전한 경계로 나누고 UI에서 길이·범위·조각을 확인해 선택한 부분만 전송한다
links:
  - plans/agent-chat/README.md
  - agent-work/roadmap.md
  - 261126_021_cli-pii-roundtrip-e2e
  - 261126_010_cli-session-view
---

# CLI 에이전트 채팅의 기본 경험

## 목표

일반 에이전트 앱처럼 실행기를 고르고 보내기 한 번으로 시작한다. 진행 중에는 가명 처리가 실제로 일어나는 과정을 단계별로 보여주고, 에이전트의 요청에는 화면에서 답한다. 설계: [plans/agent-chat](../../../plans/agent-chat/README.md)

## 범위

- 작성란: 동의 체크 제거, 실행기·노력 칩, 최근 대화 칩(기본 켬), 목적지 보내기 버튼, 방별 선택 유지.
- 진행 표시: 채팅 안의 단계(가명 처리 → 실행 명령·가명 입력 → CLI 가명 출력 → 복원 → 결과)와 한 줄 요약. 토큰 유형 칩. 코드·도구 호출 텍스트 접기. 세션 보기는 원문 로그로 축소.
- 에이전트 요청: 공통 요청 모델과 실행기 어댑터. MVP는 Claude Code의 원래 방식(질문 도구 `AskUserQuestion`, 권한 확인, 양방향 stream-json)이다. 대체 경로는 `pooka-request` 블록이고, 그다음이 Codex app-server 입력·권한 요청이다. 요청은 복원해 표시하고, 답은 같은 실행 금고로 가명 처리해 돌려보낸다. 답을 기다리는 동안 실행 시간 제한과 금고 만료를 멈추고 상한을 둔다.
- 백엔드: 턴별 요약 저장, 방별 마지막 선택, 세션 피드 `sent` 이벤트, 채팅 스트림 `request` 이벤트, CLI 프롬프트의 토큰 보존·유형·요청 형식 안내.
- 실행기 기능: Doctor의 지원 기능 보고서(effort 단계·기본값, 권한 모드, 요청 종류, 출처, CLI 버전, 버전 변경 비교), 실행 환경 점검 표, 개발용 `pooka runtime capabilities`. effort 3단계 고정을 없애고 실행기별 검증으로 바꾼다(설계 5절, Q7·Q9·Q11).
- 기본 권한: Claude `--permission-mode auto`, Codex 자동 검토(`--approve-for-me`에 해당하는 app-server 설정). 자동 모드가 판단하는 도구는 경계 안의 것만(설계 6절, Q7).
- 추가 요청 가명 처리: Claude 양방향 `stream-json` 사용자 메시지와 Codex `turn/steer`의 추가 입력, 요청 답, pooka 중계 도구의 인자 복원·결과 가림(설계 6절).
- 정책 개정: ADR 0002와 AGENTS.md는 2026-11-26 개정 완료. 사양은 구현 검증 뒤 갱신.
- Phase 1의 입력 호환은 첫 입력·후속 질문과 실행 중 추가 입력·요청 답변을 포함한다. 처음 보내거나 실행이 끝난 뒤 다시 보낼 때는 새 금고를 쓰고, 실행 중 추가 입력과 답변에는 해당 실행의 금고를 쓴다. 지원을 확인한 경로만 활성화한다. [입력 설계](../../../plans/agent-chat/README.md#phase-1-입력-가로채기와-긴-입력-분할)
- 붙여넣기 등 긴 원문은 로컬에 보존한다. 발신 전에 전체 입력의 보호 구간을 검사하고 토큰이나 보호 구간을 끊지 않는 조각을 만든다. UI는 원문 길이·조각 범위·미리보기와 이번 발신에서 남긴 범위를 보여준다. 사용자가 확인한 조각만 전송하며, 확인되지 않았거나 제한을 맞출 수 없는 조각은 발신하지 않는다.

## 완료 조건

- [x] 설계 Q1~Q4를 사용자와 정했다(2026-11-26).
- [x] 설계 Q7·Q9·Q11 방향을 정했다(2026-11-26): 공급자와 동일, 지원 여부는 앱이 실행기에서 읽어 확인.
- [x] ADR 0002·AGENTS.md를 개정했다(2026-11-26: 공급자 단계·모드, 기본 자동 모드, 모든 전송 가명 처리).
- [ ] Q12(자동 모드의 CLI 내장 도구)를 정하고 Codex 자동 검토의 app-server 설정 키를 확인했다.
- [ ] 구현을 검증한 뒤 보호 실행 사양을 갱신했다.
- [ ] 설계의 검증 표를 브라우저(Playwright)와 합성 transcript로 확인하고 스크린샷을 남겼다.
- [ ] 지원하는 CLI에서 첫 입력·후속 질문과 실행 중 추가 입력·요청 답변을 각각 가로챈다. 실제 전달 내용에서 원문 보호값 0건과 같은 실행의 토큰 재사용을 확인한다. 미지원 경로·만료된 실행·실패한 가명 처리의 발신은 0건이다.
- [ ] 긴 붙여넣기에서 원문 길이·범위·조각을 확인하고 선택한 범위만 보낼 수 있다. 보호 구간을 나눌 수 없거나 실행이 끝난 경우 원문과 미발신 조각을 로컬에 남기고 자동 재전송하지 않는다.
- [ ] 021 E2E 6가지 시나리오를 다시 실행해 1·3단계가 통과하고, R3 거절과 토큰 유형 오해가 줄었는지 기록했다.
- [ ] 바뀐 동작을 `docs/specs/protected-runtime.md`와 CLI 세션 보기 설계에 반영했다.

## 체크리스트

- [x] Q1~Q4 결정
- [x] Q8 결정: Claude 원래 요청 방식 사용(MVP)
- [x] Q7·Q9·Q11 방향 결정
- [ ] 지원 기능 보고서(Doctor·화면·CLI 명령·스냅샷 테스트)
- [ ] 설치된 Claude Code 2.1.332에서 질문 도구만 켜는 인자 조합과 답 반환 형식 확인(합성 질문)
- [ ] 백엔드 계약(턴 요약, 방별 선택, `sent`·`request` 이벤트, 요청 응답 API, 프롬프트 안내)과 테스트
- [ ] 작성란·단계 진행·요청 카드·원문 로그 UI와 단위 테스트
- [ ] 첫 입력과 실행 중 입력의 발신 전 경계, 긴 입력 분할·미리보기·미발신 범위의 UI를 검증한다.
- [ ] E2E·접근성 확인

## 메모

2026-11-26 사용자 검토(작성란 스크린샷)와 021 E2E 관찰에서 시작했다. 사용자 결정(2026-11-26):
1. 전송 동의를 없앤다. 실행기를 고르고 보내는 동작이 전송이다.
2. 최근 대화는 기본으로 켠다.
3. 가명 처리 과정을 채팅에서 단계별로 보여준다. 실행 명령과 가명 입력 → CLI 화면의 가명 출력 → 결과 복원 중 → 결과.
4. 에이전트의 선택지 등 요청을 모두 UI에서 처리한다.
5. 요청과 답도 가명 처리를 거쳐 넘기는 것이 기본이다.
6. 각 CLI의 원래 요청 방식과 호환되는 것이 목표다. MVP는 Claude Code로 하고, 여러 에이전트를 처리할 수 있는 구조로 만든다.
7. 권한·프로토콜·추론 정도는 각 회사 API·CLI와 같게 하고, 지원 여부를 앱에서 확인할 수 있게 한다.
8. 기존 정책(ADR 0002, AGENTS.md)을 개정한다. 기본 권한은 자동 모드다. 추가 요청이 들어갈 때의 가명 처리를 설계에 넣는다.

Codex의 자동 모드는 `--approve-for-me`(자동 검토, `workspace-write` 샌드박스)이고, 실행 중 추가 입력은 `turn/steer`로 확인했다(2026-11-26, `codex --help`와 app-server 스키마).

2026-11-26 프롬프트 발신 없이 확인한 값:
- Claude Code 2.1.332: `--effort` `low/medium/high/xhigh/max`. `--permission-mode` `acceptEdits/auto/bypassPermissions/manual/dontAsk/plan`. `--permission-prompt-tool`과 `--input-format stream-json` 지원.
- Codex `gpt-6.2-astra`: `supportedReasoningEfforts` `low/medium/high/xhigh/max/ultra`. 스키마의 `AskForApproval` `never/on-request/untrusted`, `SandboxMode` `read-only/workspace-write/danger-full-access`. 서버 요청: 명령 실행·파일 변경·권한 승인, 사용자 입력, MCP elicitation.
- pooka는 지금 두 CLI 모두 3단계만 노출한다(`CliRequest.effort`, Doctor의 `{low, medium, high}` 검사).

실행기·노력 수준이 방 재진입 때 초기화되는 문제도 함께 고친다. 현재 Codex 서버 요청은 실행을 끝낸다(`cli.py`의 “이 채팅은 도구와 권한 요청을 지원하지 않습니다”).

## 2026-11-26 작업 체크포인트

- [x] 일반 채팅의 목적지 보내기 버튼과 Enter 전송, 최근 대화 기본 포함 및 이번 전송 제외.
- [x] 방 소유자의 실행기·노력 수준을 SQLite에 저장하고, 정상 진입 경로를 통해 다시 읽는다.
- [ ] 실행기 지원 기능 보고서, 가명 처리·실행·복원 단계와 턴 요약, Claude 요청·답 카드.
- [ ] 가명 처리 왕복 실계정 검증과 820×600·200% 키보드 전 과정 검증.

2026-11-27 로드맵의 Phase 1에 입력 경로별 가로채기 검증과 긴 입력 분할을 추가했다. 기존 작성란과 방 설정의 검증 범위에는 실행 중 입력 가로채기와 긴 입력 미리보기가 포함되지 않았다. [로드맵](../../roadmap.md) · [현재 보호 실행 사양](../../../docs/specs/protected-runtime.md#채팅방의-실행기) · [v1 체크포인트](../v1-checkpoints.md#데스크톱)

검증: 프런트엔드 타입 검사와 Vitest 133개, Playwright 데스크톱 Chromium 7개·Mobile Chrome 3개 통과. Playwright에서 외부 CLI 응답은 합성하고, 방별 설정은 실제 Next.js 프록시·FastAPI·SQLite로 저장 및 재조회했다. 임시 SQLite에서 마이그레이션 0039의 적용·하향·재적용과 이전 방의 마지막 실행기 이관을 확인했다. 실제 구독 발신은 [별도 왕복 작업](261126_021_cli-pii-roundtrip-e2e.md)에 남아 있다.

리뷰에서 확인한 전송·저장 경계: 설정을 커밋한 뒤에만 성공을 응답한다. 화면에서 고른 최근 턴 상한을 요청에도 전달한다. 중지와 SQLite 저장이 경합해 저장 완료를 읽어 온 경우도 다음 턴의 최근 대화에 반영한다. 사전 점검 거절로 초안이 돌아오는 경우에는 현재 전송에서 최근 대화를 제외한 선택도 유지한다.

## 모듈 검증 체크포인트

2026-11-27 02:21 KST

- 확인한 경로. 실행 중 추가 입력과 Claude 질문 카드, 초기·중간 긴 입력의 미리보기와 한 구간 확인을 연결했다.
- 다음 수용 기준. 외부 계정 실측과 자유 답변 발신 전 미리보기가 남았다.
- [설치·브라우저·HTTP 검증 보고서](../phase-1-2-e2e-report.md)
