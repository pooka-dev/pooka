---
id: 261125_014_assistant-ui-prototype
date: 2026-11-25
task: assistant-ui-prototype
epic: 2611-desktop-first
status: progress
started-at: 2026-11-25
related-code:
  - frontend/src/app/prototype/
  - frontend/src/app/api/prototype/agent/
  - frontend/src/components/prototype/
  - frontend/src/middleware.ts
spec: 기존 제품 동작과 분리한 시연 화면이므로 별도 제품 사양을 추가하지 않음
adr: 데스크톱 프런트엔드 구현 결정에 앞서 화면과 상호작용을 검증
review: 2026-11-25 독립 리뷰 후 실행 중 채팅방 이동과 AG-UI 도구 결과 표시를 수정하고 브라우저에서 확인
acceptance:
  - 채팅방 목록, 대화, 채팅방별 예약 실행을 한 화면에서 확인한다
  - 반복 주기, 요일, 시간, 실행 여부를 조정하고 다음 실행 시각을 확인한다
  - 모의 AG-UI 실행과 채팅 응답을 확인하고 Excel 변경안의 근거를 열어 확정한다
links: [261125_010_chat-room-web-monitoring, 261125_013_agent-pipeline-frontend]
---

# assistant-ui 채팅 및 예약 실행 목업

## 최종 사양

프런트엔드 개발 서버의 `/prototype`에서 채팅방 탐색, assistant-ui 대화, 예약 실행 패널을 사용한다. 좁은 화면에서는 채팅방과 예약을 각각 패널로 연다. 예약 주기·요일·시간·활성화와 실행 기록은 채팅방별로 관리한다. Excel 변경안에서 셀별 수정 내용, 모의 출처, 검토 및 확정을 시연한다.

## 예외 케이스

- 출처가 비어 있는 채팅방에서는 지금 실행을 비활성화한다. 채팅 메시지는 계속 보낼 수 있다.
- 실행을 취소하거나 도중에 채팅방을 이동하면 해당 실행을 취소 상태로 기록한다.
- 화면을 새로고침하면 시연 데이터를 초기화한다. 다음 실행은 고정된 예시 날짜를 기준으로 계산한다.

## 결정

- 기존 shadcn 컴포넌트를 사용한다. assistant-ui 런타임은 목업의 Next.js API로부터 AG-UI 이벤트를 받는다.
- 실행 기록과 문서 내용은 시연용이며 변경안 확정은 목업의 상태에 반영한다. 브라우저, 외부 모델, 예약 작업, 파일 저장 연결은 [010](../progress/261125_010_chat-room-web-monitoring.md)과 [013](../progress/261125_013_agent-pipeline-frontend.md)의 구현 범위에서 검토한다.

## 검증

- `npm run type-check`와 변경 파일 ESLint를 통과했다. `npm run lint`는 오류 0개와 기존 파일 경고 26개를 보고했다.
- `npm run test:run`에서 55개 테스트가 통과했다.
- `npm run build`에서 `/prototype`과 `/api/prototype/agent`의 빌드를 확인했다.
- Playwright Chromium에서 출처 열기와 Excel 변경안 확정, 예약 주기·시간·활성화 변경, 수동 AG-UI 실행과 기록, 응답 중지, 실행 중 채팅방을 이동한 경우의 취소 기록, 대화 이력과 새 대화, 모바일 패널을 확인했다.
- 독립 리뷰에서 서울 시간 기준 예약 계산 다섯 사례와 AG-UI 실행 수명주기를 확인했다.

## 2026-11-26 야간 진행

작업별 결과와 결정 필요 사항: [야간 진행 결과](../reports/261126-overnight/261125_014_assistant-ui-prototype.md)
