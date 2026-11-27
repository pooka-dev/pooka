---
id: "261127_025_sleep-recovery"
date: "2026-11-27"
task: "sleep-recovery"
epic: "2611-release-schedule-recovery"
status: "pending"
related-code: ["desktop/main.cjs", "backend/pipeline/schedule"]
spec: ["docs/specs/desktop-runtime.md"]
adr: "none — 기존 출고 조건 검증"
review: "pending"
acceptance: ["앱이 켜져 있고 Mac이 깨어 있는 트레이 상태에서 해당 회차의 결과가 원래 방에 한 번 게시된다.", "물리 절전과 완전 종료에서 놓친 경우 복귀·재실행 시 놓친 회차를 확인할 수 있다. 종료 후 첫 작업 화면은 예약이다. 선택 전 실행과 결과 게시가 각각 0건이다."]
links: ["261127_027_signed-candidate", "261127_012_schedule-worker-assembly", "261127_013_schedule-task-registration"]
---

# 물리 절전 후 사용자가 선택한 예약만 실행하기

## 목표

Mac에서 POOKA에 반복 예약을 등록한 뒤 화면 닫기, 물리 절전, 앱 종료에서 각각 예정 시각을 넘겨 복귀 동작을 확인한다. 지난 세 주를 재현한 임시 DB 실험과 실제 절전 결과를 각각 표시한다.

## 범위

기기, 짧은 반복 주기, 시험 방과 시간대를 먼저 준비한다. [027의 서명·공증 DMG](../../2611-release-macos/pending/261127_027_signed-candidate.md)를 설치하고 실제 시계로 예정 시각을 통과시킨다. 별도 규칙이나 회차로 실행·나중에·건너뛰기를 시험한다.

## 완료 조건

- [ ] 앱이 켜져 있고 Mac이 깨어 있는 트레이 상태에서 해당 회차의 결과가 원래 방에 한 번 게시된다.
- [ ] 물리 절전과 완전 종료에서 놓친 경우 복귀·재실행 시 놓친 회차를 확인할 수 있다. 종료 후 첫 작업 화면은 예약이다. 선택 전 실행과 결과 게시가 각각 0건이다.
- [ ] 확인을 반복해도 승인한 회차 묶음은 실행 1회·원래 방 결과 1건이다. 보류·건너뛰기에서 실행과 결과 게시가 0건이며 그 결정이 다음 열기에도 반영된다.
- [ ] 중단 사례는 마지막 단계·중단 이유를 원래 방의 실행 기록에서 다시 열 수 있다. 재기동 후 이미 게시한 결과가 중복되지 않는다.

## 근거와 인계

[워커와 이력 구현](../../2611-desktop-first/progress/261127_012_schedule-worker-assembly.md) · [POOKA에 반복 예약 등록](../../2611-desktop-first/progress/261127_013_schedule-task-registration.md) · [기존 실측](../../2611-desktop-first/desktop-checklist-cycle-2026-11-27.md)

검증 대기. 실행 후 이 문서에 KST 일시, 담당자, macOS 버전과 기기, 후보 커밋·DMG SHA-256, 통과·실패·미실행 사유와 다음 자료를 남긴다. 예정·절전·복귀·확인 시각, 규칙·회차·방의 시험 식별자, 선택별 횟수와 화면을 첨부한다. [에픽](../README.md) · [001 출고 계획](../../../plans/001-macos-release/README.md)
