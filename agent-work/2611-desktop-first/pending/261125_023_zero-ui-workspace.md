---
id: 261125_023_zero-ui-workspace
date: 2026-11-25
task: zero-ui-workspace
epic: 2611-desktop-first
status: pending
spec: plans/zero-ui/README.md
related-code: [frontend/src/components/chat/chat-container.tsx, frontend/src/components/workbench/room-workbench.tsx]
acceptance:
  - 평소에는 현재 방의 채팅과 스케줄만 보이고 필요한 선택이 작업 문맥에서 열린다.
  - 문서 확정과 외부 전송은 각각 대상·범위를 명시한 선택을 거쳐야 한다.
  - 직접 만든 예약과 채팅에서 확정한 예약이 같은 방의 목록과 결과로 이어진다.
  - 기존 설치본과 웹 경로의 기능별 목적지와 접근 조건을 확인할 수 있다.
---

# 전체 화면을 채팅·선택·스케줄로 정리하기

[Zero UI 설계와 시안](../../../plans/zero-ui/README.md) · [기존 화면 대응표](../../../plans/zero-ui/screen-map.md) · [예약 상호작용 설계](../../../plans/schedule-prompt-result/README.md)

단순화 후보의 우선순위와 반례는 [네 가지 업무 시나리오](../../../plans/zero-ui/simplification/README.md)에 기록했다. 다음 시안은 그 문서의 사용자 검증 과업과 실패 조건으로 기존 동선과 비교한다.

## 구현 범위

1. [채팅 컨테이너](../../../frontend/src/components/chat/chat-container.tsx)에서 방 선택·입력·결과와 스케줄 진입을 제공한다. [방 작업](../../../frontend/src/components/workbench/room-workbench.tsx)의 자료·실행기·설정 조작을 해당 요청에서 열고 종료 시 초점을 돌려준다.
2. 기존 [문서](../../../backend/app/api/routes/v1/documents.py)와 [실행기](../../../backend/app/api/routes/v1/runtime.py) 경로로 각각 문서 승인과 외부 전송 조건을 확인한다. 화면을 닫거나 입력 범위를 바꾼 경우의 효과를 실제 파일과 발신 기록으로 검증한다.
3. [예약 API](../../../backend/app/api/routes/v1/monitors.py)와 방별 실행 이력에 채팅 제안·직접 등록을 연결한다. 같은 제안 확정의 중복, 회차별 결과 링크, 기존 분 간격·시간대 규칙의 보존을 확인한다.

## 설계 검증 · 2026-11-25

독립 검토에서 기존 시간 규칙과 회차별 결과의 이관 조건, 실제 입력해 재현할 예약 문구와 외부 발신 범위 표시를 점검했다. 브라우저에서 새 예약과 채팅 예약, 보류·확정·복원, 결과 메시지 재열기, 방별 작성 중 입력 보존과 대화상자 초점 복귀를 확인했다. [화면 전환 캡처](../../../plans/zero-ui/README.md#화면-이동-기록)

이 태스크의 상태는 설치본 통합을 기준으로 관리한다. 로컬 시안에서는 합성 자료로 조작을 검증했고, 실제 백엔드와 데스크톱 연결은 착수 전이다.
