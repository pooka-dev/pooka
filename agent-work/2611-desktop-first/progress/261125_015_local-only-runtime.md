---
id: 261125_015_local-only-runtime
date: 2026-11-25
task: local-only-runtime
epic: 2611-desktop-first
status: progress
started-at: 2026-11-25
related-code:
  - backend/app/core/config.py
  - backend/app/db/session.py
  - backend/alembic
  - backend/cli/commands.py
  - backend/app/services/file_storage.py
  - frontend/package.json
  - Makefile
  - docker-compose.yml
  - .github/workflows/ci.yml
spec: [docs/specs/README.md]
adr: docs/adr/0001-local-only-runtime.md
review: 2026-11-25 독립 리뷰 후 시각·UUID 호환, 준비 상태 검사, 루프백 실행 경로 검증
acceptance:
  - 루프백 개발 실행에서 별도 DB 서버 없이 SQLite를 초기화한다
  - 기존 앱의 인증과 대화·첨부·결과물 기능을 SQLite에서 검증한다
  - 외부 모델과 공개 웹 사용 정책을 유지하고 지원 배포를 로컬 전용으로 정리한다
links: [261125_001_electron-local-runtime, 261125_002_sqlite-desktop-storage, 261125_005_desktop-browser, 261125_006_hosted-mode]
---

# 로컬 전용 실행과 SQLite 기반

## 최종 사양

- FastAPI는 비동기 SQLite 드라이버를 쓰고, Alembic은 동기 SQLite 드라이버를 쓴다. 두 경로 모두 `SQLITE_DB_PATH`가 지정됐으면 그 파일을, 기본값은 `MEDIA_DIR/pooka.sqlite3`를 사용한다.
- Next.js와 FastAPI의 루프백 개발 실행을 통해 기존 인증, 채팅, 첨부와 Office 결과물 흐름을 사용한다. 첨부 원본과 결과물 파일은 기기에 두고 HWP/HWPX 추출은 기존 kordoc 경로를 사용한다.
- 애플리케이션 연결에는 외래 키를 활성화한다. Alembic은 SQLite를 WAL 모드로 초기화하고 마이그레이션 트랜잭션을 마치기 전에 외래 키 무결성을 검사한다. `make run`과 `make run-demo`는 실행 전에 마이그레이션을 적용한다.
- 로컬 실행에서 사용자가 연결한 모델과 웹·브라우저는 각 기능의 외부 통신 경계에 따른다. 앱 기본 기능의 실행과 저장은 사용자 기기에 있다.

## 예외 케이스

- 기존 PostgreSQL 데이터를 옮기려면 별도 이관이 필요하다.
- Electron 패키징과 앱별 데이터 폴더 연결은 [001](../progress/261125_001_electron-local-runtime.md)과 [004](../progress/261125_004_macos-desktop-release.md), 파일 수명·용량 관리는 [002](../progress/261125_002_sqlite-desktop-storage.md)에서 검증한다.

## 결정

- 제품 배포 범위를 기기에 설치하는 앱으로 확정하고 [006 독립 호스팅 작업](../drop/261125_006_hosted-mode.md)을 종료한다. 공개 검색과 출처 인용은 [005 로컬 브라우저 작업](../progress/261125_005_desktop-browser.md)에 포함한다. [ADR 0001](../../../docs/adr/0001-local-only-runtime.md)

## 검증

- 변경한 기획·작업·사양·ADR 15개 문서의 공백과 로컬 링크, 에픽에서 연결하는 모든 작업의 상태와 경로를 확인했다.
- 백엔드 테스트 420개와 프런트엔드 테스트 55개가 통과했다. 백엔드 Ruff와 프런트엔드 타입 검사도 통과했다. 별도 커버리지 측정은 `--cov-fail-under=0`에서 73%였다. 기존 CI 커버리지 기준은 100%다.
- 임시 SQLite 파일에서 `make db-init`과 Alembic 반복 적용·다운그레이드·행 보존을 확인했다. 배치 마이그레이션에서 자식 행 보존과 외래 키 위반에 따른 롤백을 검증했다.
- 실제 루프백 백엔드에서 빈 파일의 준비 상태 503, 마이그레이션 후 로그인, 인증된 WebSocket 데모 대화, 첨부 다운로드, OfficeCLI 결과 생성, 재시작 후 조회, 대화 삭제와 외래 키 무결성을 확인했다.
- 개발 Compose 두 경로에 `docker compose config --quiet`를 실행했다. 이 검증은 구성 파싱까지다.

## 2026-11-26 야간 진행

작업별 결과와 결정 필요 사항: [야간 진행 결과](../reports/261126-overnight/261125_015_local-only-runtime.md)
