---
id: "261127_020_phase-mocks"
date: "2026-11-27"
task: "phase-mocks"
epic: "2611-desktop-first"
status: done
started-at: "2026-11-27"
completed-at: "2026-11-27"
related-code: [backend/tests/phase_mocks, frontend/phase-mocks, test-fixtures/phase-mocks, Makefile]
spec: [docs/testing.md]
adr: "none — 테스트 자료와 개발용 미리보기에 한정"
checked-at: "2026-11-27 11:50 KST"
review: "passed (2026-11-27, 3 rounds)"
---

# 주요 페이즈의 독립 목업과 인계 테스트

## 최종 사양

Phase 1은 예약·복구·보호된 문서와 발신을, Phase 2는 영구 가림과 근거 인계를 독립 실행한다. 각 페이즈 명령에서 실제 제품 코드와 공통 예제를 사용하고 기존 pytest·Vitest도 같은 검사를 수집한다. [목업과 사용 방법](../../../docs/testing.md#phase-1phase-2-독립-목업) · [화면과 검증 보고서](../../../plans/reports/phase-mocks-2026-11-27.html)

## 예외 케이스

| 재현한 조건 | 반영한 동작 |
| --- | --- |
| 사용자의 SQLite 경로 접근 불가 | pytest가 제품 모듈을 수집하기 전에 임시 저장소를 만들고 종료 후 환경을 복원한다. |
| 새 작업방에서 이전 가명 사본을 열거나 Windows 줄바꿈을 사용함 | 발급한 방만 복원한다. 합성 TXT의 바이트는 Git 체크아웃에서도 LF로 고정한다. |
| A를 취소하고 B를 만든 뒤 A를 뒤늦게 확정 | 취소한 ID는 409, 없는 ID는 404다. 이미 확정한 ID는 같은 규칙을 돌려주고 회차는 각자의 체크를 유지한다. |
| 필수 지시문이 빠지거나 한국어 결과를 브라우저에서 바로 엶 | 잘못된 예약 요청을 거절하고, 가림 텍스트는 UTF-8 응답으로 연다. |
| 프런트엔드 소스만 주어지는 Docker 빌드 | 개발 목업은 제품 빌드 컨텍스트에서 제외한다. |

## 결정

제품 경로와 공용 API를 유지하고 테스트 전용 Vite 화면과 임시 백엔드 입력을 사용한다. Phase 2와 문서 소비자가 같은 근거 파일을 읽고, 실제 요청·응답 DTO로 데스크톱 목업의 입출력을 검사한다.

## 검증

2026-11-27 11:50 KST 목업 검증 기록이다. `make test-phase-mocks`에서 Phase 1은 백엔드 25개·화면 6개, Phase 2는 백엔드 8개·화면 3개를 통과했다. 전체 백엔드 1,185개 통과·28개 건너뜀, 프런트엔드 255개 통과. 타입·변경 파일 린트, 프런트엔드 단독 컨텍스트의 프로덕션 빌드, Vite 빌드와 브라우저에서 직접 조작한 두 페이즈를 확인했다. [검증 결과와 환경](../phase-mocks-2026-11-27.md#자동-검사)
