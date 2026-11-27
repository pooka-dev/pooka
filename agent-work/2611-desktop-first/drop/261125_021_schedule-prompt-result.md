---
id: 261125_021_schedule-prompt-result
date: 2026-11-25
task: schedule-prompt-result
epic: 2611-desktop-first
status: drop
drop-reason: 수용 기준이 023과 겹쳐 023에 합침. 고유 기준과 검증 기록은 023의 '예약 시간·프롬프트·결과' 절로 옮김
related-code: [frontend/src/components/workbench/monitor-panel.tsx, backend/app/schemas/monitor.py]
spec: plans/schedule/create.md
review: 2026-11-25 독립 검토 후 자유 프롬프트의 저장 안내와 캡처 원본을 여는 링크 설명을 보완했다.
acceptance:
  - 같은 방에서 예약시간과 프롬프트만 입력해 예약을 저장한다.
  - 채팅의 자연어 요청과 직전 작업으로 예약을 제안하고, 사용자가 확정하면 같은 방에 한 번만 저장한다.
  - 결과에서 방문 순서대로 웹 화면 기록을 열고 같은 예약으로 돌아온다.
  - 시안의 실제 탐색 과정과 기존 설치본 화면을 각각 확인할 수 있다.
---

# 예약시간 · 프롬프트 · 결과

[023 Zero UI 작업](../progress/261125_023_zero-ui-workspace.md#예약-시간프롬프트결과)에 합쳤다.

[설계안과 캡처](../../../plans/schedule/create.md) · [현재 설치본의 예약 흐름](../../../plans/current-screens/workbench.md) · [예약 실행 태스크](../progress/261125_010_chat-room-web-monitoring.md)

실제 브라우저에서 예시 예약 저장 → 대기 → 예시 결과 → 방문 화면 펼치기 → 목록 복귀와 결과 재진입을 확인했다. 시안의 전환 5장과 로컬 합성 포털의 방문 화면 2장을 기록했다. 390px 창에서 결과와 두 캡처가 가로 넘침 없이 열렸고, 폼 재진입 후 초안과 새로고침 후 예약이 유지됐다. 독립 검토에서 매일·매주 시간 경계 4건과 공지의 변경 전후 값을 대조했다.

채팅 진입 경로에서 요청·제안·확정 화면 3장을 추가로 촬영했다. 월요일 09:00 제안을 확정하고 채팅과 목록에서 동일 예약의 결과를 다시 열었다. 기존 수동 예약과 같은 저장 함수를 사용한다. 독립 검토로 취소 후 0건·연속 확정 후 1건, 시간 정정 시 원래 작업 유지, 두 진입점의 결과 ID 일치를 확인했다. 로컬 규칙에 대한 한국어 입력·후속 수정 36건과 브라우저에서의 누락 보충·취소·수동 등록도 검증했다.
