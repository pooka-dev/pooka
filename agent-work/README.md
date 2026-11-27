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

## 개발계획별 담당 작업

2026-11-27 기준, [계획 번호 원장](../plans/README.md)의 15개 주제와 해당 작업의 완료 조건을 대조했다. 각 행에서 실제 작업 파일을 열면 현재 상태와 체크포인트를 볼 수 있다. 계획의 채택 범위나 작업 위치가 바뀌면 같은 변경에서 이 표와 담당 작업의 완료 조건을 갱신한다.

| 개발계획 | 구현·검토·인수 담당 작업 | 이번 범위와 남은 결정 |
| --- | --- | --- |
| [PL-001 Mac 공개](../plans/001-macos-release/README.md) | [첫 TXT](2611-release-file-protection/pending/261127_021_first-file-protection.md) · [후보 고정](2611-release-macos/pending/261127_027_signed-candidate.md) · [최종 판정](2611-release-macos/pending/261127_030_release-decision.md) | 021–030 네 에픽의 결과를 같은 후보에서 확인한다. 공개 보류. |
| [PL-002 데스크톱 출고](../plans/desktop-delivery/README.md) | [Mac](2611-desktop-first/progress/261125_004_macos-desktop-release.md) · [Windows](2611-desktop-first/pending/261126_005_windows-desktop-release.md) · [Phase 2 이미지](2611-desktop-first/progress/261127_015_image-prompt-masking.md) · [페이즈 목업](2611-desktop-first/done/261127_020_phase-mocks.md) | Mac의 [한글 근거 → Word 사본](2611-desktop-first/pending/261126_002_protected-docx-output.md)은 [문서 인수](2611-release-macos/pending/261127_028_document-acceptance.md)에서 확인한다. Windows 8 GB와 한국어 이미지의 독립 품질은 후속 검증이다. |
| [PL-003 파일 가명 사본](../plans/file-pseudonymization/README.md) | [파일 구현](2611-desktop-first/progress/261126_023_file-pseudonymization.md) · [첫 설치](2611-release-file-protection/pending/261127_021_first-file-protection.md) · [형식별 인수](2611-release-file-protection/pending/261127_022_format-qualification.md) | Phase 1 여섯 형식의 보호·복원, 독립 표본 품질과 원값 잔여를 판정한다. |
| [PL-004 CLI 채팅](../plans/agent-chat/README.md) | [채팅 구현](2611-desktop-first/progress/261126_022_agent-chat-basics.md) · [로컬 실행기](2611-desktop-first/progress/261127_009_local-runtime-stage-integration.md) · [실계정 인수](2611-release-agent-io/pending/261127_024_cli-release-roundtrip.md) | 최초·지원 후속·긴 입력과 취소 후 저장을 시험한다. 자동 모드의 내장 도구 범위(Q12)는 결정 대기다. |
| [PL-005 POOKA 예약](../plans/schedule/README.md) | [인식·등록](2611-desktop-first/progress/261127_013_schedule-task-registration.md) · [회차 실행](2611-desktop-first/progress/261127_012_schedule-worker-assembly.md) · [당일 동의·방문 근거](2611-desktop-first/progress/261126_020_daily-summary-consent.md) · [포털 재개](2611-release-schedule-recovery/pending/261127_026_portal-resume.md) | 채택한 반복 업무와 놓친 회차를 POOKA에서 처리한다. 하루 보기 등 G1–G8의 제품/API 제안은 결정별로 추적한다. |
| [PL-006 디자인 시스템](../plans/design-system/README.md) | [작업방·Orca 반영](2611-desktop-first/progress/261125_024_design-system.md) · [Mac 사용성 인수](2611-release-macos/pending/261127_029_update-recovery.md) | 행 간격·목록 폭·읽기 폭의 개발용 설치본 근거와 실제 IME·보조기기 인수를 구분한다. |
| [PL-007 Zero UI](../plans/zero-ui/README.md) | [화면 비교](2611-desktop-first/progress/261125_023_zero-ui-workspace.md) · [사용자 검증](2611-desktop-first/progress/261127_018_user-journey-verification.md) | 현행 화면에서 네 과업의 결정·이동·재입력을 측정한다. 시안은 비교 중이다. |
| [PL-008 반복 입력과 파일 수락](../plans/zero-ui/simplification/README.md) | [사본 준비](2611-desktop-first/progress/261127_005_document-proposal-stage.md) · [수락·재시도](2611-desktop-first/progress/261127_006_document-publication-stage.md) · [문서 화면](2611-desktop-first/progress/261125_013_agent-pipeline-frontend.md) · [설치본 인수](2611-release-macos/pending/261127_028_document-acceptance.md) | Mac 후보에 단일 XLSX 수락과 자동 공지 선택을 채택했다. 012·030에서 유효 공지, 불명확할 때의 사용자 선택, 고정값 예약을 확인한다. 여러 파일 일괄 수락은 후속 제안이다. |
| [PL-009 채팅·예약 배치](../plans/zero-ui/desktop/README.md) | [설치본·시안 비교](2611-desktop-first/progress/261125_023_zero-ui-workspace.md) · [체크리스트 검증](2611-desktop-first/progress/261127_019_desktop-checklist-cycle.md) | 상단 작업줄과 왼쪽 예약 배치는 가안이다. 이미 확인한 예약 회차 결과와 별도로 비교한다. |
| [PL-010 CLI 세션 보기](../plans/zero-ui/desktop/cli-session.md) | [읽기 전용 패널](2611-desktop-first/done/261126_010_cli-session-view.md) · [수동 실계정 시험](manual-task/261126_012_native-cli-round-trip.md) · [동일 후보 재검증](2611-release-agent-io/pending/261127_024_cli-release-roundtrip.md) | 패널 첫 범위는 완료 기록이 있다. 다시 열 때 추가 실행 0건은 후보에서 확인한다. |
| [PL-011 현재 화면 역기획](../plans/current-screens/README.md) | [설치본 화면 기록](2611-desktop-first/done/261125_020_current-screen-inventory.md) · [새 시안과 비교](2611-desktop-first/progress/261125_023_zero-ui-workspace.md) | 기준 화면 기록은 완료했다. 화면 재배치는 비교 결과에 따라 결정한다. |
| [PL-012 앱 저장소 웹 홈](../plans/landing/README.md) | [제품 랜딩](2611-desktop-first/done/261125_026_product-landing.md) | 앱 저장소의 한·영 홈과 사례 탭은 완료 기록이 있다. 별도 랜딩 저장소의 작업은 해당 저장소에서 관리한다. |
| [PL-013 개발 평가 콘솔](../plans/eval-console/README.md) | [평가 콘솔](2611-desktop-first/done/261127_014_eval-console-backend.md) · [평가 계약](2611-desktop-first/done/261126_011_stage-eval-contracts.md) | 개발 루프백과 평가 CLI 대조는 완료 기록이 있다. |
| [PL-014 모듈 벤치마크](../plans/module-benchmarks/README.md) | [후보 조사·실측 도구](2611-desktop-first/done/261127_016_module-benchmarks.md) · [OCR 품질](2611-desktop-first/progress/261127_015_image-prompt-masking.md) · [Windows 자원](2611-desktop-first/pending/261126_004_windows-light-pii-gateway.md) | 측정 도구와 첫 실측은 완료했다. 라이브러리 교체와 미측정 후보는 별도 판단이다. |
| [PL-015 HTML 보고서](../plans/reports/index.html) | [공통 양식과 생성기](2611-desktop-first/done/261127_017_html-report-templates.md) | 작업표·조사·실측·출고 양식 네 종류는 완료 기록이 있다. 자료를 갱신하면 HTML을 다시 생성한다. |

번호가 없는 백엔드 세부 작업은 [025 모듈별 실행표](2611-desktop-first/progress/261125_025_agent-stage-apis.md#백엔드-모듈별-실행-태스크)에 모았다. 공용 계약, Excel·한글 읽기, 엔티티, 마스킹, 로컬 실행기, 제안·게시, 웹 수집·비교, 예약 인식·실행, SQLite 저장의 담당 작업과 합성·제품 E2E를 찾을 수 있다. [Phase 1·2 결정 원장](roadmap-decisions.md)에는 채택한 항목과 제품 선택이 남은 항목을 기록한다.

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
