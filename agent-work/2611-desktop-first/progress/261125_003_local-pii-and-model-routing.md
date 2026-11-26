---
id: 261125_003_local-pii-and-model-routing
date: 2026-11-25
task: local-pii-and-model-routing
epic: 2611-desktop-first
status: progress
started-at: 2026-11-25
related-code:
  - backend/app/services/protected_runtime
  - backend/app/services/documents
  - backend/app/services/monitoring/summary.py
  - backend/app/core/config.py
  - backend/tests/test_protected_runtime.py
  - backend/tests/test_protected_runtime_native.py
spec: [docs/specs/protected-runtime.md]
adr: docs/adr/0004-outbound-privacy-boundary.md
review: 보호 경계와 검증 범위 교차 검토 (2026-11-25), 전체 출고 검토 대기
acceptance:
  - PII 탐지와 응답 생성의 실행 위치를 설정하고 화면에서 구분한다
  - 보호 모드에서 외부 요청의 원문 가능 필드를 검사하고 필수 탐지 실패 시 전송을 차단한다
  - 동일 실행 토큰을 로컬 화면과 허용 도구에서 복원하고 완료·취소·실패·만료 시 금고를 비운다
  - 보호 CLI는 실제 발신과 도구 경계를 검증한 조합만 활성화한다
links: [261125_007_cli-agent-runtime, 261125_011_agent-pipeline-eval, 261125_016_document-contracts, 261126_004_windows-light-pii-gateway]
---

# 로컬 PII와 모델 전송 경계

## 목표

보호 문서와 웹 변경 요약이 기기 밖으로 나갈 때 개인정보를 기기에서 탐지해 토큰으로 바꾸고, 사용자가 확인한 바이트만 보낸다. 개인정보 탐지 위치와 답변 생성 위치를 따로 표시한다. 기본 경로는 모델 없이 시작하며 기기 내 모델은 선택 연결이다. [ADR 0004](../../../docs/adr/0004-outbound-privacy-boundary.md) · [ADR 0005](../../../docs/adr/0005-model-free-defaults.md)

## 범위

- 포함: 앱이 관리하는 추론 경로(`local`, `managed`, `company`, Claude 격리 실행)의 송신 검사, RAM 금고, 토큰 복원, 보호 CLI 적격성.
- 다른 작업으로 옮긴 범위
  - 탐지기 비교(Presidio)와 계층별 누락률 → [011 평가](261125_011_agent-pipeline-eval.md)
  - 저사양 Windows 경량 경로 → [261126_004](../pending/261126_004_windows-light-pii-gateway.md)
  - 반복 사용 별칭과 보호 열의 저장 → [002 저장](261125_002_sqlite-desktop-storage.md)

## 완료 조건

