---
id: 261127_007_desktop-first-use
date: 2026-11-27
task: desktop-first-use
epic: 2611-desktop-first
status: done
started-at: 2026-11-27
completed-at: 2026-11-27
related-code: [frontend/src/components/chat/chat-empty-state.tsx, frontend/src/components/chat/chat-container.tsx, frontend/src/components/workbench/room-workbench.tsx, frontend/e2e/workbench.spec.ts]
spec: [docs/specs/desktop-runtime.md]
adr: 기존 사용자 확인과 로컬 방 데이터 경계 적용
review: 2026-11-27 독립 검토에서 작업대 진입과 포커스·사용자 확인 검증
acceptance:
  - 빈 채팅에서 한글 문서와 Excel 변경을 설명하고 기존 문서 작업대를 한 번에 연다
  - 바로가기는 채팅 전송이나 작업 방 생성을 자동으로 실행하지 않는다
  - 마우스와 키보드로 열고 닫으며 기존 방 작업 진입과 채팅 입력을 계속 사용할 수 있다
links: [261127_004_prerelease-feedback, 261125_013_agent-pipeline-frontend]
---

# 빈 채팅의 문서 작업 진입

## 목표

처음 열린 채팅 화면에서 한글 공지를 근거로 Excel 변경을 검토하는 작업대를 찾을 수 있게 한다. [프리릴리즈 피드백](../done/261127_004_prerelease-feedback.md)

## 결정

| 선택지 | 선택과 이유 |
| --- | --- |
| 빈 채팅에 제품 업무를 설명하고 기존 작업대를 여는 기본 행동을 제공 | **채택.** 현재 채팅과 작업대를 그대로 연결하고 방 생성은 작업대의 기존 사용자 확인으로 진행한다. |
| 첫 실행 전체 화면 투어 | 실습 전 단계가 늘어난다. 현재 릴리즈 가이드에서 합성 자료와 더 긴 안내를 제공한다. |
| 초기 메시지를 자동 실행하거나 예제 방을 미리 생성 | 사용자가 먼저 작업과 입력을 고르는 기존 흐름을 유지한다. |

## 완료 조건

- [x] 빈 화면에서 문서 작업대를 열고 키보드로 닫은 뒤 시작 버튼으로 포커스를 돌린다.
- [x] 기존 **방 작업** 버튼과 문서 회귀를 통과한다.
- [x] 변경한 설치 후보의 첫 화면을 확인한다.

## 최종 사양

빈 채팅은 한글 공지의 원문 근거로 Excel 변경을 검토하고 확정하는 흐름을 안내한다. **문서 작업 열기**와 하단 **방 작업**은 같은 작업대를 연다. 방 생성과 메시지 전송은 각각의 사용자 동작으로 실행한다. [데스크톱 사양](../../../docs/specs/desktop-runtime.md)

## 예외 케이스

작업대가 닫힐 때 열었던 버튼에 포커스를 돌린다. 화면 내용이 바뀌어 버튼이 사라진 경우 하단 **방 작업**에 포커스를 둔다.

## 검증

- 프런트 타입 검사, 변경 파일 ESLint, 단위 68개 및 Chromium 작업대 4개 통과. 중앙·하단 진입과 키보드로 닫은 뒤 복귀, 명시적 방 생성 전 빈 방 목록을 검증했다.
- RC 2 DMG를 마운트해 첫 화면에서 **문서 작업 열기**로 방을 만들고 심은 HWP 근거로 Excel 승인을 확인했다. [RC 2 배포 기록](../progress/261127_009_private-rc2.md)
