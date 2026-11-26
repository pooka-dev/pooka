---
id: 261125_017_pooka-project-name
date: 2026-11-25
task: pooka-project-name
epic: 2611-desktop-first
status: progress
started-at: 2026-11-25
related-code: [desktop/package.json, backend/pyproject.toml, frontend/package.json, README.md]
spec: [docs/specs/desktop-runtime.md]
review: 독립 리뷰에서 프로필·계정·CLI·카탈로그 호환 경로를 확인하고 화면 이니셜과 홈 링크의 접근성 이름을 점검함
acceptance:
  - 사용자 화면·문서·패키지·설치본에 소문자 pooka를 사용한다
  - 이전에 저장한 프로필과 문서를 계속 열 수 있다
---

# 프로젝트 이름을 pooka로 변경

## 최종 사양

설치본과 창·트레이, 채팅 화면과 웹 메타데이터, API 제목, CLI, README와 구조도에 소문자 `pooka`를 쓴다. Python 패키지와 명령은 `pooka`, 저장소 내의 프런트엔드와 데스크톱 npm 패키지는 각각 `pooka-frontend`와 `pooka-desktop`이다.

## 예외 케이스

- 새 설치는 `pooka/media/pooka.sqlite3`를 만들고, 기존 설치에서는 프로필·서명 키·SQLite·첨부·승인 파일을 함께 재사용한다. 개발 서버의 `SQLITE_DB_PATH`와 Electron의 명시적인 사용자 데이터 경로를 우선한다.
- 기존 `agent_kit` 명령과 프록시 모델 별칭은 계속 동작한다. 과거 대화에 저장된 Office·문서 검토 A2UI 카드를 열 수 있도록 v1 카탈로그 URI를 유지한다.

## 결정

Electron 번들 식별자와 Docker Compose의 기존 데이터 볼륨을 유지한다. 템플릿 생성 옵션과 이전 빌드의 측정 기록에는 당시 이름을 남긴다. 현재 체크아웃 안에서 제품 이름을 변경했다.

## 검증

- 백엔드 일반 및 네이티브 검증에서 중복 제외 504개 통과. 실 모델 연결을 요구하는 선택 테스트 1개 제외. 양쪽 CLI 진입점에서 `pooka 0.1.0`을 확인했다.
- 프런트엔드 테스트 68개, 타입 검사, 프로덕션 빌드 통과. lint 오류 0개, 기존 경고 26개. 실제 루프백에서 홈·프로토타입 제목과 PWA 이름을 확인했다.
- 데스크톱 단위 테스트 12개 통과, Windows 전용 1개 제외. Apple Silicon에서 최종 `pooka-0.1.0-arm64.dmg`의 체크섬을 검사하고 읽기 전용으로 마운트했다. 번들 표시명, 설치 식별자와 프런트엔드 빌드 ID를 확인한 뒤 앱을 두 번 기동했다. 구형 이름으로 구성한 임시 프로필에서 사용자 ID·방 ID·대화 제목·서명 키·첨부와 승인된 Excel을 다시 열었다. 설치본 SHA-256은 `bbe307d9d3704dae3cc26cafaed0580b82002dcc805cf4ab647c010b37a3aa51`이다. Apple Developer ID 서명과 Windows 기기 설치는 이번 검증 범위 밖이다.
- Archify 구조도 네 개에서 소스 검증, HTML 생성, 산출물 검사와 브라우저 검증이 통과했다.
- Compose 구성 검사, Make 개발·마이그레이션 명령 미리 보기, Markdown 상대 링크 검사와 `git diff --check`가 통과했다.

## 2026-11-26 야간 진행

작업별 결과와 결정 필요 사항: [야간 진행 결과](../reports/261126-overnight/261125_017_pooka-project-name.md)
