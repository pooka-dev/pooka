---
id: 261125_022_agent-runtime-contract
date: 2026-11-25
task: agent-runtime-contract
epic: 2611-desktop-first
status: progress
started-at: 2026-11-26
review: 2026-11-25 기획 독립 검토 완료. 세션 보기 구현의 독립 검토는 261126_010에 기록
links: [261125_007_cli-agent-runtime, 261125_025_agent-stage-apis, 261126_001_agent-corpus-green, 261126_010_cli-session-view, 261126_012_native-cli-round-trip]
adr: docs/adr/0003-agent-runtime-contract.md
spec: docs/specs/protected-runtime.md#실행-중-cli-세션-보기
related-code:
  - backend/app/services/protected_runtime/cli.py
  - backend/app/services/protected_runtime/session_view.py
  - backend/app/api/routes/v1/runtime.py
  - backend/app/services/protected_runtime/doctor.py
  - frontend/src/components/workbench/cli-thread.tsx
  - frontend/src/components/workbench/cli-session-panel.tsx
  - frontend/src/lib/cli-session.ts
---

# 교체 가능한 에이전트 런타임 계약

## 첫 범위

**한 기기에서 pooka가 설치된 Claude Code 또는 Codex를 자식 프로세스로 실행하고, 그 실행의 신호를 표준 출력에서 받는다.** FastAPI 프로세스 안에서 실행을 관리하고 완료된 결과는 기존 SQLite·로컬 파일에 저장한다. UI는 기존 루프백 스트림과 완료 상태 조회를 사용한다. 이번 검증의 입력은 앱에서 시작한 CLI 작업이다. [로컬 배포 결정](../../../docs/adr/0001-local-only-runtime.md) · [현재 CLI 코드](../../../backend/app/services/protected_runtime/cli.py)

| 실행기 | 지금 앱이 읽는 신호 | 이번 작업에서 검증할 경계 |
| --- | --- | --- |
| **Claude Code** | `--print`의 `stream-json`. 모델을 확인하고 텍스트 청크와 성공 `result`를 읽는다. | 확인된 모델의 현재 프로세스에서 온 청크만 전달한다. 성공 `result` 전에 종료되거나 결과가 오류이면 실패로 처리한다. |
| **Codex** | `app-server`의 `stdio` JSON-RPC. `thread/start`, `turn/start`로 임시 턴을 열고 해당 턴의 텍스트 청크와 `turn/completed`를 읽는다. | 한 읽기 루프가 요청 응답과 알림을 구분한다. `turn/start` 응답보다 먼저 도착한 알림은 제한된 범위에서 보관하고 턴이 확인되면 처리한다. 다른 턴의 응답과 모델 전환은 성공 결과에서 제외한다. |

## 신호와 작업 상태

- **pooka → CLI.** 시작 전에 앱이 실행·시도 ID를 발급한다. 설치·인증·지원 모델·사용자 동의와 허용된 문맥을 확인한 뒤 입력을 전달한다. Codex 스레드·턴 ID는 해당 로컬 실행 안에서 대조한다. Claude Code는 실행한 프로세스와 검증된 모델로 연결한다.
- **CLI → pooka.** 어댑터는 시작 확인, 텍스트 청크, 성공 또는 실패를 공통 이벤트로 전달한다. 시작 확인은 지원 모델·턴을 확인한 시점이다. 제품의 기존 `start`는 요청 시작, `done`은 저장 완료 의미를 유지한다. 신호가 다른 실행이나 이미 닫힌 시도에 속하면 결과에 반영하지 않는다. 오류·시간 초과·정상 완료 신호 전 EOF는 실패 이유로 남긴다.
- **중단.** 사용자 취소나 일반 채팅 스트림 연결 종료 시 현재 방식대로 자식 프로세스를 정리한다. 로컬 종료를 확인한 뒤 중단 상태를 확정한다. 중단이 확인되기 전에 온 결과도 닫힌 시도에서는 게시하지 않는다. 이 상태가 증명하는 범위는 로컬 실행 종료다. 스트림 재연결은 SQLite에 저장한 완료 결과를 읽고, 발신 여부가 불명확한 작업은 사용자 확인을 거쳐 새 시도로 시작한다. [현재 루프백 스트림](../../../backend/app/api/routes/v1/runtime.py)
- **후속 입력과 승인.** 현재 일반 채팅은 사용자가 허용한 최근 방 문맥으로 새 CLI 턴을 연다. 후처리 결과로 추가 질문이 필요하면 앱이 허용 범위와 전송 동의를 확인하고 새 턴에서 다시 신호를 받는다. 같은 CLI 세션에 추가 입력을 보내는 방식은 지원 버전의 계약을 확인한 뒤 연결한다. 문서 변경 후처리와 사용자 승인은 별도 제품 상태에서 처리한다. 보호 문서는 기존에 적격성을 확인한 실행기를 사용한다. [현재 실행 범위](../../../docs/specs/protected-runtime.md)

