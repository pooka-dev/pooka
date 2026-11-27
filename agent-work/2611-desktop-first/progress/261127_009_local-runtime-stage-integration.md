---
id: "261127_009_local-runtime-stage-integration"
date: "2026-11-27"
task: "local-runtime-stage-integration"
epic: "2611-desktop-first"
status: progress
started-at: "2026-11-27"
related-code:
  - backend/pipeline/runtime
  - backend/app/services/protected_runtime/cli.py
  - backend/app/services/protected_runtime/engines.py
  - backend/app/services/protected_runtime/preview.py
  - backend/app/services/protected_runtime/persistence.py
  - backend/evals/stages.py
  - backend/tests/test_corpus_cli_runtime.py
spec: [docs/specs/protected-runtime.md]
adr: [docs/adr/0003-agent-runtime-contract.md, docs/adr/0004-outbound-privacy-boundary.md]
review: pending
acceptance:
  - 로컬 실행 어댑터와 테스트 대역이 같은 L4 포트에서 현재 시도의 신호와 실패 사유를 반환한다
  - 가상 전송기로 유효 동의 시 승인 본문 그대로 1회 발신하고 차단·재생에서는 0회 발신한다
  - 중단·늦은 종료에서 실행을 재시도하지 않고 완료 답변만 기존 방에 한 번 저장한다
links: [261127_001_stage-ports-and-fixtures, 261127_008_privacy-stage-integration, 261127_007_protected-workflow-integration, 261125_007_cli-agent-runtime, 261125_022_agent-runtime-contract, 261125_025_agent-stage-apis, 261126_021_cli-pii-roundtrip-e2e, 261126_022_agent-chat-basics]
---

# L4 로컬 실행기·발신 조립

## 목표

준비된 가명 입력에서 실행 이벤트와 응답을 얻는 L4를 같은 포트로 교체할 수 있게 한다. 합성 실행에서는 공급자 로그인 없이 승인 본문과 호출 횟수를 평가하고, 제품에서는 중단된 시도의 결과를 저장하지 않는다.

## 현재 기준과 범위

- 로컬 Claude Code·Codex의 프로세스와 이벤트 어댑터는 `pipeline.runtime`으로 분리했고 제품의 SQLite 턴 저장도 작업 트리에서 분리·검증했다. [모듈 분리 기록](261125_025_agent-stage-apis.md#2026-11-27-백엔드-모듈-분리)
- **포함 범위.** [022 런타임 계약](261125_022_agent-runtime-contract.md)의 실행 이벤트와 지원 조건을 사용하는 L4 포트, 적격 보호 실행의 동의 바이트 소비와 가상 전송, `recorded` 응답 재생, 현재 CLI 신호 어댑터와 로컬 저장 연결의 회귀. 평가 앱의 `/consent`, `/replay`, `/cli/replay`를 재사용한다.
- **관련 작업.** 실행기 우선순위는 [007](261125_007_cli-agent-runtime.md), 지원 기능 보고·요청 응답 UI는 [일반 채팅 261126_022](261126_022_agent-chat-basics.md), 로그인한 계정의 실제 왕복·중단은 [261126_021](261126_021_cli-pii-roundtrip-e2e.md)과 [수동 왕복](../../manual-task/261126_012_native-cli-round-trip.md)에서 관리한다. 보호 문서 전체 조립과 초안·승인은 [007 워크플로](261127_007_protected-workflow-integration.md)에 연결한다.

## 선행·병렬 작업

[001 공용 포트·픽스처](261127_001_stage-ports-and-fixtures.md)의 고정 가명 본문, 녹화 응답, 가상 전송기로 먼저 검증한다. 제품 조립에서 [L3 준비](261127_008_privacy-stage-integration.md)의 발급 참조와 연결한다. 실제 구독 CLI의 계정·설치·보호 실행 적격성은 환경을 갖춘 기존 검증에서 확인한다.

## 완료 조건

- [ ] 가상 전송기가 받은 목적지와 HTTP 본문 바이트가 유효한 동의의 미리보기와 일치하고 전송은 1회다. 만료·목적지·본문 변경, 다른 시도, 동시 소비의 패자와 `recorded` 재생은 발신 증가분 0건이다. 외부 발신이 불명확한 실패 뒤 자동 재시도나 다른 실행기로의 전환이 없다.
- [ ] 현재 시도에 대한 시작 확인·텍스트·완료·오류·중단을 고정 이벤트로 구분한다. 다른 턴·중복 완료·늦은 응답으로 새 결과를 저장하지 않는다. 잘못된 프레임·성공 전 EOF·시간 초과는 실패로 처리한다. 닫힌 시도의 로컬 자식 프로세스는 정리된다.
- [ ] 지원 확인이 끝난 현재 실행의 정상 결과를 기존 방에 한 번 저장한다. 저장 실패·취소는 `done`을 반환하지 않는다. 가명화된 CLI 입력과 제품 보호 실행의 적격성 게이트는 각각 유지한다.
- [ ] 깨끗한 가상 환경에서 로컬 런타임 wheel을 실행하고, 제품 조립에서 L4만 대역으로 바꿔 이벤트·사유·발신과 저장 횟수를 비교한다.

## 체크리스트

- [ ] `uv build --wheel backend/pipeline/runtime` 뒤 새 환경에서 설치한 wheel과 로컬 합성 프로세스로 호출 경계를 확인한다.
- [x] `uv run --directory backend pytest tests/test_corpus_cli_runtime.py tests/test_protected_runtime.py tests/test_eval_stage_app.py`로 기존 파서·발신 게이트·방별 저장 회귀를 확인한다.

## 메모

[파이프라인 TDD](../agent-pipeline-tdd.md)의 `CTR-06`·`CTR-07`, `OUT-02`·`OUT-04`·`OUT-07`·`OUT-09`·`OUT-11`·`OUT-12`와 `CLI-*`를 재사용한다. 중단 관측의 판정 범위는 로컬 자식 프로세스의 종료다.

## 모듈 검증 체크포인트

2026-11-27 02:21 KST

- 확인한 경로. 긴 최초·중간 입력, 실제 CLI 바이너리의 합성 루프백 질문·응답과 같은 실행의 토큰 연결을 확인했다.
- 다음 수용 기준. 실계정의 변경 경로와 Windows에서 실제 실행을 확인한다. 자유 답변은 발신 전 전용 미리보기가 남았다.
- [설치·브라우저·HTTP 검증 보고서](../phase-1-2-e2e-report.md)
