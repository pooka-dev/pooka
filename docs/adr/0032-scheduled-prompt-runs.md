# 0032 채팅 자유 프롬프트 반복 예약 실행 경계

- 날짜 2026-12-09
- 상태 채택 · 구현 ([0006](0006-schedule-run-boundary.md) 확장, [0028](0028-api-key-chat-runners.md) D5 유지)

## 맥락

채팅 작성란에서 “이걸 매주 월요일 오전 9시에 예약해줘”처럼 반복 프롬프트를 요청해도 기존 예약은 고정 알림·체크리스트·웹 페이지 확인·방 자료 앞줄 발췌·XLSX 셀 수정만 지원했다. 사용자가 직전에 물어본 프롬프트나 자유 형식 분석 요청을 반복 실행하면서도 기존 보호 경계(기기 내 가명처리, 하루 단위 외부 전송 동의, SQLite 잠금 분리, API 키 실행기 제외)를 유지할 구조가 필요했다.

## 결정

1. **지원 실행기와 API 키 제외([0028](0028-api-key-chat-runners.md) D5 유지).** 자유 프롬프트 예약(`task.kind = "prompt"`)은 사용자가 설치·로그인한 구독 CLI(`claude`, `codex`, `agy`)와 기기 내 로컬 모델(`local`)만 지원한다. API 키 실행기(`anthropic`, `openai`, `google`)는 스키마와 서비스에서 거절하며, 방 설정이 API 키 실행기이면 초안 컨텍스트(`POST /monitors/schedule-draft-context`)가 안내 문구와 함께 사용 가능한 CLI 또는 로컬 모델을 기본값으로 제안한다.
2. **직전 대화 복원과 선택 자료 범위.** 지시어(“이걸 매주 월요일 오전 9시에 예약해줘”)는 방의 마지막 `CliTurn.prompt`에서 `<첨부>` 블록을 걷어내 원 프롬프트를 복원한다. 여러 줄 입력은 첫 줄 또는 마지막 줄 하나만 예약 지시이고 나머지 줄에 상충하는 주기·부정이 없을 때만 반복 예약을 인식한다. 함께 참고할 자료는 같은 방의 텍스트 추출 가능 파일(최대 5개)과 같은 방 웹 예약의 **최신 저장 기준 스냅샷**(`baseline_id`, 최대 3개)으로 제한하며, 프롬프트 실행 안에서 중첩 브라우저 수집은 띄우지 않는다.
3. **3단계 비잠금 실행과 하루 단위 전송 동의.** 프롬프트 예약은 로컬 즉시 작업(`tasks.process`)과 분리된 3단계 실행기(`prompt_runner.run`)를 사용한다: 준비(SQLite 잠금 안에서 동의·자료 확인 후 `RUNNING_PROMPT` 전이) → 실행(DB 잠금 없이 가명처리·실행기 점검·재확인·모델 호출·복원) → 게시(잠금 안에서 결과 저장). 외부 CLI는 [0006](0006-schedule-run-boundary.md) 결정 2와 같은 하루 단위 전송 동의를 적용하며, 검증된 한국어 NER 프로필 없이 문장형 자유 텍스트가 남으면 전송 전에 `RULES_ONLY_FREE_TEXT`로 차단한다.
4. **결과 격리.** 완료된 응답은 방의 예약 메시지(`Message`, `model_name = "local-schedule"`)와 `MonitorRun.summary`에만 기록하며, 일반 채팅 대화 이력(`cli_turns`)에는 섞지 않는다. 실행 중 도구나 실시간 입력은 비활성화한다.

## 영향

- `monitor_rules`에 `prompt_engine`, `prompt_model`, `prompt_effort` 컬럼(`0059_prompt_schedules`)을 추가했다.
- 프롬프트 예약은 `PATCH /monitors/{rule_id}`로 수정할 수 있으며, 프롬프트·실행기·모델·노력 수준이 바뀌면 그날의 외부 전송 동의를 초기화한다.
- 외부 전송 동의가 만료된 회차는 `EXTERNAL_CONSENT_REQUIRED`로 멈추고 **확인 필요** 목록에서 하루 동의를 다시 받을 수 있다.

[데스크톱 사양](../specs/desktop-runtime.md) · [보호 실행 사양](../specs/protected-runtime.md) · [ADR 목록](README.md)