- [ ] 원본 첨부가 있는 새 데스크톱 문서 작업에서 보호 모드가 기본으로 선택된다. 실행 전에 개인정보 탐지와 추론 위치를 각각 확인할 수 있다.
- [x] 선택 연결한 로컬 모델로 실제 문서와 웹 변경 요약을 수행한다. 로컬 모델이 끊어지면 외부 모델을 자동 호출하지 않는다.
- [ ] 합성 개인정보가 들어 있는 HWP 본문·표, 이전 대화, 구조화 도구 결과로 외부 모델에 갈 요청을 캡처한다. 연속 호출과 재시도에서도 탐지 대상 값이 가명처리되는지 확인한다.
- [ ] 보호 모드 미검증 CLI 선택은 실행과 외부 요청 전에 차단한다. 보호 CLI로 등록하려면 제한 밖 파일, 오래된 CLI 이력, 추가 도구 호출, 로그와 외부 전송에서 합성 원문과 토큰 대응표가 노출되지 않음을 검증한다.
- [ ] 전송 전 필수 탐지의 오류·시간 초과·잘못된 응답과 금고 등록 실패에서 실제 발신이 0건이다. 유효한 빈 탐지 응답은 정상 실행된다.
- [ ] 중복 값, 다른 값, 겹치는 탐지, 토큰처럼 생긴 원문, 다른 실행의 응답을 검증한다. 여러 청크로 나뉜 정상 토큰은 복원하고 미완성·변경 토큰은 표시한다. 한글 조사 보정의 받침·ㄹ 예외, 영문·숫자, 원문 인용과 셀 값 보존을 공용 자료로 확인한다.
- [ ] 완료·취소·실패·만료 후 금고를 다시 쓸 수 없다. 재시작 후 새 실행에서 이력을 참조하면 허용된 문맥을 다시 가명처리한다.
- [ ] 외부 전송 도구와 이미지를 포함한 경로에서 가명처리·차단 정책이 적용된다.
- [ ] 복원된 Office 결과물이 원문 확인 화면에는 보이고 이후 외부 호출 문맥에는 그대로 재전송되지 않는다.
- [x] 모델 실행 위치, 금고 수명, 기기 외부 전송 조건을 문서화한다. [ADR 0004](../../../docs/adr/0004-outbound-privacy-boundary.md) · [ADR 0005](../../../docs/adr/0005-model-free-defaults.md) · [보호 실행 사양](../../../docs/specs/protected-runtime.md#마스킹과-전송-전-확인)

## 최종 사양

- 문서 모델 호출은 원문 경로를 전달하지 않고 선택한 셀·근거 발췌만 검사한다. 같은 실행의 RAM 금고에서 규칙, 승인한 사전, 선택형 한국어 CPU NER을 적용한다.
- 토큰은 `[P1#a7]` 형식이다. 이번 금고가 발급한 문자열만 복원하고 모양이 바뀐 토큰·조각·이전 `[PII` 형식은 거절한다. [토큰 형식](../../../docs/specs/protected-runtime.md#마스킹과-전송-전-확인)
- 외부 실행은 가명 본문 전체를 미리 보여준다. 동의는 `SHA-256(주소 + NUL + 본문 바이트)`에 묶이고 90초 동안 한 번만 쓸 수 있다. 만료·재사용·범위 변경은 차단한다.
- 로컬 모델 목록 조회와 선택, 관리형 OpenAI·사내 HTTPS 경로의 개별 외부 승인을 지원한다. 일반 에이전트도 턴 종료 시 RAM 금고를 지운다.
- 이전 설치의 `.pii-vault` 파일은 읽지 않는다.
- 응답 스트림은 토큰 접미를 제한된 버퍼에 모아 완성 토큰만 복원한다. 조사 보정은 완성된 한국어 웹 요약에만 적용하고 인용·코드·셀 값은 그대로 둔다.
- 별칭은 사용자 승인 후 채팅방 SQLite에 저장한다.
- 터미널 클라이언트용 텍스트 프록시(`pooka cmd pii-proxy`)가 루프백에서 매 요청을 검사한다. [터미널용 텍스트 프록시](../../../docs/specs/protected-runtime.md#터미널용-텍스트-프록시)

## 예외 케이스

- 필수 탐지기 오류, 무결성 오류, 1.5초 시간 초과, 예약 토큰 표기는 전송 중단이다. 다른 업체로 자동 재시도하지 않는다.
- 검증된 NER 프로필이 없으면 토큰을 뺀 본문에 글자가 남은 보호 문서 요청과 웹 요약을 보내지 않는다(`RULES_ONLY_FREE_TEXT`). 일반 구독 CLI 채팅은 [ADR 0002](../../../docs/adr/0002-subscription-cli-chat.md) 경로를 따른다.
- 소형 로컬 모델에 자유 문장을 근거로 주면 셀 값에 주변 문장까지 복사할 수 있다. 사용자는 근거와 값을 함께 확인한 뒤 승인한다.
- 등록된 로컬 모델이 실행에 실패하면 다른 제공자를 호출하지 않고 종료한다.

## 결정

- 대응표는 RAM에만 둔다. 금고를 이어 쓰는 재개는 요구가 확인되면 다시 결정한다. [ADR 0004](../../../docs/adr/0004-outbound-privacy-boundary.md)
- 규칙 전용 프로필의 자유 본문 외부 발신(`core.name_rules_only`)은 차단으로 결정했다(2026-11-26). [261126_001 묶음 7](../done/261126_001_agent-corpus-green.md)
- 문서 검토의 기본 경로는 직접 입력, 웹 요약의 기본은 `diff`다. 로컬 모델은 선택 연결이다. [ADR 0005](../../../docs/adr/0005-model-free-defaults.md)
- 탐지기 채택은 011의 비교 결과로 결정한다.

## 검증

- 고정 합성 자료의 12개 구간에서 규칙 11개, 한국어 INT8 모델 추가 후 12개 전체를 가렸다. 준비 실패, 타 사용자·다른 실행 미리보기, 변경된 토큰, 연결 끊김과 추론 서비스 리디렉션을 회귀 검사했다. [회귀 테스트](../../../backend/tests/test_protected_runtime.py) · [네이티브 테스트](../../../backend/tests/test_protected_runtime_native.py)
- 오프라인 llama.cpp의 Qwen2.5-0.5B-Instruct로 합성 연락처 셀을 보호 Claude 경유로 복원하고, 같은 모델로 웹 공지 날짜 변경을 한국어로 요약했다. [재현 범위](../../../docs/specs/protected-runtime.md#재현한-범위)
- macOS 26 arm64·Claude Code 2.1.71 고정 실행 파일의 네이티브 테스트 4개가 통과했다. 앱이 만든 가명 본문만 루프백 모델 서버에 도착했고, 허용 폴더와 포트만 접근할 수 있었으며 취소 시 진행 중인 추론도 끝났다. Windows 보호 CLI 어댑터는 검증하지 않았다.
- 열린 항목과 기존 테스트의 대응(2026-11-26 대조):

  | 항목 | 기존 근거 | 빠진 부분 |
  | --- | --- | --- |
  | 요청 캡처 | `test_external_approval_sends_exactly_the_selected_one_use_preview` | 재시도 경로 |
  | 미검증 CLI 차단 | `test_real_serialized_http_request_contains_only_masked_fields` | 실제 CLI·샌드박스의 등록 경계 |
  | 필수 탐지 실패 | `test_required_ner_digest_mismatch_blocks_before_request` | 런타임 오류·시간 초과·금고 등록 실패 |
  | 토큰 분할·조사 | 스트림 경계 테스트, `test_generated_particles` | 없음(공용 자료 대조 미기록) |
  | 금고 재사용 | TTL·종료 경로 테스트 | 재시작 후 재가명처리 |
  | 이미지 경로 | 이미지 전송 차단 테스트 | 외부 전송 도구 |
  | 복원 결과 재전송 | `test_pii_agent::test_cloud_model_sees_only_tokens_while_documents_and_user_get_real_values` | 원문 확인 화면 |

- 평가 API `/validate` 실행기가 미등록·변형 토큰과 타입 복원 실패를 제품 오류(`core.foreign_token`)로 구분한다. [025](261125_025_agent-stage-apis.md)