### 터미널 보기 연결

일반 채팅의 **세션 보기**는 [261126_010](../done/261126_010_cli-session-view.md)에서 구현·검증했다. 실제 터미널 창에서 같은 실행을 볼 수 있는지는 플랫폼 및 CLI별 검증 과제로 남는다.

## 수용 조건

일반 CLI는 [TDD 케이스](../agent-pipeline-tdd.md)의 `CLI-*`, `NAT-01`, `NAT-06`을 사용한다. 호스트 전송을 검증하는 보호 CLI는 `NAT-02`~`NAT-04`에서 별도로 관찰한다.

- 요청 전에 지원 모델·도구·전송 범위·세션 보관 조건을 대조한다. 필수 조건이 미확인이면 보호 작업은 발신 전에 중단된다.
- 합성 Claude Code·Codex 이벤트로 정상·청크 순서·응답보다 먼저 온 알림·다른 시도·중복 완료·잘못된 프레임·완료 전 EOF·시간 초과·취소를 재생한다. 두 지원 CLI에서 합성 텍스트로 실제 실행 요청부터 신호 수신과 저장까지 확인하고, 플랫폼·클라이언트 버전·계정 검증 범위를 기록한다.
- 유효한 완료 신호를 받은 채팅 답변을 한 번만 저장한다. 모델 실행 성공 뒤 검증 또는 SQLite 저장이 실패하면 업무 성공으로 처리하지 않는다. 중단 뒤 늦게 온 신호를 버리고 실패·중단·성공을 구분한다.
- 기기 내 처리로 지정한 작업에는 추론 목적지가 외부인 실행을 차단한다. 보호 문서 회귀는 적격 실행기 또는 합성 어댑터로 수행하고 초안과 최종 승인 상태를 확인한다.
- 세션 보기의 출력 격리·재연결·가림은 합성 CLI로 [261126_010](../done/261126_010_cli-session-view.md)에서 충족했다. 로그인한 두 CLI에서 같은 확인을 [수동 작업](../../manual-task/261126_012_native-cli-round-trip.md)으로 기록한다.

## 현재 검증 기록

2026-11-25 `backend/`에서 `DEBUG=false .venv/bin/python -m pytest -q tests/test_protected_runtime.py -k 'cli_protocol_uses_text_only_and_scopes_delta_to_current_turn or claude_never_emits_text_for_another_or_unidentified_model or disconnected_cli_process_ends or completed_cli_turn_updates_room_recency_and_cannot_revive_a_deleted_room'`으로 합성 CLI 메시지·모델 확인·프로세스 종료·완료 저장의 기존 테스트 6개가 통과했다. 실제 로그인한 두 지원 CLI의 왕복과 신규 이벤트 계약은 구현 후 검증한다.

2026-11-26 일반 CLI 신호 처리(Codex 확인 전 알림 보관, Claude 최종 텍스트 대조, 저장 실패 시 `error` 종결)를 [261126_001](../done/261126_001_agent-corpus-green.md) 묶음 5에서 구현·검증했다. v1 CLI 사례 18건과 추가 경계 사례 등 23건이 `tests/test_corpus_cli_runtime.py`에서 통과한다.

[제품 목표](../../../docs/product-plan.md#제품-목표) · [설계 근거와 계약](../../../docs/adr/0003-agent-runtime-contract.md) · [기존 CLI 작업](../progress/261125_007_cli-agent-runtime.md) · [병렬 개발·단계 HTTP 평가](../progress/261125_025_agent-stage-apis.md)

## 남은 범위

- 요청 전에 지원 모델·도구·전송 범위·세션 보관 조건을 대조하는 `RuntimeCapabilities`. [ADR 0003](../../../docs/adr/0003-agent-runtime-contract.md)
- 로그인한 Claude Code·Codex의 실제 왕복과 완료 전 중지(NAT-01·NAT-06). 외부 계정으로 발신하므로 사용자가 진행한다. [수동 작업](../../manual-task/261126_012_native-cli-round-trip.md)
- 세션 보기의 화면 낭독기·한글 입력기 확인과 실제 터미널 창 연결.
