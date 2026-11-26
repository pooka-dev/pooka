---
id: "261127_008_privacy-stage-integration"
date: "2026-11-27"
task: "privacy-stage-integration"
epic: "2611-desktop-first"
status: progress
started-at: "2026-11-27"
related-code:
  - backend/pipeline/privacy
  - backend/app/services/protected_runtime/privacy.py
  - backend/app/services/protected_runtime/ner.py
  - backend/app/services/protected_runtime/engines.py
  - backend/evals/stages.py
  - backend/tests/test_corpus_privacy_runtime.py
spec: [docs/specs/protected-runtime.md]
adr: docs/adr/0004-outbound-privacy-boundary.md
review: pending
acceptance:
  - 고정 문맥과 주입한 탐지기로 L3의 가명 처리·차단·금고 정리를 독립 재현한다
  - 제품 준비 경로에서 탐지 실패·잘못된 범위·만료 시 외부 발신이 0건이다
  - 개인정보 구간별 품질은 별도 표본과 탐지 프로필 조건을 기록한다
links: [261127_001_stage-ports-and-fixtures, 261125_003_local-pii-and-model-routing, 261125_011_agent-pipeline-eval, 261125_025_agent-stage-apis, 261127_009_local-runtime-stage-integration, 261126_023_file-pseudonymization]
---

# L3 개인정보 보호 준비·금고 조립

## 목표

보호 문서와 웹 요약의 발신 준비가 같은 L3 계약을 사용하게 한다. 탐지기나 공급자 없이도 가명 처리와 차단을 평가하고, 제품에서 작업별 금고와 허용 범위를 유지한 채 마스킹 구현을 교체할 수 있게 한다.

## 현재 기준과 범위

- 독립 `pipeline.privacy` wheel의 정형 탐지·마스킹·금고·응답 복원은 작업 트리에서 검증했다. 앱에는 NER 선택 및 금고 수명 관리가 남아 있다. [모듈 분리 기록](261125_025_agent-stage-apis.md#2026-11-27-백엔드-모듈-분리)
- **포함 범위.** 선택한 근거·대상·승인 규칙과 L2 연결 결과에서 가명 본문을 준비하는 L3 포트. 탐지기를 주입하고, 금고는 실행에 한정한 로컬 복원 인터페이스로 제공한다. `/prepare`의 합성 평가와 제품 `/preview`에서 같은 준비 결과와 차단 사유를 비교한다.
- **관련 작업.** 제품의 탐지·전송 정책은 [003](261125_003_local-pii-and-model-routing.md), 통계 평가 계획은 [011](261125_011_agent-pipeline-eval.md)을 따른다. 동의·전송 게이트는 [L4](261127_009_local-runtime-stage-integration.md), 파일 형식을 유지하는 가명 사본은 [261126_023](261126_023_file-pseudonymization.md)에서 진행한다.

## 선행·병렬 작업

[001 공용 포트·픽스처](261127_001_stage-ports-and-fixtures.md)의 고정 L2 결과와 가상 탐지기로 시작한다. 실제 NER 성능 측정은 선택형 프로필과 독립 표본을 준비한 환경에서 별도로 수행한다. 실제 NER가 없어도 실패·타임아웃 경계는 테스트 대역으로 검증한다.

## 완료 조건

- [ ] 원문 오프셋·타입을 보존하고 겹치는 구간과 반복된 값이 각 발생 위치에서 보호된다. 선택 범위 밖 필드는 가명 문맥에 포함되지 않는다.
- [ ] 필수 NER 타임아웃·오류·유효하지 않은 구간, 만료되거나 다른 실행의 참조, 보호가 불충분한 규칙 전용 외부 본문을 거절한다. 정상·차단 `/prepare` 재생에서 실제 발신은 0건이다.
- [ ] 독립 wheel과 선언한 의존성만 설치해 같은 입력을 처리한다. 조립에서 이 단계만 교체했을 때 동일한 결과·사유를 내며 외부 DTO·로그·SQLite에 토큰 대응표가 남지 않는다. 완료·실패·취소·만료·재시작 후 기존 복원 참조를 사용할 수 없다.
- [ ] 실제 NER를 측정한 경우 유형별 분모와 누락·과탐을 기록한다. 표본 부족이나 실행 불가 조건을 구분한다.

## 체크리스트

- [ ] `uv build --wheel backend/pipeline/privacy` 뒤 새 환경에 해당 wheel과 선언한 의존성만 설치하고, `app` 초기화 없이 호출한다.
- [x] `uv run --directory backend pytest tests/test_corpus_privacy_runtime.py tests/test_protected_runtime.py tests/test_eval_stage_app.py`로 준비·금고·실제 직렬화 요청의 회귀를 확인한다.

## 메모

계약과 검증 기준은 [파이프라인 TDD](../agent-pipeline-tdd.md)의 `CTR-05`~`CTR-07`, `PII-02`·`PII-07`~`PII-12`, `OUT-01`을 따른다. 2026-11-27 기록은 [v1 체크포인트](../v1-checkpoints.md#백엔드)에 있으며 이 태스크의 추가 검증 결과는 착수 이후 기록한다.

## 모듈 검증 체크포인트

2026-11-27 02:21 KST

- 확인한 경로. 가림 시점·발신 횟수, 실행별 금고, 방 간 사본 가명 매핑 검사를 실행했다.
- 다음 수용 기준. 전용 평가 HTTP의 단계 교체와 실제 NER 품질 검증은 진행 중이다.
- [설치·브라우저·HTTP 검증 보고서](../phase-1-2-e2e-report.md)
