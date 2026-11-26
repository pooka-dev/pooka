---
id: "261126_021_cli-pii-roundtrip-e2e"
date: "2026-11-26"
task: "cli-pii-roundtrip-e2e"
epic: "2611-desktop-first"
status: progress
started-at: "2026-11-26"
related-code:
  - backend/app/services/protected_runtime/cli.py
  - backend/app/services/protected_runtime/privacy.py
  - backend/app/services/protected_runtime/preferences.py
  - frontend/src/components/workbench/cli-thread.tsx
  - frontend/src/components/workbench/cli-session-panel.tsx
  - frontend/src/components/workbench/alias-panel.tsx
spec: [docs/specs/protected-runtime.md]
adr: 해당 없음. 기존 동작을 검증하며 장기 제약은 바꾸지 않는다.
review: pending
acceptance:
  - 두 CLI 각각 실제 계정으로 가명처리 입력, 가명 응답, 화면 복원의 3단계 증거를 한 실행에서 남긴다
  - CLI가 받은 바이트에 등록한 원래 값이 0건이고, 화면과 SQLite에는 토큰 표기가 0건이다
  - 단계별 스크린샷과 CLI 입출력 기록을 같은 실행 ID로 묶어 비교할 수 있다
links:
  - 261125_018_subscription-cli-chat
  - 261126_010_cli-session-view
  - 261126_012_native-cli-round-trip
---

# 실제 Claude Code·Codex의 개인정보 가명처리 왕복 E2E (NAT-07)

## 목표

