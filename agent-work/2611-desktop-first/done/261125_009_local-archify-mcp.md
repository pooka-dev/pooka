---
id: 261125_009_local-archify-mcp
date: 2026-11-25
task: local-archify-mcp
epic: 2611-desktop-first
status: done
started-at: 2026-11-25
completed-at: 2026-11-26
related-code:
  - backend/app/commands/archify_mcp.py
  - backend/app/services/diagram/mcp.py
  - backend/skills/archify/SKILL.md
  - backend/tests/test_archify_mcp.py
spec: [docs/integration.md#local-cli-agents]
adr: 기존 렌더러를 재사용하는 로컬 stdio 연결
review: 2026-11-25 독립 리뷰와 stdio 검증 완료
acceptance:
  - 로컬 CLI가 Archify 스킬과 세 가지 다이어그램 도구를 불러온다
  - 지정된 폴더에 HTML과 SVG를 생성하고 저장한 명세를 조회한다
  - 기존 대화의 Archify 결과 카드와 작업공간 제약을 유지한다
links: [261125_007_cli-agent-runtime, 261125_008_bundled-skills-and-office-workflow]
---

# 로컬 CLI용 Archify 도구 연결

## 완료 조건

- [x] 로컬 CLI가 Archify 스킬과 세 가지 다이어그램 도구를 불러온다.
- [x] 지정된 폴더에 HTML과 SVG를 생성하고 저장한 명세를 조회한다.
- [x] 기존 대화의 Archify 결과 카드와 작업공간 제약을 유지한다.

## 최종 사양

`pooka cmd archify-mcp --workspace <directory>`가 지정된 폴더에 연결된 로컬 MCP 프로세스를 시작한다. 에이전트는 `archify://skill`로 내장 설명을 읽고, `diagram_reference`와 `diagram`, `diagram_source`로 명세를 작성·렌더링·수정한다. 결과는 지정 폴더의 HTML 및 가능한 경우 SVG 파일이다. [실행과 설정](../../../docs/integration.md#local-cli-agents)

## 예외 케이스

- 독립 MCP는 로컬 또는 개발 환경에서 공개·합성 자료에 사용한다. `ARCHIFY_ENABLED`가 꺼져 있거나 렌더러가 없거나 PII 보호가 활성화된 상태에서는 시작을 거절한다.
- 파일명과 명세는 기존 DiagramService의 검증을 사용한다. 작업별로 별도 폴더를 사용하고, 같은 MCP 연결의 렌더와 명세 조회를 순서대로 처리한다.

## 결정

- 기존 DiagramService를 stdio로 노출하고 공식 Python MCP SDK는 선택 의존성으로 제공한다. 기존 채팅의 도구와 A2UI는 자체 연결을 사용한다.
- CLI 실행·채팅 연결은 [022](../progress/261125_022_agent-runtime-contract.md)에서 다룬다. 명령은 지정된 경로의 도구 호출에 대한 경계이며 외부 에이전트의 모델 전송이나 자체 도구 권한은 해당 호스트가 관리한다.

## 검증

- `DEBUG=false .venv/bin/python -m pytest -q`를 `backend/`에서 실행했다. 백엔드 413개 통과, 4개 건너뜀.
- 실제 stdio MCP 연결에서 스킬과 도구 목록, HTML·SVG 생성, 저장 명세 조회, 작업공간 밖 경로 차단과 실행 조건을 검증했다.
- Python wheel을 빌드하고 체크아웃 바깥에서 패키지에 포함된 스킬과 도구를 읽었다. 스킬의 라이선스와 고지 포함을 확인했다.
- 새 코드와 테스트의 Ruff 검사와 포맷 검사를 통과했다. 독립 리뷰에서 MCP 세션별 별도 폴더 조건과 선택 의존성 없는 환경의 테스트 처리 방식을 확인했다.
