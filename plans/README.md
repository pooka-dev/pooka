# POOKA 프로젝트 계획

Apple Silicon Mac 공개를 준비하는 작업자는 **PL-001**에서 시작합니다. 공개를 허용할 사용자 결과, 가장 먼저 할 작업, 병렬로 준비할 서명·계정 작업을 에픽별로 찾을 수 있습니다. 각 태스크의 현재 상태와 검증 기록은 연결된 `agent-work/`에서 관리합니다. [PL-001 공개 역산 계획](001-macos-release/README.md) · [에픽 목록](../agent-work/README.md#에픽)

11월 27일 공개 판단, 사용자 검증과 파일 수락안은 [1127 리포트](reports/daily-report-2026-11-27.html)에 모았습니다.

각 계획의 구현·검토·인수 담당은 [agent-work의 계획별 작업표](../agent-work/README.md#개발계획별-담당-작업)에서 확인합니다.

## 설계 목록

| 계획 번호 | 주제 | 상태 | 다음 결정·확인할 일 |
| --- | --- | --- | --- |
| **PL-001** | [Apple Silicon Mac 일반 공개 역산 계획](001-macos-release/README.md) | 공개 보류 | 빈 프로필의 TXT 보호·복원부터 시작한다. 파일 보호, AI 발신·복원, 예약·포털 복구, 설치·문서·업데이트 에픽의 근거를 같은 서명 후보에서 모아 공개 여부를 판단한다. |
| **PL-002** | [데스크톱 실행·출고 계획](desktop-delivery/README.md) | 초안 | Phase 1 병렬 작업과 대표 업무 E2E, macOS·Windows 설치 기준, Phase 2 OCR·이미지 검증 |
| **PL-003** | [파일 가명 사본과 복원](file-pseudonymization/README.md) | 채택(1단계) | [파일 보호 구현 작업](../agent-work/2611-desktop-first/progress/261126_023_file-pseudonymization.md). F1 방 단위 암호화 금고·F2 사본 내보내기([ADR 0008](../docs/adr/0008-file-pseudonym-copies.md))·F3 폴더 밖 읽기 차단 시험. F4 이미지는 Phase 2, [리서치 기록](file-pseudonymization/f4-image-research.md) |
| **PL-004** | [CLI 에이전트 채팅 기본 경험](agent-chat/README.md) | 채택 | [채팅 구현 작업](../agent-work/2611-desktop-first/progress/261126_022_agent-chat-basics.md). 목적지를 표시한 보내기 버튼, 단계별 가명 처리와 요청 카드, 공급자 권한·effort(기본 자동 모드), 최초·중간 입력 보호, 긴 입력 분할 미리보기. 자동 모드의 CLI 내장 도구(Q12)는 결정 대기 |
| **PL-005** | [pooka 예약](schedule/README.md) | 검토 중 | 새 예약의 기본 시간대(기기 vs BE `UTC`)와 방 작업 탭 이름(`웹 모니터링` vs `웹 예약`). BE의 G1–G8 회신. Phase 1 POOKA 예약 등록·재시작 확인·결과/중단 기록과 하루 단위 동의·방문 화면([만들기](schedule/create.md) · [실행 기록](schedule/runs.md) · [데이터 계약](schedule/contract.md)) |
| **PL-006** | [pooka 디자인 시스템](design-system/README.md) | 채택 | [Orca를 참고한 작업자용 채팅 화면](design-system/README.md#작업자용-채팅-화면)의 방 행 간격·목록 폭·대화 읽기 폭, 좁은 창 복귀를 [디자인 시스템 작업 024](../agent-work/2611-desktop-first/progress/261125_024_design-system.md)에서 확인 |
| **PL-007** | [pooka Zero UI](zero-ui/README.md) | 검토 중 | [현재 화면](current-screens/README.md)과 같은 과업을 수행하며 기본 노출 선택지, 실제 필수 결정과 반복 입력이 얼마나 줄었는지 검증. [네 과업과 교차 리뷰](zero-ui/simplification/README.md) |
| **PL-008** | [Zero UI 반복 입력 간소화](zero-ui/simplification/README.md) | 문서 흐름 채택 · 기타 검토 중 | 단일 XLSX [사본 한 번 수락](zero-ui/simplification/artifact.md#파일을-미리-고치고-한-번에-수락하기)과 [유효 공지 자동 준비](zero-ui/simplification/artifact.md#새-공지-자동-선택과-준비)를 Mac 후보에 포함한다. 나머지 화면 시안은 비교 중이다. |
| **PL-009** | [데스크톱 채팅·예약 가안](zero-ui/desktop/README.md) | 검토 중 | [상단 작업줄 배치](zero-ui/desktop/shell.md)와 이전 B안의 왼쪽 예약을 같은 과업으로 비교. [클릭형 가안](zero-ui/desktop/prototype.html)에서 실패 회차 찾기와 원문 패널 검토 |
| **PL-010** | [CLI 세션 보기](zero-ui/desktop/cli-session.md) | 채택 | 첫 범위 구현. 로그인한 실제 Claude Code·Codex 왕복 확인. [검토 기록](zero-ui/desktop/cli-session-review.md) |
| **PL-011** | [현재 화면 역기획](current-screens/README.md) | 검토 중 | 설치본의 예약 등록·결과 확인과 새 시안 비교. [경로별 배치 제안](current-screens/routes.md) |
| **PL-012** | [pooka 제품 랜딩](landing/README.md) | 채택 | 웹 홈의 제품 소개와 교체 가능한 서비스 사례, 주요 링크와 좁은 화면 검증 |
| **PL-013** | [평가 콘솔](eval-console/README.md) | 검증 | 개발 전용 루프백 평가 및 프로덕션 제외 검증 |
| **PL-014** | [모듈별 벤치마크](module-benchmarks/README.md) | 검증 중 | 오픈소스 후보, 합성 실행과 정답 확인, p50·p95 JSON 및 비교 보고서 |
| **PL-015** | [프로젝트 HTML 보고서](reports/index.html) | 사용 가능 | 작업표·조사·실측·출고 계획의 현재 보고서와 빈 양식. [작성과 갱신](reports/README.md) |

## 계획 번호

한 주제에는 영구 번호 `PL-NNN`을 하나 부여합니다. 이 표가 번호 원장입니다. 새 주제는 표에서 가장 큰 번호에 1을 더한 세 자리 수를 사용합니다. 보류하거나 종료한 계획도 행과 번호를 보존하고, 다음 계획에 그 번호를 다시 쓰지 않습니다. 실행 순서는 PL-001의 선행 조건과 에픽 우선순위에서 확인합니다.

신규 계획은 `plans/<NNN>-<slug>/README.md`에 두고, 기존 계획은 표에 등록된 경로에서 이어갑니다. 작업 태스크 ID는 기존 `YYMMDD_NNN_<slug>` 형식을 씁니다. 계획에 딸린 계약·검토 메모·와이어프레임·실측·보고서 출력물은 상위 계획 번호를 함께 쓰고, 독립적으로 검토·채택할 주제가 생길 때 다음 번호를 등록합니다.

## 시작과 인계

1. 같은 사용자 과업이 표에 있으면 해당 계획을 갱신합니다. 새 계획은 목록에 번호를 등록하고 `plans/<NNN>-<slug>/README.md`에 번호·목표·연결 에픽을 적습니다. 화면 설계는 [검토 절차](../.claude/skills/pooka-ux-plan/SKILL.md)와 [UI/UX 설계 템플릿](_templates/ui-ux-plan.md)을 사용합니다.
2. 사용자가 겪는 상황을 [제품 목표](../docs/product-plan.md#제품-목표)에 비추어 설명하고, [현재 사양](../docs/specs/README.md)이나 실제 화면에서 출발점을 확인합니다. 와이어프레임이나 상태도가 결정에 필요할 때 같은 주제 폴더에 두고 설계안에서 연결합니다.
3. 설계 상태는 `초안`, `검토 중`, `채택`, `보류`로 표시합니다. 합의한 결론과 근거는 설계안에 기록하고, 상태나 다음 질문이 바뀌면 목록을 갱신합니다.
4. 설계와 관련된 [agent-work 태스크](../agent-work/README.md)가 있으면 서로 링크합니다. 여러 태스크에 걸친 흐름은 주 행동을 구현할 태스크에 수용 기준을 두고, 함께 바뀌는 태스크를 연결합니다. 새 구현 범위가 정해지면 `pending/` 태스크에 채택한 흐름과 확인 가능한 완료 조건을 연결합니다. 구현에 착수할 때 태스크를 `progress/`로 옮기고, 동작을 검증한 뒤 현재 사양을 갱신합니다.

> 정기 확인 중 포털 로그인이 풀렸을 때, 사용자가 원래 채팅방으로 돌아와 이어서 실행하는 흐름을 `plans/`에 설계해줘.

## 화면을 확인할 때

실제 채팅의 진입점은 [ChatContainer](../frontend/src/components/chat/chat-container.tsx)이고, 문서 검토와 웹 예약은 [방 작업](../frontend/src/components/workbench/room-workbench.tsx)에서 열립니다. 화면 구성을 비교할 때는 [기존 목업](../frontend/src/app/prototype/)도 참고할 수 있습니다. 목업에서만 가능한 행동은 설계안에 제안으로 기록합니다.
