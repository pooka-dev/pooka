---
id: 261125_020_current-screen-inventory
date: 2026-11-25
task: current-screen-inventory
epic: 2611-desktop-first
status: pending
related-code: [frontend/src/components/chat/chat-container.tsx, frontend/src/components/workbench/room-workbench.tsx, frontend/src/app/prototype/page.tsx]
spec: [plans/current-screens/README.md]
review: 2026-11-25 독립 화면·소스 대조 완료. 구독 CLI 감지의 촬영 조건, 슬래시 명령 연결 범위, OAuth 콜백의 복귀 위치를 반영함
acceptance:
  - 현재 실행 화면을 실제 캡처하고 사용자 행동과 상태 전환을 기록한다
  - 데스크톱 실화면, 소스 웹 경로, 시연용 목업의 범위를 구분해 다음 설계의 기준으로 삼는다
---

# 현재 화면 역기획

[설계안](../../../plans/current-screens/README.md)과 [화면 갤러리](../../../plans/current-screens/gallery.html)에 실제 설치본 21장, 독립 목업 5장, 웹 경로 29장을 기록했다. 소스의 페이지 파일 30개는 [경로 목록](../../../plans/current-screens/routes.md)에 대응시켰다.

합성 문서로 B4 변경·승인·복원과 수식 보존을 확인했고, 예약 중지·시각 변경 후 재시작, 작업 패널의 포커스 복귀, 방 보관·복원을 관찰했다. 이미지 디코딩과 상대 링크를 검사했고 로컬 브라우저에서 갤러리를 열었다. 실제 구독 모델 실행과 포털 로그인 인계, Windows 화면은 후속 검증 대상이다.

다음 결정은 방 재진입 시 승인 대기 문서와 다음 예약을 어디에 보여 줄지다. 기획 검토 상태로 유지한다.

## 2026-11-26 야간 진행

작업별 결과와 결정 필요 사항: [야간 진행 결과](../reports/261126-overnight/261125_020_current-screen-inventory.md)
