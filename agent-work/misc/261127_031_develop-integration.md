---
id: "261127_031"
date: "2026-11-27"
task: "develop-integration"
epic: "2611-desktop-first"
status: progress
started-at: "2026-11-27"
related-code: [".github/workflows/ci.yml", "desktop/main.cjs"]
spec: ["docs/specs/desktop-runtime.md"]
adr: "기존 데스크톱 실행 경계를 유지한다."
review: pending
acceptance: []
links: []
---

# 릴리즈 기준 브랜치와 작업 이력 통합

## 최종 사양

- `main`과 `develop`의 시작점을 배포된 `v0.1.0-rc.2` 커밋 `d8aa9f8`에 맞춘다.
- 릴리즈 후속 변경과 실험·구현 작업을 두 PR로 `develop`에 합친다. 작업 브랜치와 로컬 `main`의 커밋을 추적할 수 있어야 한다.
- 로컬 변경을 커밋한 뒤 기본 체크아웃에서 `develop`을 사용한다. 체크아웃 정리는 모든 작업 커밋의 병합을 확인한 뒤 진행한다.

## 예외 케이스

- 설치본 서명·공증과 실제 CLI 실계정, 포털 로그인 재개는 각각의 인수 작업에서 판정한다.
- 평가 코퍼스의 줄바꿈과 BOM은 검증 대상 바이트이므로 원본을 보존한다.

## 결정

| 선택지 | 선택 및 근거 |
| --- | --- |
| 브랜치 기준을 기존 `main`에 유지 / 마지막 릴리즈 태그에 맞춤 | 릴리즈 태그를 채택했다. 로컬 `main`의 작업 이력은 통합 브랜치의 조상으로 보존한다. |
| PR을 squash / merge commit으로 병합 | merge commit을 채택했다. 두 작업 계열과 기존 실험 브랜치의 커밋 단위 이력을 유지한다. |
| Windows 패키지와 릴리즈 CI 후속 작업을 먼저 병합 / 모든 변경을 하나의 PR로 병합 | 릴리즈 후속을 먼저 병합한다. 소스 CI와 Windows 패키지 기록을 별도로 추적할 수 있다. |
| 기존 문서 데모를 기본 화면에 유지 / 명시적으로 활성화할 때만 제공 | 명시 활성화를 채택했다. 일반 작업은 CLI 채팅으로 열고, 별도 테스트 프로필에서 키 없는 Word 데모를 검증한다. |

## 검증

- 릴리즈 후속 변경 및 `develop` 소스 CI는 [PR #1](https://github.com/doooss/pooka/pull/1)에 기록한다.
- 원래 체크아웃의 미커밋 작업 53개를 `ddf2d3f`에 보존했다. 보고서 15개 생성 일치 검사와 합성 인수 사례 6개가 통과했다.
