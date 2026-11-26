---
id: 261125_007_cli-agent-runtime
date: 2026-11-25
task: cli-agent-runtime
epic: 2611-desktop-first
status: progress
started-at: 2026-11-25
related-code:
  - backend/app/services/protected_runtime/preferences.py
  - backend/app/services/protected_runtime/doctor.py
  - backend/app/api/routes/v1/runtime.py
  - frontend/src/components/workbench/runtime-panel.tsx
  - frontend/src/components/workbench/draft-editor.tsx
spec: [docs/specs/protected-runtime.md]
adr: docs/adr/0003-agent-runtime-contract.md
review: 보호 경계와 검증 범위 교차 검토 (2026-11-25), 범위 축소 후 출고 검토 대기
acceptance:
  - 사용자가 작업 유형별로 실행 엔진과 지원 모델의 우선순위를 정한다
  - 채팅에서 직접 고른 엔진이 우선하고, 자동 선택의 다음 후보 이동은 발신 전 준비 단계로 한정한다
  - 발신 여부를 알 수 없는 실패는 다른 엔진으로 자동 재전송하지 않는다
links: [261125_003_local-pii-and-model-routing, 261125_022_agent-runtime-contract]
---

# 작업 유형별 실행기 우선순위

## 목표

사용자는 일반 채팅, 방 작업, 웹 요약 같은 작업 유형마다 실행 엔진과 지원 모델의 순서를 정한다. 앱은 실행 전에 그 순서에서 쓸 수 있는 후보를 고르고, 실제로 쓴 엔진과 모델을 채팅에 표시한다.

## 범위

- 포함
  - 설정의 작업 유형별 순서. 채팅에서 명시적으로 고른 엔진이 우선한다.
  - 실행 전 준비 확인: 설치·인증·지원 모델, 필요한 도구와 승인 기능, 추론 위치, 보호 모드 지원. 직접 고른 후보가 조건을 못 채우면 사유를 표시한다.
  - 자동 선택에서 다음 후보로 넘어가는 경우는 발신 전 준비 실패로 한정한다. 요청을 보낸 뒤 생긴 오류나 결과를 알 수 없는 종료는 그 실행 상태로 남기고, 다른 엔진으로 다시 실행하려면 사용자 확인을 받는다.
  - 엔진을 바꾸면 새 세션으로 시작하고 공유할 대화·문서 문맥을 다시 정한다.
- 다른 작업으로 옮긴 범위
  - CLI Doctor 상태, Codex·Claude Code 실행·스트리밍·중단·세션 보기, CLI 이벤트 변환 → [022 실행기 계약](261125_022_agent-runtime-contract.md)(`CLI-*`, `NAT-01`, `NAT-06`)
  - 보호 CLI의 실제 발신 payload·파일·도구 경계 검증 → [003 전송 경계](261125_003_local-pii-and-model-routing.md)
  - 도구 승인과 결과 파일 카드는 [ADR 0002](../../../docs/adr/0002-subscription-cli-chat.md)·[ADR 0003](../../../docs/adr/0003-agent-runtime-contract.md)의 첫 범위 밖이다. 필요하면 새 작업으로 연다.

## 완료 조건

- [ ] 사용자가 순서를 바꾸면 실행 후보가 달라지고, 채팅에서 직접 지정한 엔진이 우선한다.
- [ ] 첫 요청 전의 준비 실패와 전송 여부를 확정할 수 없는 실패를 구분한다. 후자에서는 같은 요청이 다른 제공자에 자동 전송되지 않는다.
- [ ] 실제로 쓴 엔진과 모델이 채팅에 표시된다.

## 최종 사양

- 방별 일반 텍스트 CLI 채팅은 Claude Code·Codex의 설치·프로토콜·계정 로그인 상태를 각 CLI에서 확인한다. 사용자는 매 턴 외부 전송을 확인한다. 완료한 입력·응답 쌍만 SQLite에 남긴다. [일반 채팅 정책](../../../docs/specs/protected-runtime.md#채팅방의-실행기)
- 보호 문서 실행기는 검증한 조합만 활성화한다.
- 작업 유형 `document`·`web`·`chat`별 엔진 순서를 SQLite `runtime_priorities`에 저장한다(`PUT /workbench/runtime/priorities`). 일반 채팅은 `claude`·`codex`만 받는다. 기본 순서는 `local`, `claude-local`, `codex`, `claude`, `managed`, `claude-managed`, `company`다. [우선순위 저장](../../../backend/app/services/protected_runtime/preferences.py)
- 방 작업 편집기는 사용자가 고른 엔진을 먼저 쓰고, 없으면 순서에서 사용 가능하고 보호를 지원하는 첫 엔진을 고른다. [초안 편집기](../../../frontend/src/components/workbench/draft-editor.tsx)
- 발신 뒤 실패의 자동 후보 이동은 구현하지 않았다.

## 예외 케이스

- 모든 실패에서 자식 시작은 1회다. 준비 실패와 발신 여부 불명확 실패를 구분하는 코드는 아직 없다.

## 결정

- 열린 결정: CLI 어댑터가 어느 시점부터 "발신됨"으로 볼지. 선택지는 stdin을 닫은 시점, Codex `turn/start` 응답 시점, 첫 출력 수신 시점이다. 2026-11-26 검토의 권장안은 Codex `turn/start` 응답, Claude Code stdin 종료 시점이다(022 계약과 일치). 이 시점 전의 실패만 다음 후보로 넘길 수 있다.

## 검증

- Doctor 상태는 `test_doctor_distinguishes_missing_protocol_and_logged_out`, `test_cli_doctor_requires_subscriber_login_and_current_claude`가 고정한다. "인증 확인 불가" 상태와 실행 엔진 선택 화면은 없다.
- CLI 신호 처리 회귀는 [261126_001](../done/261126_001_agent-corpus-green.md) 묶음 5에서 구현했다(`tests/test_corpus_cli_runtime.py`).
- `frontend/src/components/workbench/draft-editor.test.tsx`가 우선순위 응답으로 편집기를 렌더링한다. 순서 변경에 따른 후보 변화와 직접 지정 우선의 검증 기록은 없다.