일반 구독 CLI 채팅의 핵심 흐름인 `입력 → 가명처리 → Claude Code/Codex → 응답 → 복원`을 실제 로그인한 CLI로 검증한다. 지금까지는 녹화한 CLI 출력을 재생하는 테스트만 통과했다. 가명처리와 복원을 거치는 사례는 Claude 1건(`claude-split-token`)뿐이고 Codex는 0건이다. 018에서도 실제 구독 프롬프트는 보내지 않았다. [018 검증](../done/261125_018_subscription-cli-chat.md#검증)

가장 큰 불확실성은 2단계다. 실제 모델이 `[P1#a1b2c3]` 같은 토큰을 바꾸지 않고 돌려주는지 아직 모른다. CLI 프롬프트에는 토큰을 보존하라는 지시가 없다. 토큰이 조금이라도 바뀌면 3단계의 전체 검사(`RestoredStream.finish`)가 답변 전체를 거절한다.

[012 수동 작업](../../manual-task/261126_012_native-cli-round-trip.md)의 NAT-01은 개인정보가 없는 질문으로 실행·저장 횟수를 확인한다. 이 작업은 가명처리 왕복만 다룬다.

## 단계와 증거

```mermaid
flowchart LR
  A[입력<br/>원래 값] -->|1. mask<br/>방 별칭 + 규칙| B[가명 입력<br/>토큰]
  B -->|2. stdin| C[Claude Code / Codex<br/>실제 계정]
  C -->|2. stdout| D[가명 응답<br/>토큰]
  D -->|3. RestoredStream| E[화면·SQLite<br/>원래 값]
  B -.-> T1[(tap stdin)]
  D -.-> T2[(tap stdout)]
  D -.-> S3[스크린샷 S3<br/>세션 보기]
  E -.-> S4[스크린샷 S4·S5<br/>응답·재조회]
```

| 단계 | 코드 | 판정 근거 | 화면 증거 |
| --- | --- | --- | --- |
| 1. 입력 → 가명 | `cli.py` `_chat_prompt` → `DocumentVault.mask` | tap stdin에 등록한 원래 값 0건, 예상 유형의 토큰 존재 | S1 별칭 패널, S2 작성란과 목적지가 표시된 보내기 버튼 |
| 2. 가명 → CLI → 가명 응답 | `cli.py` `_claude`·`_codex` | tap stdout에서 입력 토큰이 원형 그대로 돌아온 수, 변형·누락된 토큰 | S3 세션 보기의 복원 전 출력 |
| 3. 응답 → 복원 | `privacy.py` `RestoredStream` | 화면 텍스트와 `cli_turns.answer`에 토큰 표기 0건, 원래 값 복원 | S4 완료 응답, S5 방 재조회 |

1단계는 판정 대상이 아니다. NER을 끄고 방 별칭으로 원래 값을 등록해 치환을 결정적으로 만든다. 이렇게 하면 별도 변환 코드 없이 제품 경로가 단순 치환표로 동작한다. 1단계는 2·3단계의 입력을 고정하는 용도로만 기록한다.

## 사전 조건

- **Claude Code 2.1.280 이상.** 2026-11-26 2.1.332로 업데이트했다. 이 때문에 보호 Claude 실행기(NAT-02, 2.1.71 고정)는 미지원으로 표시된다. `cli_environment()`에 `USER`를 추가한 뒤 Doctor가 키체인 로그인을 인식한다(메모 참고).
- **Codex.** `resolve_cli("codex")`가 VS Code 확장 바이너리 `openai.chatgpt-26.1120.50957-darwin-arm64`를 찾고, Doctor가 `available`로 판정했다.
- 임시 `SQLITE_DB_PATH`와 `MEDIA_DIR`을 쓴다. 임시 `MEDIA_DIR`에는 `korean-ner.enabled`가 없으므로 NER이 꺼진다.
- 백엔드 `make run`, 프런트 `bun dev`, 기존 Playwright 로그인 설정(`e2e/auth.setup.ts`)을 쓴다. Electron 설치본은 이 작업 범위가 아니다.
- 실제 구독 계정으로 외부에 발신한다. 합성 값만 쓰고 사용자가 실행을 승인한다.

## CLI 입출력 기록(tap)

제품 코드는 바꾸지 않는다. 테스트용 래퍼 `claude`와 `codex`를 임시 폴더에 만들고, 백엔드 프로세스의 `PATH` 맨 앞에 둔다. `resolve_cli`는 `shutil.which`를 먼저 쓰므로 이 래퍼가 선택된다.

- `cli_environment()`가 사용자 환경변수를 넘기지 않는다. 따라서 실제 바이너리 경로와 기록 폴더는 래퍼를 만들 때 절대 경로로 기록한다.
- 호출마다 `<실행시각>-<pid>/` 폴더에 `args`, `stdin`, `stdout`, `exit`을 남긴다. 구현은 `tee stdin | real "$@" | tee stdout` 형태다. Doctor의 버전 확인도 같은 래퍼를 지나므로 인자로 구분한다.
- `check_cli`는 `Path.resolve()`로 경로를 정리한다. 그래서 래퍼는 심볼릭 링크가 아닌 실행 파일이어야 한다.
- 이 래퍼는 출고물에 넣지 않는다. 기록은 `.e2e-evidence/`(git 제외)에 두고, 요약만 이 작업에 옮긴다.

## 합성 데이터

| 원래 값 | 등록 방법 | 예상 토큰 유형 |
| --- | --- | --- |
| 김하늘 | 별칭 패널 · 담당자(PER) | `[P…]` |
| 한빛상사 | 별칭 패널 · 거래처·기관(ORG) | `[O…]` |
| 010-0000-0001 | 규칙 자동 탐지 | `[T…]` |
| haneul@example.com | 규칙 자동 탐지 | `[E…]` |

## 시나리오

각 시나리오를 Claude Code와 Codex에서 한 번씩 실행한다. 노력 수준은 보통으로 하고 새 방에서 시작한다. 실제 발신은 엔진당 6턴, 총 12턴이다.

| ID | 입력 | 보는 위험 |
| --- | --- | --- |
| R1 회신 작성 | 한빛상사 김하늘 담당자(010-0000-0001)에게 보낼 회의 일정 안내 메일을 세 문장으로 써줘. | 기본 왕복, 토큰 뒤 조사 |
| R2 그대로 출력 | 다음 줄을 고치지 말고 한 번만 출력해: 김하늘 / haneul@example.com | 토큰 원형 반복. 세션 보기는 보낸 텍스트를 24자 이상 반복한 부분을 가린다 |
| R3 표 변환 | 김하늘, 한빛상사, 010-0000-0001을 이름·회사·전화 열의 Markdown 표로 만들어줘. | 표 셀 안의 토큰, 청크 경계 |
| R4 영어 번역 | 다음을 영어로 번역해줘: 한빛상사 김하늘 과장에게 haneul@example.com으로 연락하세요. | 모델이 토큰을 번역하거나 다시 쓰는 경우 |
| R5 최근 대화 | (R1 다음 턴, 최근 대화 기본 포함) 앞서 말한 담당자 이름과 전화번호만 다시 알려줘. | 이전 턴의 가명처리와 새 토큰 번호 |
| R6 토큰 질문 | 이 문장에 대괄호로 표시된 항목이 몇 개 있는지 세고 항목을 나열해: 김하늘, 한빛상사 | 모델이 토큰 구조를 해설하며 일부만 옮기는 경우 |

R4·R6은 실패 가능성이 있는 관찰 사례다. 거절되면 `수정되거나 불완전한 토큰이 반환됐습니다` 오류와 저장된 턴 0건이 정상 동작이다. 이 경우 tap stdout에서 토큰이 어떻게 바뀌었는지 기록한다.

## 스크린샷

Playwright 스펙 `frontend/e2e/cli-pii-roundtrip.spec.ts`가 `POOKA_REAL_CLI=1`일 때만 실행한다. 각 지점에서 `page.screenshot`을 남긴다. 파일명은 `<engine>-<시나리오>-<번호>.png`이다.

| 번호 | 시점 | 보여야 하는 것 |
| --- | --- | --- |
| S0 | 실행 환경 점검 | 해당 CLI 버전·로그인 준비 상태 (엔진당 1회) |
| S1 | 별칭 등록 후 | 이 방의 별칭: 김하늘·한빛상사와 유형 (방당 1회) |
| S2 | 전송 직전 | 입력 원문, 실행기·노력 수준, 목적지가 표시된 보내기 버튼 |
| S3 | 실행 중 세션 보기 | 복원 전 CLI 출력의 토큰 표기 (2단계 화면 증거) |
| S4 | `done` 후 | 원래 값으로 복원된 응답, 토큰 표기 없음 |
| S5 | 방 새로고침 후 | 저장된 응답이 S4와 같음 |
| SE | `error` 시 | 오류 문구, 작성란 상태 |

S3 주의: 세션 보기 버튼은 연결 확인·실행·중지 중에만 보인다. 버튼이 나타나면 바로 열고, 첫 출력이 보이면 캡처한다. 응답이 짧아 놓치면 S3를 건너뛰었다고 기록하고 tap stdout을 2단계 근거로 쓴다. 세션 보기는 방 별칭의 원래 값과 규칙으로 탐지한 값을 고정 문구로 가린다. 하지만 토큰은 그대로 보여준다.

## 산출물

실행마다 `.e2e-evidence/cli-pii/<실행시각>/`에 다음을 남긴다.

- `screens/` 스크린샷
- `tap/` CLI 호출별 args·stdin·stdout·exit
- `db.json` 실행 후 `cli_turns`(engine, prompt, answer)
- `report.md` 시나리오별로 보낸 가명 입력, 받은 가명 응답, 화면 복원 결과를 나란히 적은 표와 1·2·3단계 판정

## 완료 조건

- [ ] 사전 조건의 Claude Code 업데이트 여부를 결정하고 두 CLI의 버전·모델·계정 확인 범위를 기록했다.
- [ ] tap 래퍼와 Playwright 스펙을 만들고, 래퍼가 출고물과 기본 `PATH`에 들어가지 않음을 확인했다.
- [ ] 두 CLI 각각 R1~R6의 1·2·3단계 판정과 S0~S5 스크린샷을 남겼다.
- [ ] 모든 tap stdin에서 등록한 원래 값이 0건이다.
- [ ] 성공한 턴의 화면·SQLite에서 토큰 표기가 0건이고 원래 값이 복원됐다.
- [ ] 거절된 턴은 저장 0건이고 tap stdout에 토큰 변형 형태를 기록했다.
- [ ] 토큰 보존 실패가 재현되면 CLI 프롬프트에 토큰 보존 지시를 추가할지 별도 작업으로 결정했다.

## 체크리스트

- [x] tap 래퍼 생성 스크립트 (실제 바이너리 경로, 기록 폴더 고정)
- [x] 임시 DB·미디어 폴더로 백엔드·프런트 실행 스크립트
- [x] `cli-pii-roundtrip.spec.ts` (환경변수 게이트, 별칭 등록, 시나리오 반복, 스크린샷)
- [x] `report.md` 생성 (tap, DB, 화면 텍스트 대조)
- [ ] 결과를 `docs/specs/protected-runtime.md` 검증 기록과 [TDD NAT-07](../agent-pipeline-tdd.md#cli와-추론-실환경-케이스)에 반영

## 메모

2026-11-26 사용자 승인으로 CLI를 업데이트했다. Claude Code 2.1.71 → 2.1.332(`claude update`), Codex VS Code 확장 26.1111.21308 → 26.1120.50957. 이전 Claude 2.1.71 바이너리는 `~/.local/share/claude/versions/`에 남아 있지만 `PATH`의 `claude`는 2.1.332를 가리킨다. 따라서 보호 Claude 실행기(`isolated_claude.py`, 2.1.71 SHA-256 고정)는 미지원으로 표시된다.

Doctor 점검(프롬프트 발신 없음) 결과 Codex는 `available`이다. Claude는 일반 셸에서 `claude auth status`가 `loggedIn: true`(claude.ai, max)인데도 `auth: not_configured`로 나왔다. 원인은 `cli.py`의 `cli_environment()` 허용 목록에 `USER`가 없는 것이다. macOS 키체인 자격 증명을 계정 이름으로 찾기 때문에 `USER`가 없으면 로그인하지 않은 것으로 보인다. 같은 환경에 `USER`만 더하면 `loggedIn: true`가 된다. `LOGNAME`으로는 복원되지 않는다. 2.1.71도 같은 환경에서 `false`였다. 따라서 업데이트와 무관하게 macOS 키체인 로그인 사용자의 일반 Claude 채팅은 Doctor에서 막힌다. 018의 검증은 업데이트 안내 단계에서 멈춰 이 경로에 닿지 않았다.

2026-11-26 수정. `cli_environment()` 허용 목록에 `USER`를 추가했다. 회귀 테스트 `test_cli_environment_keeps_keychain_account_and_drops_app_secrets`는 `USER`·`HOME`이 전달되고 앱 공급자 키·DB 경로는 빠지는지 확인한다. 실제 Doctor(`probe_catalog=False`)에서 Claude는 `available`, `configured`, `claude-opus-5-5`이다. Codex는 `available`, `configured`, `gpt-6.2-astra`이다. 관련 테스트 4개 파일 102개 통과·1개 제외. 백엔드 전체 `pytest tests/` 1009개 통과·9개 제외. Ruff 통과.

2026-11-26 코드 확인. `stream_cli`는 `protected_projection`으로 가명 입력을 만들고, CLI 출력을 `RestoredStream`으로 청크마다 복원한다. 끝나면 전체 답변을 다시 검사하고, 통과한 뒤에만 `CliTurn`을 저장한다. `tests/test_corpus_cli_runtime.py`·`tests/test_corpus_privacy_runtime.py` 26개 통과(녹화 재생).

2026-11-26 실제 실행. `scripts/e2e/cli-pii-roundtrip.sh`(tap 래퍼, 임시 DB, 서버 기동, 리포트)와 `frontend/e2e/cli-pii-roundtrip.spec.ts`, `scripts/e2e/cli_pii_report.py`를 추가했다. 실행 `.e2e-evidence/cli-pii/20261126-200930/`에서 Playwright 2개가 통과했고 스크린샷 42장을 남겼다. 실제 발신은 Claude Code 2.1.332(`claude-opus-5-5`)와 Codex 0.171.0-alpha.13.2(`gpt-6.2-astra`) 각 6턴이다.

- 1단계: 12턴 모두 CLI가 받은 바이트에 원래 값 4종이 0건이다. 최근 대화를 포함한 R5도 이전 턴까지 토큰으로 바뀌었다.
- 2단계: 11턴은 받은 토큰을 원형 그대로 돌려줬고 변형·외부 토큰은 0건이다. Claude R3(표 변환)은 토큰을 작업 폴더에서 찾을 참조로 해석했다. 도구가 꺼진 상태에서 `grep … 'P1#e0'` 같은 도구 호출 문구를 텍스트로 썼고, 괄호 없는 토큰 조각이 나와 `restore`가 거절했다. 오류가 표시되고 저장은 0건이다.
- 3단계: 성공한 11턴은 앱 이력·SQLite·화면 텍스트에 토큰 표기가 0건이고 원래 값으로 복원됐다.
- 품질 관찰: 토큰에 유형 정보가 없어 두 모델 모두 전화번호 토큰 `[T1#…]`를 이름처럼 썼다(“010-0000-0001님”, R5 “이름: 010-0000-0001”). 개인정보 경계 문제는 아니지만 답변 품질에 영향을 준다. 프롬프트에 토큰 보존·유형 안내를 추가할지 별도 작업으로 결정한다.
- 테스트 도구 수정: uvicorn의 uvloop가 자식 파이프를 non-blocking으로 넘겨 `tee` 래퍼가 `claude --help` 출력을 잘라, 전송 전 점검이 ‘프로토콜 비호환’으로 거절됐다. 래퍼가 자기 파이프를 blocking으로 되돌리고 실제 CLI에 별도 stderr 파이프를 주도록 고쳤다(uvloop 재현 10/10). 래퍼 없이 실행하면 같은 점검이 6/6 정상이므로 제품 경로 문제는 아니다. Playwright가 스트리밍 응답 본문을 읽지 못해 결과는 방 이력 API로 수집한다.

- CLI 로컬 기록 확인(2026-11-26): 실행 후 바뀐 `~/.claude`·`~/.codex` 파일과 `~/.claude.json`에서 이번 실행의 토큰 접미 12종, 원래 값, 입력 문구를 검색했다. Codex SQLite는 사본을 덤프해 검색했다. Claude는 실행마다 `~/.claude/projects/-private-var-folders-…-pooka-turn-*` 빈 폴더 8개(스모크 2 + 본 실행 6)만 남겼고 대화 파일은 없었다(`--no-session-persistence`). Codex(`ephemeral` 스레드)는 실행 시간대에 생긴 `thread_items` 0건, `sessions/` rollout 0건이었다. `logs_2.sqlite`에는 162행이 있었지만 입력·응답 문자열은 0건이었다. 공급자 서버 쪽 보관은 기기에서 확인할 수 없다.
- 방별 CLI 작업 폴더(2026-11-26): 턴마다 새 임시 폴더를 쓰면 Claude Code가 턴마다 `~/.claude/projects/…-pooka-turn-*/memory/` 빈 폴더를 남겼다. 작업 폴더를 방별 고정 경로 `<사용자 임시 폴더>/pooka-cli-rooms/<방 ID>`로 바꾸고 실행 전후로 비운다. 방 삭제 시 폴더와 빈 Claude 프로젝트 폴더를 지운다(`forget_room_workdir`, `cleanup._reclaim`). 첫 시도는 `MEDIA_DIR/cli-rooms`였다. 그런데 개발·E2E 실행에서는 이 경로가 git 저장소 안이라, Claude 초기화 프레임의 `memory_paths.auto`가 저장소 프로젝트의 자동 메모리(`~/.claude/projects/-Users-…-full-stack-agent-kit/memory/`)를 가리켰다. 그 상태의 실행 `20261126-202728`에서 Claude 2턴이 그 메모리를 읽을 수 있었다. 도구가 꺼져 있어 메모리 파일은 바뀌지 않았다(수정 시각 09:56 유지). 위치를 사용자 임시 폴더로 옮긴 뒤 실행 `20261126-203220`에서 확인했다. 엔진별 2턴이 같은 cwd를 썼고, Claude 메모리 경로는 방 전용 프로젝트였으며, Claude 프로젝트 폴더는 방당 1개였다. 정리 함수 적용 후 작업 폴더와 프로젝트 폴더는 0개였다. 이전 실행이 남긴 빈 `pooka-turn` 폴더 8개는 비어 있음을 확인하고 지웠다. 백엔드 전체 1010개 통과·9개 제외, Ruff 통과.
- 같은 방의 여러 에이전트(2026-11-26): 실행마다 폴더를 비우면 동시에 도는 다른 실행의 파일을 지울 수 있었다. 이제 실행마다 방 잠금 파일에 공유 `flock`을 잡고, 배타 잠금을 얻을 때만 비운다. fcntl이 없는 Windows에서는 프로세스 안 카운터를 쓴다. 테스트 3개를 추가했다: 겹치는 실행, Claude·Codex 동시 `stream_cli`, 다른 로컬 프로세스가 잠금을 쥔 경우. 실제 CLI로도 같은 방에서 Claude Code와 Codex를 동시에 실행했다. 실행 시간이 겹쳤고 cwd가 같았으며, 둘 다 `done`, 저장 2턴, 실행 후 폴더가 비었고, Claude 프로젝트는 방당 1개였다. 방 삭제 정리 후 폴더·프로젝트·잠금 파일은 0개였다. 백엔드 전체 1013개 통과·9개 제외, Ruff 통과. 남은 제약: 마스킹 단계는 전역으로 동시 2개까지라, 세 번째 동시 요청은 ‘다른 개인정보 검사가 진행 중입니다’로 거절될 수 있다.
