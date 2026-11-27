---
id: "261127_012_schedule-worker-assembly"
date: "2026-11-27"
task: "schedule-worker-assembly"
epic: "2611-desktop-first"
status: progress
started-at: "2026-11-27"
related-code:
  - backend/pipeline/schedule
  - backend/app/services/monitoring/service.py
  - backend/app/services/monitoring/publication.py
  - backend/app/repositories/monitor.py
spec: [docs/specs/desktop-runtime.md]
adr: [docs/adr/0001-local-only-runtime.md, docs/adr/0006-schedule-run-boundary.md]
review: pending
acceptance:
  - 고정 시계로 회차 판정을 대체할 수 있으며 확보한 실행권 한 개만 작업과 게시를 진행한다
  - 중복 회차, 지연 응답, 취소·리스 만료, 저장 실패 시 직전 성공 기준을 유지한다
  - 종료 또는 절전 중 놓친 회차는 규칙별로 묶고 앱을 다시 열면 예약 페이지에서 시작 여부를 확인한다
  - 각 회차는 결과 또는 마지막 체크포인트와 멈춘 이유를 조회할 수 있다
  - 웹 확인·고정 알림·방 자료 검토/요약·기존 문서 수정의 회차가 담당 업무에 연결되고 결과를 조회할 수 있다
links: [261127_001_stage-ports-and-fixtures, 261125_010_chat-room-web-monitoring, 261125_025_agent-stage-apis, 261127_011_web-snapshot-comparison, 261127_013_schedule-task-registration, 261125_023_zero-ui-workspace]
---

# 로컬 예약 워커와 게시 경계 조립

## 목표

