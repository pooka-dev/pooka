---
id: "261127_014_eval-console-backend"
date: "2026-11-27"
task: "eval-console-backend"
epic: "2611-desktop-first"
status: done
started-at: "2026-11-27"
completed-at: "2026-11-27"
related-code:
  - backend/evals/eval_app.py
  - backend/evals/report.py
  - backend/pipeline/contracts
  - backend/tests/test_eval_stage_app.py
  - desktop/stage.cjs
spec: [plans/eval-console/README.md]
adr: none
review: "passed (2026-11-27)"
acceptance:
  - 개발용 평가 서버가 루프백과 평가 인증을 사용하며 제품 앱과 설치본에서는 경로가 제외된다
  - 사례 목록과 최신 보고서 요약은 허용된 메타데이터만 반환하고 pytest 담당 사례는 재현 명령만 안내한다
  - API 결과와 같은 환경에서 실행한 보고 CLI의 판정·건수가 일치한다
links: [261126_011_stage-eval-contracts, 261125_013_agent-pipeline-frontend, 261125_016_document-contracts, 261125_025_agent-stage-apis]
---

# 개발 평가 콘솔의 백엔드 지원

## 최종 사양

별도 FastAPI 평가 서버는 127.0.0.1과 권한 0600 토큰 파일을 사용한다. Next 개발 중계가 등록 사례를 실행하고 결과와 최신 보고서의 필드를 확인한다. 개발 콘솔은 106개 사례를 보여주고 그중 실행기 60개를 실행한다. pytest 담당 46개에는 실제 재현 명령을 표시한다. 프로덕션 Next 및 macOS 설치 스테이징에서 평가 경로를 제외한다. [콘솔 설계와 실행 방법](../../../plans/eval-console/README.md)

## 예외 케이스

| 경우 | 처리 |
| --- | --- |
| 토큰 누락·불일치, 다른 출처 요청 | 본문 처리와 단계 실행 전에 거절한다. |
| 다른 사례·경로의 실행 참조, 이미 쓴 참조 | 허용 경로와 일회 사용 규칙을 확인한다. |
| 최신 보고서 없음, 손상 또는 사례 목록 불일치 | 원문 값 없이 사유를 표시하고 잘못된 파일을 표에 채우지 않는다. |
| 두 탭이 동시에 실행 | 평가 중 쓰는 임시 설정과 산출물이 섞이지 않도록 실행을 직렬화한다. |

## 결정

보고서는 기존 CLI의 메타데이터 스키마를 재사용한다. 브라우저에는 실행 토큰, 원문·복원 값과 발신 본문을 전달하지 않는다. 결과 값을 제품 저장소에 추가하지 않는다. [공용 단계 평가 계약](261126_011_stage-eval-contracts.md)

## 검증

- 2026-11-27에 실제 루프백 Chromium 평가 콘솔 4개를 통과했다. 60개를 일괄 실행한 결과를 CLI 집계와 대조했다. 직접 통과 54개, pytest 담당 46개, 환경 건너뜀 6개였다.
- `uv run --directory backend pytest tests/test_eval_stage_app.py`가 평가 인증·요약·오류 회귀를 실행한다. 독립 리뷰에서 동시 요청 2건과 후속 단일 요청이 각각의 오라클 판정과 일치한 것을 확인했다.
- Next 프로덕션 경로 매니페스트·standalone과 서명 전 arm64 스테이징의 평가 경로 제외를 확인했다. [모듈 E2E 보고서](../phase-1-2-e2e-report.md)
