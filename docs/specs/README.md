# 현재 사양

이 인덱스는 구현되어 확인할 수 있는 동작을 안내합니다. 제품 목표는 [프로젝트 기획서](../product-plan.md), 향후 동작과 검증 계획은 [기능 검증과 제품화](../product-plan.md#기능-검증과-제품화), 결정의 근거는 [ADR](../adr/README.md)에서 확인합니다.

| 흐름 | 사양 |
| --- | --- |
| 웹 홈의 제품 소개·업무 사례·미리보기 진입 | [프런트엔드 가이드](../../frontend/README.md) · 현재 사양 |
| 루프백 FastAPI·Next.js, SQLite와 로컬 파일 | [애플리케이션 구조](../architecture.md) · [로컬 실행](../deploy.md) |
| 파이프라인 단계·제품/평가 API·교체 기준 | [로컬 에이전트 파이프라인](agent-pipeline.md) · [검증표](../testing.md#에이전트-파이프라인-검증) |
| 문서와 다이어그램 도구, A2UI 렌더링 | [통합과 보안 경계](../integration.md) |
| 로컬 CLI가 호출하는 Archify 도구 | [stdio MCP와 실행 조건](../integration.md#local-cli-agents) |
| 채팅 첨부파일, HWP·HWPX, 원본 다운로드 | [파일 처리](../file-processing.md) |
| Electron 트레이·로컬 저장·시간대 예약·로그인 인계 | [데스크톱 사용과 웹 수집](desktop-runtime.md) |
| 데스크톱 안정판 다운로드와 버전 확인 | [설치 파일과 업데이트](desktop-runtime.md#설치-파일과-업데이트) |
| 문서 정규화·셀 변경·출처·버전 승인 및 복원 | [문서 검토](document-review.md) |
| Claude Code·Codex·Antigravity CLI·API 키 일반 채팅, 실행기별 기본 모델·노력 수준과 전송 | [채팅방의 실행기](protected-runtime.md#채팅방의-실행기) · [ADR 0028](../adr/0028-api-key-chat-runners.md) |
| 시작 가이드의 CLI·ego lite 설치 시작 | [시작과 종료](desktop-runtime.md#시작과-종료) · [ADR 0027](../adr/0027-runner-install-from-the-app.md) |
| 실행 중 CLI 응답을 보는 세션 보기 패널 | [실행 중 CLI 세션 보기](protected-runtime.md#실행-중-cli-세션-보기) |
| 채팅의 PII 탐지와 복원 | [보호 방식과 로컬 탐지 모델](../integration.md#personal-data-protection-optional) |
| 문서 모델 선택·발신 미리보기·한국어 NER·터미널 프록시 | [보호 실행과 검증 결과](protected-runtime.md) |
| 파일 가명 사본 만들기·내보내기·복원과 방별 대응표 | [파일 가명 사본과 복원](protected-runtime.md#파일-가명-사본과-복원) · [ADR 0008](../adr/0008-file-pseudonym-copies.md) |
| 계정과 리소스 접근 | [권한](../permissions.md) |
| 채팅 작업공간·문서 단계·예약·UI 토큰 및 개발용 샘플 | [디자인 시스템](design-system.md) |

기본 개발 실행에서는 `MEDIA_DIR/pooka.sqlite3`에 기록을 보관하며 `SQLITE_DB_PATH`로 파일을 지정할 수 있습니다. 첨부 원본과 생성한 결과물은 기기의 저장 경로에서 조회합니다. 플랫폼·계정·품질 검증 범위는 [Known limitations](../known-limitations.md)에서 확인합니다.

동작을 바꿀 때 해당 사양의 진입점, 입력과 출력, 실패 시 동작을 갱신합니다. 문서 작업에서 HWPX 근거 선택부터 Excel 확정과 채팅 상태 카드까지의 흐름을 [15초 화면 기록](../../frontend/public/document-workflow.gif)에서 볼 수 있습니다.