Phase 1에서 POOKA에 확정한 예약을 기기에서 실행하고, 앱을 다시 열었을 때 놓친 회차의 시작 여부와 기존 회차의 결과를 확인할 수 있게 한다. 회차 계산과 SQLite 실행권·게시를 각각 검사해 재시작과 중복에도 기존 기준과 이력을 보존한다. [로드맵](../../roadmap.md#마일스톤) · [025 예약 회차 실행](261125_025_agent-stage-apis.md#에이전트-기능별-전처리와-후처리)

## 현재 상태와 범위

- 작업 트리에 시각·시간대·누락 회차를 계산하는 `pipeline.schedule`과 분리된 앱 게시 코드가 있다. 워커는 규칙을 SQLite에서 조회하고 확보한 회차를 캡처·요약·게시로 연결한다. 기존 독립 wheel과 `plan_occurrence` 회귀를 사용한다.
- 포함은 주입 시계·회차 판정·캡처/비교 대역을 제품 워커에 연결하는 작업과, `advance_due`·`enqueue`·`claim_job`·`publish`의 실행권 효과 검증이다. 저장·리스를 앱에서 관리하고 큐에 저장한 범위를 실행까지 유지한다. 새 규칙 등록·프롬프트 스냅샷은 [013](261127_013_schedule-task-registration.md)과 맞춘다.
- 워커는 회차의 업무 유형에 따라 웹 확인, 고정 알림·체크리스트, 방 자료 검토·요약, 기존 문서 수정을 연결한다. 문서 수정은 [005 제안과 초안](261127_005_document-proposal-stage.md)·[006 승인과 게시](261127_006_document-publication-stage.md)에 맡기고 수정 결과·diff·요약 참조를 회차에 연결한다. 세부 확정과 공유 정책은 [S-20](../../roadmap-decisions.md#예약회차브라우저)에서 정한다.
- POOKA의 SQLite와 로컬 워커가 예약·회차를 관리한다. 앱이 실행 중이고 기기가 깨어 있는 동안에만 예약을 처리하며 트레이에서 실행 중인 경우도 포함한다.
- [010 웹 모니터링](261125_010_chat-room-web-monitoring.md)은 실제 웹 제품 경로를 관리한다. [023 Zero UI](261125_023_zero-ui-workspace.md)에 재기동 시 확인이 필요한 회차와 결과·마지막 단계·사유를 조회할 수 있게 연결한다. 예약 페이지 이동과 화면 조작은 023, [020](261126_020_daily-summary-consent.md)의 동의·보관 변경은 별도 작업이다.

## 착수 조건

[001 공용 계약](261127_001_stage-ports-and-fixtures.md)의 회차 판정·완료 입력을 고정한다. [010 수집](261127_010_browser-capture-stage.md), [011 비교](261127_011_web-snapshot-comparison.md)의 고정 출력과 임시 SQLite·파일 저장소로 검증을 시작할 수 있다.

## 완료 조건

- [ ] `/schedule/plan`의 시간대·절전·DST·누락 회차 결과와 `/schedule/finish`에 대응하는 완료 회귀를 동일한 합성 케이스로 검증한다. 기존 계약에서 pytest가 담당하는 사례는 `/schedule/finish`의 성공 지원으로 집계하지 않는다.
- [ ] 제품 워커에서 회차 계산만 대역으로 바꿔도 예약 및 수동 요청이 겹칠 때 실행권·성공 게시가 회차당 한 개 이하다. 로그인 재개는 유효한 기존 회차로만 이어진다.
- [ ] 트레이에서 앱이 실행 중이면 정해진 시각에 처리한다. 종료나 절전 중 놓친 회차는 규칙별로 묶고, 다시 열면 예약 페이지에서 시작 여부를 묻는다. 사용자가 시작을 선택하기 전에는 실행하지 않는다. 건너뛰거나 나중에 결정해도 해당 묶음은 실행하지 않는다. 확인을 보류한 동안 같은 규칙의 새 회차는 기존 묶음에 합친다. 앱 시작 직후의 첫 화면 결정은 놓친 회차 판정이 준비된 뒤에 한다. 워커의 첫 갱신보다 화면 조회가 앞서는 경우에도 예약 확인이 누락되지 않아야 한다.
- [ ] 완료한 회차의 결과와 대상 방을 다시 조회한다. 중단·실패·로그인 대기는 마지막으로 확인한 단계와 사유를 보여주며, 이미 시작했지만 완료 여부를 확인할 수 없는 회차는 놓친 회차로 돌려 자동 재실행하지 않는다. 재개는 실행권과 범위가 유효한 회차에만 허용한다.
- [ ] 등록한 각 업무 유형을 로컬 워커에서 실행한다. 고정 알림의 모델 호출은 0회이고, 방 자료의 결괏값은 승인된 범위와 발신 동의를 따른다. 문서 수정 회차는 기준 버전·수정 결과와 변경 내역 또는 요약을 [채택한 정책](../../roadmap-decisions.md#예약회차브라우저)에 맞게 연결한다. 대상 변경·권한 상실·중복 회차에서 문서 변경 또는 결과 공유의 부작용이 없음을 확인한다.
- [ ] 취소·리스 만료·늦은 완료·저장 실패에서는 직전 성공 기준과 기존 근거를 보존한다.

## 체크리스트

- [x] `uv run --directory backend pytest tests/test_pipeline_schedule.py tests/test_monitoring.py tests/test_monitoring_races.py tests/test_corpus_monitoring_runtime.py`로 회차·리스·게시 효과를 확인한다.
- [ ] 제품 API 경로와 합성 회차 평가의 상태·부작용을 대조하고 DB와 파일 결과를 각각 기록한다. 앱 종료 → 예정 시각 경과 → 다시 열기 → 예약 페이지에서 시작 여부 확인 → 선택 후 한 번 실행 → 결과 또는 중단 위치 확인을 [023](261125_023_zero-ui-workspace.md)과 검증한다.

## 모듈 검증 체크포인트

2026-11-27 02:21 KST

- 확인한 경로. SQLite 작업 실행권, 늦은 완료·취소, 앱 재시작과 짧은 절전 복귀 시 놓친 회차 확인, 원래 방의 결과를 검증했다.
- 다음 수용 기준. 물리 기기 절전·복귀와 실제 포털에서 이어갈 검증이 있다.
- [설치·브라우저·HTTP 검증 보고서](../phase-1-2-e2e-report.md)

## 2026-11-27 · 데스크톱 반복 체크리스트

체크리스트의 항목을 회차별로 복사하고 원래 방에 게시한다. 항목 하나의 완료 상태를 바꿔도 다음 회차와 다른 항목은 독립적으로 유지된다. [구현 및 검증 기록](../desktop-checklist-cycle-2026-11-27.md)
