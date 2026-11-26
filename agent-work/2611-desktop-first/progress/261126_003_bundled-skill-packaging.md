---
id: 261126_003_bundled-skill-packaging
date: 2026-11-26
task: bundled-skill-packaging
epic: 2611-desktop-first
status: progress
started-at: 2026-11-26
related-code:
  - backend/skills
  - backend/app/agents/assistant.py
  - desktop/stage.cjs
  - desktop/bundled-skills.cjs
  - desktop/verify_bundle.py
spec: [docs/specs/desktop-runtime.md]
adr: docs/adr/0001-local-only-runtime.md
review: 2026-11-26 번들 목록·스테이징 구현 범위 독립 리뷰 3회. 상류 고지와 배포 검증은 진행 중.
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

## 2026-11-26 작업 체크포인트

- [x] OfficeCLI·kordoc·Archify·ego-browser의 지시와 런타임 버전·라이선스 목록 생성.
- [x] 스테이징과 macOS Apple Silicon 앱에서 번들 리소스를 검사한다.
- [ ] 스킬별 도구 준비·작업 권한 상태 표시와 외부 CLI에 허용 도구만 연결.
- [ ] 서명·공증 및 Windows 설치본에서 같은 번들 검증.

[현재 데스크톱 사양](../../../docs/specs/desktop-runtime.md#시작과-종료) · [v1 체크포인트](../v1-checkpoints.md#데스크톱)

검증: 데스크톱 단위 테스트에서 필수 스키마, 예제, 렌더러와 서드파티 고지 누락을 재현했다. macOS arm64에서 오프라인 스테이징, 생성된 목록, Archify의 지원 10종 참조 생성과 HTML·SVG 출력, kordoc의 HWP·HWPX 추출, 서명하지 않은 앱의 실제 리소스를 확인했다. 스모크는 배포용 Electron을 임시 프로필에서 두 번 열고 승인한 파일 재열기와 트레이 복귀를 검사했다. 최종 앱의 스테이징에서 최신 Next.js 빌드 ID, SQLite 마이그레이션, 워크북 모듈이 현재 소스와 일치하는지 확인했다. 데스크톱 단위 테스트 17개 통과, Windows 전용 1개 건너뜀.

리뷰에서 발견한 필수 Archify·kordoc 자산 누락·변조 감지와 앱 도구 연결 메타데이터를 보완했다. 런타임과 작업 권한에 따른 동적 활성화는 위 체크포인트에서 계속 관리한다.

배포 전 확인: 고정된 kordoc 4.25.14 번들에서 `NOTICE`가 가리키는 `THIRD_PARTY/hwp-auto-docfit.LICENSE`가 누락되어 있다. 스테이징에서는 수록된 고지를 확인했고, 배포 전에 이 항목의 고지 원문과 포함 방식을 확인해야 한다. [macOS 배포](261125_004_macos-desktop-release.md)
