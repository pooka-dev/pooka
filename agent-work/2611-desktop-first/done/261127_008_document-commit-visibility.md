---
id: 261127_008_document-commit-visibility
date: 2026-11-27
task: document-commit-visibility
epic: 2611-desktop-first
status: done
started-at: 2026-11-27
completed-at: 2026-11-27
related-code: [backend/app/api/routes/v1/documents.py, backend/tests/test_document_workflow.py, backend/.pre-commit-config.yaml, desktop/smoke.cjs, .github/workflows/desktop-package.yml]
spec: [docs/specs/document-review.md]
adr: 로컬 SQLite 트랜잭션 경계 유지
review: 2026-11-27 독립 검토에서 문서 범위의 세션과 승인·재조회 회귀 확인
acceptance:
  - 문서 변경 API가 저장 확정을 성공 응답 전에 완료한다
  - 성공 응답 직후의 현재 확정본 조회를 기존 동작대로 검증한다
  - 설치본에서 승인 응답부터 파일 조회까지 검증하고 실패 원인을 구분한다
links: [261125_004_macos-desktop-release, 261125_008_bundled-skills-and-office-workflow, 261127_003_private-prerelease]
---

# 승인 응답 직후 확정본 조회 일관성

## 목표

사용자가 초안을 확정하면 다음 화면 조회에서 저장한 파일을 바로 확인할 수 있게 한다.

## 관찰

첫 macOS CI는 동일한 설치 스모크를 통과했다. 재실행은 초안 승인 뒤 확정본 다운로드를 대기하다 중단됐다. 그 시점에는 양쪽 빌드 사이에 macOS 제품 코드 변경이 없었다. FastAPI의 기본 요청 범위 세션은 응답 후 커밋할 수 있다는 순서를 별도 ASGI 검증에서 재현했다. CI 로그에서 해당 요청의 실제 상태 코드는 수집되지 않았다. [CI 실행](https://github.com/doooss/pooka/actions/runs/45950849865)

## 결정

| 선택지 | 선택과 이유 |
| --- | --- |
| 문서 API의 트랜잭션을 성공 응답 전에 완료 | **채택.** 커밋과 후속 조회의 순서를 문서 API 경계에서 관리한다. |
| 화면 타이머나 승인 버튼 재시도로 지연을 흡수 | 늦은 커밋과 실패의 응답 순서를 그대로 둔다. |
| 모든 API의 데이터베이스 세션 범위를 변경 | 스트리밍과 다른 API의 기존 수명까지 달라진다. 문서 API 범위에서 검증한다. |

## 최종 사양

문서 API의 세션은 응답을 보내기 전에 커밋한다. 설치본 스모크는 승인 성공 응답의 상태와 현재 확정본 다운로드를 확인한다. 테스트 동작이 실패한 때에도 시작한 프로세스와 포트가 종료되는지 확인하고 최초 오류를 결과에 남긴다.

## 예외 케이스

변경 트랜잭션 커밋이 실패하면 승인 성공을 보내기 전에 오류로 종료한다. 문서 API와 별도의 스트리밍 요청은 기존 세션 경계를 적용한다.

## 검증

- 실제 승인 라우트의 `http.response.start`에서 다른 DB 세션으로 현재 확정본을 조회하는 회귀를 만들었다. 수정 전 `200`의 목록은 비어 있었으며 수정 뒤 확정본을 확인했다.
- `tests/test_document_workflow.py` 36개 통과·1개 선택형 건너뜀과 인증·OpenAPI 15개 통과. 구문 확인 및 데스크톱 단위 12개 통과·1개 Windows 전용 건너뜀.
- 전체 백엔드 `make test` 496개 통과·7개 환경별 건너뜀. Chromium 작업대 4개 통과. 마운트한 arm64 RC 2에서 승인 응답, 확정본 조회·재실행과 종료 후 포트 및 프로세스 정리를 검증했다.
- 기존 ty Git 훅의 제거된 인수가 커밋을 막았다. 훅이 `make lint`와 같은 잠금 파일의 백엔드 ty를 실행하도록 갱신했다.
