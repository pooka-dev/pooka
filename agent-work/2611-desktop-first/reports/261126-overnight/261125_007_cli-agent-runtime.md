# 261125_007_cli-agent-runtime 야간 진행 결과

2026-11-26 · 로컬 CLI 실행과 사용자 우선순위 · [작업 문서](../../progress/261125_007_cli-agent-runtime.md)

## 결과

- 코드 변경은 없다. CLI 신호 처리 회귀는 [261126_001](261126_001_agent-corpus-green.md) 묶음 5에서 이미 구현됐다(`tests/test_corpus_cli_runtime.py` 23건 통과).
- 열린 항목 6건을 대조했다.
  - 42 Doctor 상태: `test_doctor_distinguishes_missing_protocol_and_logged_out`, `test_cli_doctor_requires_subscriber_login_and_current_claude`. "인증 확인 불가" 상태와 실행 엔진 선택 화면은 빠졌다.
  - 44 준비 실패와 발신 불명확 실패의 구분: 모든 실패에서 자식 시작이 1회인 것만 확인됐다. 두 실패를 구분하는 코드는 없다.

## 결정 필요

- **발신 전 실패와 발신 여부 불명확 실패의 구분(44).** CLI 어댑터가 어느 시점부터 "발신됨"으로 볼지 정해야 한다. 선택지: stdin을 닫은 시점, Codex `turn/start` 응답 시점, 첫 출력 수신 시점. 권장: Codex는 `turn/start` 응답, Claude는 stdin 종료 시점(022 계약과 일치).

## 건너뜀

- 43·45·49는 실제 Codex·Claude 로그인 세션이 필요하다.
- 50의 권한 표시와 앱 내 에이전트 회귀는 GUI가 필요하다.
