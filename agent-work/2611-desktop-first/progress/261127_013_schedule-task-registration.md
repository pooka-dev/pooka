---
id: "261127_013_schedule-task-registration"
date: "2026-11-27"
task: "schedule-task-registration"
epic: "2611-desktop-first"
status: progress
started-at: "2026-11-27"
related-code:
  - backend/pipeline/schedule_intent
  - backend/app/api/routes/v1/monitors.py
  - backend/app/schemas/monitor.py
  - backend/app/db/models/monitor.py
  - backend/app/services/monitoring/definition.py
  - backend/alembic/versions
spec: [docs/specs/desktop-runtime.md]
adr: [docs/adr/0001-local-only-runtime.md, docs/adr/0006-schedule-run-boundary.md]
review: "changes requested (2026-11-27)"
acceptance:
  - 예약 요청을 일반 발신 전에 감지해 같은 방의 대상과 지시·시각으로 POOKA 예약안을 만든다
  - 사용자 확정 후 POOKA에서만 예약을 저장하고 로컬 워커에 연결한다
  - 동일 제안의 반복·동시 확정은 같은 규칙에 귀속되며 다른 방·소유자·취소된 제안은 등록되지 않는다
  - 확정 지시를 규칙과 실행 시점 회차에 보존하고 기존 URL 예약과 읽기·발신 경계를 유지한다
links: [261125_023_zero-ui-workspace, 261125_010_chat-room-web-monitoring, 261125_025_agent-stage-apis, 261127_012_schedule-worker-assembly, 261126_020_daily-summary-consent]
---

# 채팅 예약 제안과 명시적 등록

## 목표

