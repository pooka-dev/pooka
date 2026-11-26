# 261125_010_chat-room-web-monitoring 야간 진행 결과

2026-11-26 · 채팅방별 페이지 목록과 예약 실행 · [작업 문서](../../progress/261125_010_chat-room-web-monitoring.md)

## 결과

- 코드 변경은 없다. 실행권 만료와 브라우저 자식 판정은 [261126_001](261126_001_agent-corpus-green.md)에서 구현됐다.
- 평가 API `/schedule/plan` 실행기가 YAML 미리보기와 DST 계산 5건을 제품 코드로 비교한다. 규칙 생성·브라우저 실행 0건은 트랩으로 실측한다.
- 열린 항목 12건을 대조했다.
  - 72 무변경·만료 시 기준 보존: `test_capture_checkpoints_approval_and_delta`, `test_publish_observes_lease_before_cleanup`.
  - 75 회차 중복 방지: `test_recovery_coalesces_and_requires_a_decision`.
  - 76 취소: `CANCELLED`, 게시 없음.
  - 78 기준·무변경 시 추론 0건: `test_expired_monitor_summary_sends_nothing`.
  - 79 YAML 참조 검증: `test_yaml_preview_validates_refs_without_registering`.
  - 각 항목의 빠진 부분: 두 방 분리 라우팅, 부분 실패, 공간 확보 후 재개, 재시작, 다른 방 참조.

## 결정 필요

- **포털 계정 범위.** 같은 URL에서 계정이 바뀌면 새 기준을 저장해야 한다는 기획과 달리, 제품에는 계정 식별자가 없다. 평가 사례 6건(`web/compare`)을 보류했다. [025 결정 5](261125_025_agent-stage-apis.md#결정-필요)

## 건너뜀

- 73·77·80·85는 실제 브라우저 로그인과 데스크톱 실행이 필요하다.
- 71·74·76의 빠진 부분은 테스트 추가로 메울 수 있다. 다만 261126_001의 커밋되지 않은 변경이 같은 모니터링 서비스(`service.py`, `summary.py`)에 있어 변경 범위가 섞이지 않도록 이번에는 넣지 않았다.
- 84 보존 기준 문서화는 정책 결정이 필요하다.
