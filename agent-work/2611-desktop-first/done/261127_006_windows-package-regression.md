---
id: 261127_006_windows-package-regression
date: 2026-11-27
task: windows-package-regression
epic: 2611-desktop-first
status: done
started-at: 2026-11-27
completed-at: 2026-11-27
related-code: [desktop/runtime.test.cjs, desktop/stage.cjs, desktop/notices/node-v24.18.0-LICENSE, backend/app/agents/assistant.py, backend/tests/test_agents.py, .github/workflows/desktop-package.yml]
spec: [docs/specs/desktop-runtime.md]
adr: 기존 Windows 설치본 검증 범위 적용
review: 2026-11-27 독립 검토에서 Node 고지와 Windows 읽기 전용 스킬 경계 확인
acceptance:
  - Windows 릴리즈 워크플로에서 패키지 경로 테스트가 해당 운영체제 경로 형식으로 검증된다
  - NSIS 산출물과 실행 스모크 결과를 기록한다
links: [261125_004_macos-desktop-release, 261127_003_private-prerelease]
---

# Windows 패키징 워크플로 회귀 복구

## 목표

RC 1과 같은 소스에서 실행한 Windows 패키징 CI가 단위 검사, NSIS 패키징과 실행 스모크를 통과하게 한다. [첫 CI 실행](https://github.com/doooss/pooka/actions/runs/45949671995)

## 최초 관찰

macOS는 읽기 전용 DMG 검증과 스모크를 통과했다. Windows는 패키지 런타임 위치 테스트가 POSIX 문자열로 Windows 경로를 비교하면서 패키징 전에 중단됐다.

경로 테스트를 수정한 뒤 Windows의 테스트 13개가 통과했다. 패키징은 `node-win-x64@24.18.0`에 공식 `LICENSE` 파일이 없어서 중단됐다. 이 npm 패키지에는 `bin/node.exe`와 `package.json`이 들어 있다. [두 번째 CI 실행](https://github.com/doooss/pooka/actions/runs/45950849865)

RC 2에서는 공식 Node 고지를 번들에 포함했고 Windows NSIS 파일 생성과 라이선스 대조가 통과했다. 이후 설치 앱의 스모크는 Excel 승인과 HWP 첨부를 마치고 Word 데모 카드가 표시되기 전에 중단됐다. 기존 로그에는 채팅 도구 실행 단계가 기록되지 않았다. 같은 태그의 macOS는 통과했다. [RC 2 CI 실행](https://github.com/doooss/pooka/actions/runs/45952527232)

Windows만 재실행한 결과 번들 OfficeCLI의 `--version`은 `1.0.163`을 반환했다. 채팅 WebSocket에서 데모 요청 전송 뒤 오류가 왔고, 모델 도구 호출과 `report.docx`는 관측되지 않았다. 잠금 파일의 `pydantic-ai-skills==2.1.2`는 번들 스킬이 있으면 `LocalWorkspaceBackend`를 사용한다. 이 백엔드는 Windows에서 생성 시 `NotImplementedError`를 반환한다. [진단 CI 실행](https://github.com/doooss/pooka/actions/runs/45954289873) · [Pydantic 플랫폼 동작](https://pydantic.dev/docs/ai/core-concepts/workspace/#platforms)

## 결정

| 선택지 | 선택과 이유 |
| --- | --- |
| Windows 패키징 체크를 유지하고 경로 검사를 고친 뒤 다시 실행 | **채택.** 실제 Windows CI에서 문제가 드러났고 NSIS와 스모크에 도달할 수 있다. |
| macOS만 실행 | 이번 공개 설치 지원 범위에 해당하지만 기존 Windows 패키징 구성의 회귀를 검증하지 못한다. |

Node 고지는 공식 버전 고지를 저장소에 고정해 두 플랫폼에서 같은 파일을 사용하는 방식을 선택했다. Windows 패키징에서만 고지를 내려받는 방식은 빌드에 추가 네트워크 의존성을 만든다. Windows 고지를 빼는 방식은 전체 번들의 고지와 플랫폼 간 일관성을 잃는다. [Node.js 공식 고지](https://raw.githubusercontent.com/nodejs/node/v24.18.0/LICENSE)

Word 데모 검증은 유지한다. 실패 뒤 확인할 수 있는 합성 채팅 상태를 스모크에 추가한다. Windows에서는 앱을 먼저 빌드하고 스모크를 통과한 같은 앱으로 NSIS를 생성한다. 기존처럼 압축을 먼저 만들면 앱 실패의 피드백이 늦어진다. 수동 실행에서는 검증할 플랫폼을 선택할 수 있도록 한다.

Windows에서 번들 스킬을 읽는 데 Pydantic의 공개 `Skills`와 읽기 전용 Windows 작업공간을 사용한다. 고정된 스킬 폴더와 기존 노출 필터를 재사용한다. 스킬을 통째로 생략하면 초기화 오류는 사라지지만 문서 지시도 함께 사라진다. 현재 공개된 호환 패키지는 잠금 버전과 같아 버전 업그레이드만으로는 해결되지 않는다. [Pydantic Skills](https://pydantic.dev/docs/ai/harness/skills/) · [고정 스킬 패키지](https://pypi.org/project/pydantic-ai-skills/2.1.2/)

## 예외 케이스

CI 가상 기기의 패키징·기동 결과와 RAM 8 GB 실기기의 자동 시작·메모리 실측은 각각 기록한다.

## 최종 사양

패키지 경로 테스트는 운영체제의 경로 구분자로 설치 위치를 구성한다. 설치 경로에 공백이 있는 경우에도 백엔드, 프런트엔드, Python, Node와 진입 스크립트 경로를 각각 확인한다.

두 플랫폼에 고정 Node 고지를 복사한다. Windows에서는 번들 스킬을 읽기 전용으로 로드한다. Windows 워크플로는 시험할 앱을 먼저 만들고 스모크를 통과한 앱으로 NSIS를 생성한다.

## 검증

- macOS `npm --prefix desktop test`에서 12개 통과. Windows 전용 CIM 테스트 1개는 건너뛰었다. `git diff --check` 통과.
- Windows 분기로 스킬을 초기화하는 테스트와 기존 에이전트·Office 테스트 21개 통과. 실제 하네스에서 허용 스킬 목록과 명령·파일 도구 미등록을 검사했다. `uv lock --check` 및 Ruff·ty 통과. 기존에 해석한 패키지 버전은 그대로다.
- Windows GitHub Actions에서 커밋 `49ee9bedd8a7f8497821b3a9e5fd1973decffc47`의 단위 13개와 Word 데모를 포함한 두 번의 앱 스모크가 통과했다. 같은 앱으로 NSIS를 생성했고 `pooka-Windows-X64` 아티팩트 업로드가 성공했다. [Windows 실행](https://github.com/doooss/pooka/actions/runs/45956374464)
- 최신 로컬 브랜치의 백엔드 전체 회귀는 497개 통과·7개 건너뜀이다.