Phase 1에서 같은 방의 웹 확인·고정 알림·자료 검토/요약·기존 문서 수정 요청을 감지해 제안·확정·로컬 실행으로 연결한다. 사용자 확인 뒤 POOKA 예약과 회차에서 확정 내용을 조회한다. [로드맵](../../roadmap.md#마일스톤) · [예약 만들기](../../../plans/schedule/create.md#대화하던-일을-예약하기)

## 현재 상태와 범위

- `POST /api/v1/conversations/{room}/monitors/schedule-intent`는 작업 트리에서 한국어 시간 의도를 읽기 전용으로 반환한다. 기존 `MonitorInput`에 URL·읽기 범위·주기를 넣어 명시적으로 등록하는 경로에는 반복 작업 지시와 제안별 중복 제거 계약이 없다.
- 일반 채팅 발신 전에 예약 의도를 감지하고, 인식한 요청은 예약안으로 넘긴다. POOKA가 예약을 SQLite에 보관하고 로컬 워커가 실행한다. Claude 예약 형식 호환과 외부 예약 생성·동기화는 제품 범위에서 제외한다.
- 예약안은 시간, 업무 유형, 기존 자료·대상과 지시를 조립한다. 문서 수정의 실행·확정은 [005](261127_005_document-proposal-stage.md)·[006](261127_006_document-publication-stage.md)과 연결한다. Mac 후보에서 배정한 장부 한 개와 이번 공지 범위, 식별할 거래처·항목, 적용일·개정 근거를 회차에서 확인할 수 있게 한다. 기존 고정값 규칙은 명시적으로 전환한 뒤에만 이 방식을 사용한다. [새 공지 자동 선택과 준비](../../../plans/zero-ui/simplification/artifact.md#새-공지-자동-선택과-준비) 인증된 방의 대상·자료 참조, 동일 제안 중복 방지, 필요한 SQLite 이관과 회차별 지시 보존을 검증한다. 출처나 시간이 모호하면 필요한 항목을 확인한다. 웹 변경분 외부 요약은 일일 동의 계약을 적용한다. 문서 발신과 결과 공유의 권한은 유형별로 확인한다.
- [023 Zero UI](261125_023_zero-ui-workspace.md)가 채팅의 확인 카드와 조작을, [012](261127_012_schedule-worker-assembly.md)가 시간 계산·실행권·게시를, [020](261126_020_daily-summary-consent.md)이 일일 동의와 방문 화면을 맡는다. 범용 명령 실행이나 원격 예약은 이 작업의 시나리오에 포함하지 않는다.

## 착수 조건과 결정할 사항

[023](261125_023_zero-ui-workspace.md)과 확정 화면에 필요한 입력·오류·조회 계약을 먼저 맞춘다. 제안 참조의 보관·폐기와 방별 출처 재사용 조건, 실행에 사용할 지시 범위는 현재 사양과 [예약 설계](../../../plans/schedule/create.md#제품에-연결할-때)를 기준으로 결정한다. 임시 SQLite와 고정 시계로 시작하고, 회차 스냅샷 전달은 [012](261127_012_schedule-worker-assembly.md)와 맞춘다.

## 완료 조건

- [ ] 채팅의 지원하는 예약 요청을 가로채 POOKA 예약안을 반환하며, 일반 외부 채팅 발신과 Claude 예약 생성은 일어나지 않는다. 고정 알림, 방 자료 검토·요약, 기존 문서 수정에서 지정한 대상과 지시가 예약안에 나타난다. 일반 채팅은 기존 발신 흐름을 유지한다. 미리보기·조회·취소·모호한 입력에서는 규칙과 회차가 생기지 않는다.
- [x] 같은 방에서 명시적으로 확정한 제안만 저장한다. 같은 확정을 다시 보내거나 동시에 처리해도 규칙은 한 건이며, 다른 방·사용자와 취소·교체된 제안의 참조는 거부한다.
- [ ] 기존 URL 예약의 다음 시각과 조회를 유지한다. 확정한 새 예약은 POOKA에서 정해진 시각에 [012 로컬 워커](261127_012_schedule-worker-assembly.md)로 실행하며, 이후 규칙을 수정해도 앞선 회차의 지시와 식별자가 바뀌지 않는다. 등록 자체로는 외부 발신이나 문서 확정이 일어나지 않는다.
- [ ] [PL-005의 S19·S20](../../../plans/schedule/runs.md#웹페이지가-없는-반복-업무)을 채팅 제안과 방의 직접 등록에서 각각 확인한다. S19에는 선택한 장부·날짜 열과 ‘이번 주 마감 행’ 지시를, S20에는 선택한 공지 범위·수집 기간·결과를 받을 방과 ‘세 줄 요약’ 지시를 표시한다. 확정 후 규칙과 회차에 같은 조건이 전달되는지 [012의 결과 시험](261127_012_schedule-worker-assembly.md#방-자료를-정기적으로-검토하거나-요약하는-회차)에 연결한다. 장부나 자료 범위를 고르기 전에는 임의의 대상으로 등록하지 않는다.
- [ ] 공지를 기준으로 장부를 갱신하는 예약을 확정하면 원래 방의 장부 ID, 허용 공지 범위와 거래처·항목 조건을 회차에 전달한다. 같은 지시로 만든 고정값 규칙은 사용자가 명시적으로 전환한 경우에만 새 동작을 쓴다. 장부 또는 범위가 모호하거나 권한이 바뀌면 임의 연결 없이 확인한다. 등록 자체의 외부 발신·사본 생성·문서 확정은 각각 0건이다. [012 자동 준비와 회차 시험](261127_012_schedule-worker-assembly.md#이번-공지에-따라-수정안을-준비하는-후보)

## 체크리스트

- [x] `uv run --directory backend pytest tests/test_monitoring.py tests/test_pipeline_schedule.py tests/test_monitoring_races.py`에 기존 등록, 동시 확정과 소유권, 회차 스냅샷의 회귀를 추가한다.
- [ ] 임시 SQLite에서 기존 URL 규칙이 있는 상태의 마이그레이션과 다음 실행을 확인한다. 023에 연동용 HTTP 예제와 다음 시각·결과 조회 위치를 넘긴다.

## 모듈 검증 체크포인트

2026-11-27 02:21 KST

- 확인한 경로. 한국어 예약 제안·동시 확정, 다른 방·취소·만료 거부, 준비 단계의 CLI 발신 0회 및 Chromium 원래 방 알림을 확인했다.
- 다음 수용 기준. 추가 자연어 패턴과 다중 셀 예약은 별도 검증이 필요하다.
- [설치·브라우저·HTTP 검증 보고서](../phase-1-2-e2e-report.md)

## 2026-11-27 · 데스크톱 반복 체크리스트

S18 문장과 단순 반복 알림을 가로채고 체크리스트 항목과 다음 실행 예상을 확인한 뒤 POOKA에 등록한다. 단발 알림은 입력을 보존하며 지원 범위를 안내한다. [구현 및 검증 기록](../desktop-checklist-cycle-2026-11-27.md)

## 11월 27일 변경 검토

단발 알림 누락·일반 조회 과차단·페이지 등록 시각을 재현해 수정과 회귀 검증을 추적한다. [검토 기록](../review-2026-11-27.md)
