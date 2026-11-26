# 261125_003_local-pii-and-model-routing 야간 진행 결과

2026-11-26 · 로컬 PII와 모델 전송 경계 · [작업 문서](../../progress/261125_003_local-pii-and-model-routing.md)

## 결과

코드 변경은 없다. 열린 항목 12건을 기존 테스트와 대조했다.

- **62(복원 결과물이 이후 외부 문맥에 재전송되지 않음):** `test_pii_agent::test_cloud_model_sees_only_tokens_while_documents_and_user_get_real_values`가 백엔드 조건을 보장한다. 단 "원문 확인 화면에 보인다"는 화면 확인이라 체크하지 않았다.
- **부분 보장:**
  - 56 HWP 외부 전송 캡처: `test_external_approval_sends_exactly_the_selected_one_use_preview`. 재시도 경로가 빠졌다.
  - 57 미검증 CLI 차단: `test_real_serialized_http_request_contains_only_masked_fields`.
  - 58 NER 해시 불일치 차단: `test_required_ner_digest_mismatch_blocks_before_request`. 런타임 오류·시간 초과·금고 등록 실패가 빠졌다.
  - 59 토큰 분할·조사: 스트림 경계 테스트와 `test_generated_particles`.
  - 60 금고 만료 후 재사용 거절: TTL·종료 경로.
  - 61 이미지 전송 차단.
- 평가 API의 `/validate` 실행기는 미등록·변형 토큰과 타입 복원 실패를 제품 오류 메시지로 구분한다(`core.foreign_token`).

## 결정 필요

- **규칙 전용 프로필의 자유 본문 외부 발신.** `core.name_rules_only`가 strict xfail로 남아 있다. 선택지와 권장안은 [261126_001](261126_001_agent-corpus-green.md) 결정 2에 있다.
- **68 탐지기 채택.** 실제 탐지기 비교 결과를 낸 뒤 사람이 채택을 결정해야 한다.

## 건너뜀

- 54 보호 모드 기본 선택·위치 표시는 GUI가 필요하다.
- 55 실제 로컬 모델, 61의 Presidio 비교와 시간, 63의 계층별 누락률은 실제 모델 품질 측정이 필요하다.
- 57의 보호 CLI 등록 경계는 실제 CLI와 샌드박스가 필요하다(네이티브 테스트 건너뜀).
- 67 문서화(모델 위치·금고 수명·외부 전송 조건 통합 정리)는 사양에 조각으로 있다. 정책 문장을 새로 확정하는 일이라 이번 범위에서 제외했다.
