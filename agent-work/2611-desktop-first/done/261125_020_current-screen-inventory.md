---
id: 261125_020_current-screen-inventory
date: 2026-11-25
task: current-screen-inventory
epic: 2611-desktop-first
status: done
completed-at: 2026-11-26
related-code: [frontend/src/components/chat/chat-container.tsx, frontend/src/components/workbench/room-workbench.tsx, frontend/src/app/prototype/page.tsx]
spec: [plans/current-screens/README.md]
adr: 현재 화면을 기록하는 설계 작업이라 ADR을 바꾸지 않음
review: 2026-11-25 독립 화면·소스 대조 완료. 구독 CLI 감지의 촬영 조건, 슬래시 명령 연결 범위, OAuth 콜백의 복귀 위치를 반영함
acceptance:
  - 현재 실행 화면을 실제 캡처하고 사용자 행동과 상태 전환을 기록한다
  - 데스크톱 실화면, 소스 웹 경로, 시연용 목업의 범위를 구분해 다음 설계의 기준으로 삼는다
links: [261125_023_zero-ui-workspace]
---

# 현재 화면 역기획

## 최종 사양

[설계안](../../../plans/current-screens/README.md)과 [화면 갤러리](../../../plans/current-screens/gallery.html)에 실제 설치본 21장, 독립 목업 5장, 웹 경로 29장을 기록했다. 소스의 페이지 파일 30개는 [경로 목록](../../../plans/current-screens/routes.md)에 대응시켰다. 데스크톱 실화면, 소스 웹 경로, 시연용 목업을 따로 구분한다.

## 예외 케이스

- 실제 구독 모델 실행, 포털 로그인 인계, Windows 화면은 촬영하지 않았다. 후속 검증 대상이다.

## 결정

- 코드는 바꾸지 않았다. 이 기록은 [023 Zero UI](../progress/261125_023_zero-ui-workspace.md)의 비교 기준이다.
- 방 재진입 시 승인 대기 문서와 다음 예약을 어디에 보여 줄지는 023의 미결 질문으로 옮겼다.

## 검증

- 합성 문서로 B4 변경·승인·복원과 수식 보존을 확인했다. 예약 중지·시각 변경 후 재시작, 작업 패널의 포커스 복귀, 방 보관·복원을 관찰했다.
- 이미지 디코딩과 상대 링크를 검사했고 로컬 브라우저에서 갤러리를 열었다.
- 2026-11-25 독립 리뷰에서 화면과 소스를 대조했다. 지적에 따라 구독 CLI 감지의 촬영 조건, 슬래시 명령 연결 범위, OAuth 콜백의 복귀 위치를 기록에 반영했다.
