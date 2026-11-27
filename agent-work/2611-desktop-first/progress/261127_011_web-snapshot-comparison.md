---
id: "261127_011_web-snapshot-comparison"
date: "2026-11-27"
task: "web-snapshot-comparison"
epic: "2611-desktop-first"
status: progress
started-at: "2026-11-27"
related-code:
  - backend/app/services/monitoring/scope.py
  - backend/app/services/monitoring/summary.py
  - backend/app/services/monitoring/publication.py
spec: [docs/specs/desktop-runtime.md]
adr: [docs/adr/0004-outbound-privacy-boundary.md, docs/adr/0005-model-free-defaults.md]
review: pending
acceptance:
  - 브라우저와 DB 없이 두 스냅샷·범위로 초기·무변경·변경·범위 불일치 판정을 재현한다
  - 첫 기준의 로컬 저장 입력과 변경의 근거·요약 입력을 구분하고 앱과 평가 앱의 기존 결과를 보존한다
  - 검증 실패나 작업 범위 변경 뒤에는 비교 결과로 발신하거나 기준을 교체하지 않는다
links: [261127_001_stage-ports-and-fixtures, 261125_010_chat-room-web-monitoring, 261125_025_agent-stage-apis, 261127_010_browser-capture-stage, 261127_012_schedule-worker-assembly]
---

# 웹 스냅샷 비교 단계 분리

## 목표

웹 알림과 근거를 올리기 전에 이번 읽기 결과와 직전 성공 기준이 같은 범위에 속하는지 판정한다. 브라우저·모델·저장 없이 비교 결과를 재현하고 교체할 수 있게 한다. [로드맵](../../roadmap.md#모듈별-진행-상태) · [025 웹 비교](261125_025_agent-stage-apis.md#병렬-작업표)

## 현재 상태와 범위

- `monitoring.scope`는 회차와 현재 규칙, 이전 기준의 방·계정·URL·선택자·JSON 범위를 비교한다. `summary.prepare`와 `publication.publish`가 이 판정과 텍스트 비교를 사용한다. 기준이 없으면 첫 스냅샷을 만들고, 동일 텍스트이면 요약을 호출하지 않는다.
- 포함은 `pipeline/web`의 범위·변경 비교 계약과 앱에서 현재 `MonitorRule`, `MonitorRun`, 스냅샷을 그 입력으로 변환하는 작은 어댑터다. 범위와 텍스트, 완료된 수집 상태를 받아 첫 기준·무변경·변경·불일치 판정과 변경 시 근거·요약 입력을 낸다. 기존 저장본의 범위 기본값과 변경 내용 형식을 보존한다.
- 발신 정책은 기존 보호 실행 경로에서 적용한다. `summary.py`와 `publication.py`는 비교 포트 접점으로 사용한다. 활성 회차·리스 재확인, DB 쓰기와 파일 연결은 [012](261127_012_schedule-worker-assembly.md)와 앱 게시 경계가 맡는다. 계정 식별·Space 재개는 [010](261127_010_browser-capture-stage.md)과 기존 브라우저 태스크 범위다.

## 착수 조건

[001 공용 계약](261127_001_stage-ports-and-fixtures.md)과 비교 입력을 정한다. 기존 범위 스냅샷과 두 합성 텍스트를 고정하면 캡처 분리·워커 작업과 병행할 수 있다.

## 완료 조건

- [ ] 앱 없이 비교 모듈을 설치·호출한다. 같은 범위의 첫 기준과 무변경·변경, 다른 방·계정·읽기 범위, 불완전 수집과 로그인 대기를 합성 입력으로 확인한다.
- [ ] 기존 실행 시점의 범위를 제품에서 조립해 전달한다. 비교 모듈만 교체해 `/web/compare`와 제품 회차의 상태·근거가 동일한지 확인한다.
- [ ] 첫 기준·무변경·비정상 수집·범위 불일치의 외부 호출은 0회다. 범위 불일치·뒤늦게 바뀐 규칙에서는 기존 기준과 근거 관계를 유지하며, 정상 최초 수집은 해당 방의 기준 입력을 내고 정상 변경은 같은 범위의 근거·요약 입력을 낸다.

## 체크리스트

- [x] `uv run --directory backend pytest tests/test_monitoring_scope.py tests/test_monitoring_races.py tests/test_eval_stage_app.py`의 범위·편집 경합·평가 회귀에 비교 대역을 연결한다.
- [ ] 앱의 과거 범위 미기록 기준과 현재 기록 기준 양쪽으로 같은 케이스의 판정을 확인한다.

## 모듈 검증 체크포인트

2026-11-27 02:21 KST

- 확인한 경로. 독립 웹 비교를 연결하고 첫 저장·무변경·변경·범위 불일치를 고정 자료와 제품 회차에서 확인했다.
- 다음 수용 기준. 실제 포털의 변경 오탐·지연 기준을 평가한다.
- [설치·브라우저·HTTP 검증 보고서](../phase-1-2-e2e-report.md)
