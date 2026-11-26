---
id: 261126_003_bundled-skill-packaging
date: 2026-11-26
task: bundled-skill-packaging
epic: 2611-desktop-first
status: pending
related-code:
  - backend/skills
  - backend/app/agents/assistant.py
  - desktop/stage.cjs
spec: [docs/specs/desktop-runtime.md]
adr: docs/adr/0001-local-only-runtime.md
review: pending
acceptance:
  - 배포본에 기본 스킬 지시 파일과 공급자·버전·라이선스·필수 런타임을 기록한다
  - 설치·버전·연결 상태와 현재 작업 권한에 따라 스킬과 도구를 활성화하고 상태를 표시한다
  - 외부 CLI에 작업에 허용한 스킬 지시와 도구만 연결한다
links: [261125_004_macos-desktop-release, 261125_008_bundled-skills-and-office-workflow, 261125_022_agent-runtime-contract]
---

# 설치본의 기본 스킬 패키징과 도구 연결

## 목표

실행기를 바꿔도 같은 앱 도구와 결과 카드로 작업하도록 기본 스킬을 설치본에 담는다. 사용자는 도구가 없거나 꺼진 경우에도 사용할 수 있는 문서 흐름을 안다.

## 범위

- 포함
  - 앱이 관리하는 스킬 목록: OfficeCLI, HWP/HWPX 읽기, Archify, ego-browser. 출처·버전·라이선스·연결 도구·필요한 실행 환경을 기록한다. 기존 OfficeCLI·Archify 지시 파일을 재사용한다. [현재 스킬](../../../backend/skills/README.md)
  - 앱 설치 시 버전이 지정된 지시 파일을 앱이 관리하는 위치에 둔다. 스킬 로더는 지시 파일만 읽고 사용자 전역 CLI 설정은 사용자 선택에 맡긴다.
  - 브라우저·Archify를 쓸 수 없을 때 해당 도구 상태를 표시한다.
  - 외부 CLI 어댑터에 작업별 지시와 허용 도구를 전달한다. [022 실행기 계약](../progress/261125_022_agent-runtime-contract.md)
- 후속
  - 사용자가 추가한 스킬의 배포·갱신.

## 완료 조건

- [ ] 설치본에서 기본 스킬 지시 파일과 고지를 확인한다. 브라우저가 없거나 Archify를 쓸 수 없으면 해당 도구 상태를 표시하고 사용할 수 있는 문서 흐름을 검증한다.
- [ ] 외부 CLI에 활성화한 도구만 연결되는지, 최종 복원 결과가 도구의 외부 응답에 섞이지 않는지 확인한다.
- [ ] 스킬별 설치 경로와 런타임 연결·재배포 조건을 기록한다.

## 메모

[008](../progress/261125_008_bundled-skills-and-office-workflow.md)에서 분리했다. 설치본 검증은 [004](../progress/261125_004_macos-desktop-release.md)와 함께 진행한다.
