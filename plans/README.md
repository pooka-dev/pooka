# pooka UI/UX 설계

화면을 바꾸기 전에 사용자가 어느 시점에 무엇을 판단하고, 다음 행동을 어떻게 찾는지 설계하는 공간입니다. 새 주제를 시작하거나 기존 설계를 이어갈 때 이 목록부터 확인합니다. 에이전트의 작성·검토 절차는 [pooka UI/UX 설계 스킬](../.claude/skills/pooka-ux-plan/SKILL.md)에 있습니다.

## 설계 목록

주제별로 설계안과 다음에 검토할 결정을 연결합니다.

| 주제 | 설계 상태 | 다음 결정 |
| --- | --- | --- |
| [pooka 제품 랜딩](landing/README.md) | 채택 | 웹 홈의 제품 소개와 교체 가능한 서비스 사례, 주요 링크와 좁은 화면 검증 |
| [pooka 디자인 시스템](design-system/README.md) | 채택 · v2 검토 중 | v2 업무용 밀도와 짝수 단위의 독립 검토. 이후 [교차 리뷰와 개정 기록](design-system/review.md)을 바탕으로 채팅·방 작업 대표 흐름에서 공용 토큰과 검증 기준 적용 |
| [데스크톱 채팅·예약 가안](zero-ui/desktop/README.md) | 검토 중 | [클릭형 가안](zero-ui/desktop/prototype.html)에서 상단 작업 전환, 실패 회차 찾기와 원문 패널 검토. [배치와 높이 기준](zero-ui/desktop/shell.md) |
| [pooka Zero UI](zero-ui/README.md) | 검토 중 | [현재 화면](current-screens/README.md)과 같은 과업을 수행하며 기본 노출 선택지, 실제 필수 결정과 반복 입력이 얼마나 줄었는지 검증. [네 과업과 교차 리뷰](zero-ui/simplification/README.md) |
| [예약 하루 보기와 회차 데이터 계약](schedule-timeline/README.md) | 초안 | BE와 G1–G8(전체 방 목록, 기간별 회차, 회차 시각·단계·실패 근거, 상태 값 고정) 수용 여부와 필드 이름 회신. 개발 갤러리 `#day`에서 합성 데이터로 확인 |
| [예약시간 · 프롬프트 · 결과](schedule-prompt-result/README.md) | 검토 중 | 새 예약과 채팅 제안에서 같은 방의 결과로 돌아가는 흐름 검토 |
| [평가 콘솔](eval-console/README.md) | 초안 | 개발 전용 `/dev/eval`에서 v1 평가 사례를 실행하고 불일치 경로를 확인. 식별 열 승인 화면 다음에 구현 |
| [현재 화면 역기획](current-screens/README.md) | 검토 중 | 설치본의 예약 등록·결과 확인과 새 시안 비교 |

## 시작과 인계

1. 같은 사용자 과업을 다루는 설계안이 있으면 그 문서를 갱신합니다. 새 주제는 `plans/<slug>/README.md`에 [UI/UX 설계 템플릿](_templates/ui-ux-plan.md)을 복사해 시작합니다. 예를 들어 예약 로그인 복구를 다루는 폴더 이름은 `scheduled-login-recovery`입니다.
2. 사용자가 겪는 상황을 [제품 목표](../docs/product-plan.md#제품-목표)에 비추어 설명하고, [현재 사양](../docs/specs/README.md)이나 실제 화면에서 출발점을 확인합니다. 와이어프레임이나 상태도가 결정에 필요할 때 같은 주제 폴더에 두고 설계안에서 연결합니다.
3. 설계 상태는 `초안`, `검토 중`, `채택`, `보류`로 표시합니다. 합의한 결론과 근거는 설계안에 기록하고, 상태나 다음 질문이 바뀌면 목록을 갱신합니다.
4. 설계와 관련된 [agent-work 태스크](../agent-work/README.md)가 있으면 서로 링크합니다. 여러 태스크에 걸친 흐름은 주 행동을 구현할 태스크에 수용 기준을 두고, 함께 바뀌는 태스크를 연결합니다. 새 구현 범위가 정해지면 `pending/` 태스크에 채택한 흐름과 확인 가능한 완료 조건을 연결합니다. 구현에 착수할 때 태스크를 `progress/`로 옮기고, 동작을 검증한 뒤 현재 사양을 갱신합니다.

> 정기 확인 중 포털 로그인이 풀렸을 때, 사용자가 원래 채팅방으로 돌아와 이어서 실행하는 흐름을 `plans/`에 설계해줘.

## 화면을 확인할 때

실제 채팅의 진입점은 [ChatContainer](../frontend/src/components/chat/chat-container.tsx)이고, 문서 검토와 웹 예약은 [방 작업](../frontend/src/components/workbench/room-workbench.tsx)에서 열립니다. 화면 구성을 비교할 때는 [기존 목업](../frontend/src/app/prototype/)도 참고할 수 있습니다. 목업에서만 가능한 행동은 설계안에 제안으로 기록합니다.
