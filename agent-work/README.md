# agent-work

Claude Code, Codex, Gemini CLI가 같은 파일로 일을 이어갑니다. 세션을 시작할 때 [공용 지침](../AGENTS.md)과 [프로젝트 기획서](../docs/product-plan.md#제품-목표)를 읽고, 해당 에픽·작업 문서에서 현재 상태와 검증 내역을 확인합니다. 작업을 마칠 때는 구현된 동작, 예외, 결정, 검증을 남깁니다.

## 에이전트 진입 파일

저장소 루트에서 세션을 시작합니다. 프로젝트 공통 규칙은 `AGENTS.md`에서 관리합니다.

| 클라이언트 | 공용 지침을 읽는 경로 |
| --- | --- |
| Codex | [AGENTS.md](../AGENTS.md)를 직접 읽음. [Codex 문서](https://learn.chatgpt.com/docs/agent-configuration/agents-md) |
| Claude Code | [CLAUDE.md](../CLAUDE.md)의 `@AGENTS.md`로 가져옴. [Claude Code 문서](https://code.claude.com/docs/en/memory#share-one-file-with-other-coding-tools) |
| Gemini CLI | [GEMINI.md](../GEMINI.md)의 `@./AGENTS.md`로 가져옴. [Gemini CLI 문서](https://geminicli.com/docs/cli/gemini-md/#modularize-context-with-imports) |

## 에픽

[프로젝트 로드맵](roadmap.md)에서 모듈의 다음 완료 조건과 관련 태스크를 찾습니다. 검증 결과나 의존성이 바뀌면 [갱신 방법](roadmap.md#갱신-방법)에 따라 태스크와 로드맵에 반영합니다.

화면·사용자 흐름 설계는 [설계 목록](../plans/README.md)에서 찾습니다. 구현 태스크에는 해당 설계안과 수용 기준을 연결하고, 설계안에서도 그 태스크로 돌아올 수 있게 합니다.

| 에픽 | 범위 |
| --- | --- |
| [1 · 파일 보호](2611-release-file-protection/README.md) | 새 프로필의 첫 TXT와 지원 형식별 독립 보호·복원 판정 |
| [2 · AI 입출력](2611-release-agent-io/README.md) | 이름·연락처를 유지하는 답변, 클라이언트별 실계정 승인·중단·저장 |
| [3 · 예약·포털 복구](2611-release-schedule-recovery/README.md) | 물리 절전과 실제 포털 로그인 만료에서 같은 회차를 한 번 재개 |
| [4 · Mac 설치·문서·공개 판정](2611-release-macos/README.md) | 서명·공증한 후보 고정, 문서·업데이트 복구와 대표 업무를 거친 공개 결정 |
| [2611-desktop-first](2611-desktop-first/README.md) | 한 채팅방에서 자료를 읽고 Office 문서를 확정하는 로컬 전용 데스크톱 앱. macOS 설치본과 기기 내 웹 모니터링을 검증 |

[PL-001 공개 역산 계획](../plans/001-macos-release/README.md)에서 에픽 간 선행 조건과 첫 작업을 확인한다. 기존 데스크톱·백엔드 구현 내역은 [v1 진행 체크포인트](2611-desktop-first/v1-checkpoints.md)에서 확인합니다.

## 구조

```text
agent-work/
  <YYMM-epic>/       README.md에 목표, 배경, 작업 표, 백로그, 회고
    pending/        계획을 적었고 구현 착수 전인 작업
    progress/       구현 또는 검증 중인 작업
    done/           출고 검증과 커밋을 마친 작업
    drop/           사유를 기록하고 폐기한 작업
  misc/             에픽에 속하지 않는 단발 작업
  manual-task/      사람이 수행하는 작업
  archive/<epic>/   회고를 마친 에픽
  _templates/       epic.md, task.md, manual-task.md
```

[에픽 템플릿](_templates/epic.md)과 [작업 템플릿](_templates/task.md)을 복사해 시작합니다. 작업 파일명은 `YYMMDD_NNN_<slug>.md`이며 frontmatter의 `id`와 일치시킵니다. 날짜 안의 다음 번호는 기존 작업을 확인해 정합니다. 에픽의 작업 표도 파일의 위치와 `status`에 맞춰 갱신합니다.

## 진행과 출고

1. 목표·범위·완료 조건을 `pending` 작업에 기록합니다. 구현에 착수하면 `progress/`로 옮기고 `status`와 `started-at`을 갱신합니다. 단발 작업은 `misc/` 안에서 같은 상태를 frontmatter에 기록합니다.
2. 변경에 해당하는 로컬 검증을 실행합니다. 성공·실패·건너뛴 검증을 명령과 근거로 남깁니다.
3. 구현과 독립된 리뷰 세션에서 완료 조건, 실패 경로, 기존 기능 회귀를 확인합니다. 수정이 필요한 항목은 반영하고 해당 검증을 다시 실행합니다. 차단 항목이 해소되면 날짜와 리뷰 결과를 기록합니다.
4. 작업 본문을 `최종 사양`, `예외 케이스`, `결정`, `검증` 네 절로 정리합니다. 실제 동작은 [현재 사양](../docs/specs/README.md)에, 장기 제약을 바꾸는 결정은 [ADR](../docs/adr/README.md)에 반영합니다. 변경할 사양이나 ADR이 없다면 해당 필드에 이유를 적습니다.
5. 사용자가 커밋을 요청한 경우 작업 범위의 변경과 기록을 한 커밋에 담습니다. 작업을 `done/`으로 옮기고 `status: done`과 `completed-at`을 기록한 뒤 커밋합니다. 커밋 요청을 받기 전에는 검증 결과를 남긴 채 `progress`로 둡니다. 배포는 별도 작업입니다.

폐기할 때는 `drop/`으로 옮기고 `status: drop`과 `drop-reason`을 기록합니다. 에픽의 모든 작업이 `done` 또는 `drop`이면 회고를 적고 에픽을 `archive/`로 옮깁니다. 파일을 이동할 때 에픽 표와 관련 링크를 함께 갱신합니다.

## 이 저장소의 검증 명령

| 변경 | 실행 위치와 명령 |
| --- | --- |
| 백엔드 | 루트에서 `make lint`, `make test` |
| 프런트엔드 | `frontend/`에서 `npm run lint`, `npm run type-check`, `npm run test:run` |
| 빌드 또는 사용자 흐름 | `frontend/`에서 `npm run build`, 테스트 서버·계정을 준비한 뒤 `npm run test:e2e` |
| 파서와 산출물 | 바뀐 런타임을 `make officecli`, `make kordoc`, `make archify` 중 해당 명령으로 준비하고 실제 파일이나 샘플로 동작 확인 |
| 문서와 작업 기록 | 루트에서 `git diff --check`, Markdown 링크와 작업 상태 확인 |

환경 제약으로 검증 범위가 줄어들면 해당 작업에 명령, 제한 사항, 확인한 범위를 기록합니다. 독립 리뷰가 필요한 작업은 리뷰 결과가 남을 때까지 `progress`에 둡니다.

## 사람이 수행하는 작업

콘솔에서 발급하는 인증서나 계정 설정처럼 사람이 해야 하는 일은 [수동 작업 템플릿](_templates/manual-task.md)으로 `manual-task/`에 기록합니다. 파일은 그대로 두고 `pending → in-progress → done`으로 상태만 바꿉니다. 시크릿은 키 이름과 저장 위치만 기록합니다.
