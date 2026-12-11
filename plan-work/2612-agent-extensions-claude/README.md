# 실행기 확장 기능 — Claude 안

- **상태** 진행 중
- **시작일** 2026-12-11
- **작성** Claude (claude-opus-5-5). 다른 에이전트의 안과 비교하기 위한 문서다. 합칠 때 출처를 구분한다.
- **플레이북** 탐색 (새 문제, 아직 무엇을 만들지 정하지 않음)

## 목표

다음 버전에서 POOKA가 Claude Code·Codex·Antigravity·API 키 실행기의 스킬, 커넥터(MCP), 플러그인, 아티팩트, 권한, 워크스페이스를 어디까지, 어떤 순서로, 어떤 보안 경계 안에서 제공할지 정하고 개발 작업으로 넘긴다. 핵심 화면·흐름 사양(`261211_P01_extensions-ui`)은 독립 검토 6회를 통과해 개발 작업(`261211_001_extensions-ui-and-workspace`)으로 핸드오프 완료했다.

## 배경

- [브리프](brief.md)
- [POOKA 확장 기능 현황 조사](../inputs/261211_research_pooka-extension-surface_claude.md)
- [공개 자료 조사: 스킬·플러그인·MCP·아티팩트](../inputs/261211_research_agent-extensions_claude.md)
- [Gemini 안과 비교](compare-gemini.md)
- [남은 결정: 선택지와 추천 (결정 완료)](open-questions.md)
- [4단계 브리프: React·스크립트 결과물](brief-phase4-artifacts.md) · [게시 대상 조사 (게시는 PD-61로 제외)](../inputs/261211_research_artifact-publish-targets_claude.md)
- [화면 목업](mockups/extensions-ui.html) · [문구 표 (한국어·영어)](copy-ko-en.md) · [구현 E2E 확인 (2026-12-11)](e2e/261211-e2e-report.md)
- 개발 핸드오프: [agent-work/2612-agent-extensions/README.md](../../agent-work/2612-agent-extensions/README.md)
- 제약: ADR 0002, 0004, 0021, 0028, 0033, 0034, `docs/specs/protected-runtime.md`

## 체크포인트 (탐색 플레이북)

| 단계 | 상태 | 근거 |
| --- | --- | --- |
| 1. 근거 목록 | 완료 | 위 조사 두 건 (2026-12-11) |
| 2. 브리프 | 완료 (초안) | [brief.md](brief.md) |
| 3. 빈칸 질문 | 완료 (3라운드) | PD-01~16 모두 확정 (PD-05는 PD-09로 대체) |
| 4. 후보를 백로그로 | 완료 (초안) | 아래 백로그 |
| 5. 다음 기획 작업 고르기 | 완료 | 사용자 요청으로 화면·흐름 사양(P01) 착수 |

## 기획 작업

| ID | 제목 | 상태 | 넘긴 개발 작업 |
| --- | --- | --- | --- |
| [261211_P01_extensions-ui](done/261211_P01_extensions-ui.md) | 확장 기능 화면·흐름 사양 (Claude 안) | done | [261211_001_extensions-ui-and-workspace](../../agent-work/2612-agent-extensions/261211_001_extensions-ui-and-workspace.md) |
| [261211_P02_extensions-e2e-rework](done/261211_P02_extensions-e2e-rework.md) | 확장 기능 E2E 결함 재작업과 대화 폴더 이름 규칙 | done | [261211_002_extensions-e2e-rework](../../agent-work/2612-agent-extensions/261211_002_extensions-e2e-rework.md) |
| [261211_P03_extension-usage-events](done/261211_P03_extension-usage-events.md) | 확장 기능 사용 지표 이벤트 (ADR 0022 범위) | done | [261211_004_extension-usage-events](../../agent-work/2612-agent-extensions/261211_004_extension-usage-events.md) |
| [261211_P04_script-artifacts](done/261211_P04_script-artifacts.md) | React·스크립트 결과물 | done | [261211_005_script-artifacts](../../agent-work/2612-agent-extensions/261211_005_script-artifacts.md) |

## 백로그

순서는 PD-09에서 확정했다. 첫 번째 가치는 최소 기능, 서버는 최대 자동화다.

- [x] 0~4단계 핵심 화면·흐름 및 워크스페이스(`공통 도구 게이트웨이·권한 5단계`, `동봉 스킬·동봉 도구`, `아티팩트·내보내기`, `커넥터(MCP)·자동 감지·한 칸 추가`, `플러그인 가져오기`, `설정 → 확장`): [261211_P01_extensions-ui](done/261211_P01_extensions-ui.md) 완료 → [261211_001_extensions-ui-and-workspace](../../agent-work/2612-agent-extensions/261211_001_extensions-ui-and-workspace.md) 핸드오프
- [x] **4단계 후속 — React·스크립트 결과물** ([4단계 브리프](brief-phase4-artifacts.md))
  - [x] P04 React·스크립트 결과물(PD-11, PD-58, PD-59, PD-62~68): [261211_P04_script-artifacts](done/261211_P04_script-artifacts.md) 완료 → [261211_005_script-artifacts](../../agent-work/2612-agent-extensions/261211_005_script-artifacts.md) 핸드오프
  - [x] ~~결과물 게시(PD-16)~~: 사양에서 제외(PD-61, 클라우드 연동이 무거움). 근거 [게시 대상 조사](../inputs/261211_research_artifact-publish-targets_claude.md)
- [x] **사용 지표 이벤트** (ADR 0022 범위): [261211_P03_extension-usage-events](done/261211_P03_extension-usage-events.md) 완료 → [261211_004_extension-usage-events](../../agent-work/2612-agent-extensions/261211_004_extension-usage-events.md) 핸드오프 (PD-50~56)
- [ ] 다음 버전 이후: 오케스트레이션(Orca식 작업 분배), 팀 배포, 공식 플러그인 카탈로그, Archify

## 회고

<!-- 종료 시 작성 -->
