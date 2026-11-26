---
id: 261125_004_macos-desktop-release
date: 2026-11-25
task: macos-desktop-release
epic: 2611-desktop-first
status: progress
started-at: 2026-11-25
related-code:
  - Makefile
  - desktop/stage.cjs
  - desktop/smoke.cjs
  - desktop/sample-memory.cjs
  - backend/scripts/install-officecli.sh
  - backend/scripts/install-archify.sh
  - backend/kordoc
spec: [docs/specs/desktop-runtime.md]
adr: docs/adr/0001-local-only-runtime.md
review: 2026-11-25 독립 통합 검토와 회귀 검사, 외부 환경 검증 범위는 본문 참조
acceptance:
  - macOS Apple Silicon 클린 환경에서 별도 개발 도구 없이 앱을 실행한다
  - HWP/HWPX 첨부와 Word 미리보기·다운로드 및 재시작 후 접근을 검증한다
  - 설치된 Codex의 채팅 실행과 CLI 미설치 상태의 문서 흐름을 검증한다
  - 서명과 공증, 신규 설치·업데이트 후 로컬 데이터 보존을 배포 산출물에서 확인한다
links: [261125_001_electron-local-runtime, 261125_002_sqlite-desktop-storage, 261125_022_agent-runtime-contract, 261126_003_bundled-skill-packaging, 261126_005_windows-desktop-release]
---

# macOS 설치본과 첫 사용 검증

## 목표

macOS Apple Silicon용 설치본에서 문서 기능을 실행한다. 앱은 기기의 루프백과 SQLite, 번들된 Python·Node·문서 도구를 사용한다. Windows 설치본과 트레이 실측은 [261126_005](../pending/261126_005_windows-desktop-release.md)로 분리했다. [문서 도구 연동](../../../docs/integration.md) · [파일 처리](../../../docs/file-processing.md)

## 범위

- Electron 설치본에 Next.js `standalone`·FastAPI 실행 환경과 OfficeCLI·kordoc, 앱 기본 스킬을 포함한다. Archify는 배포 대상 자산과 라이선스가 확인된 번들을 쓴다. 실행 파일, 서드파티 구성요소와 고지를 실제 산출물에서 확인한다. 스킬 패키징은 [261126_003](../progress/261126_003_bundled-skill-packaging.md)에서 다룬다.
- 첫 실행 시 준비 상태, 설치된 CLI·ego-lite 상태, 모델 선택과 연결 실패를 표시한다. 키 없는 데모, 문서 작업, 설치된 Codex 세션을 각각 검증한다. [022 실행기 계약](261125_022_agent-runtime-contract.md)
- macOS 코드 서명·공증, 신규 설치·업그레이드·삭제 시 SQLite와 앱 데이터 폴더의 수명. [002 저장](261125_002_sqlite-desktop-storage.md)

## 완료 조건

- [ ] 깨끗한 macOS Apple Silicon 환경에서 설치본을 열고 로컬 서버와 데모 채팅을 실행한다. 앱이 프로젝트 운영 서버 없이 시작하고 SQLite와 출력 파일을 기기에 저장한다.
- [ ] 깨끗한 소스 체크아웃에서 버전 관리에 포함된 잠금 파일로 의존성을 고정 설치하고 Next.js `standalone` 빌드를 재현한다. 배포 빌드와 CI가 같은 잠금 파일을 쓴다.
- [ ] CLI·ego-lite가 없는 상태에서 설치 안내와 앱 내 문서 흐름을 확인한다. Codex가 설치된 상태에서는 앱에서 선택해 합성 작업을 스트리밍하고 후속 질문과 중단을 검증한다.
- [ ] 실제 HWP/HWPX의 본문과 표를 읽어 요약하고 Word로 생성한다. 결과물 미리보기와 원본·생성 파일 다운로드를 확인한다.
- [ ] 같은 Excel 문서에서 초안 변경과 출처를 미리 보고 한 파일을 확정한다. 이전 버전을 열고 복원할 수 있다.
- [ ] 로컬 첨부에서 출처가 있는 수정안을 받고, 필요한 별칭 확인과 외부 전송 허용을 초안 확정과 별개로 처리한다. [FE 검토 흐름](261125_013_agent-pipeline-frontend.md)
- [ ] 빈 앱 데이터 폴더의 첫 실행, 이전 버전 데이터를 보존한 업데이트, 재시작 후 로컬 대화·첨부·결과물 조회를 확인한다. 배포 산출물의 서명·공증과 앱 종료 후 프로세스 정리를 확인한다.
- [ ] 런타임 버전과 설치본 재현 절차, 클린 설치·오작동 진단·업데이트 결과를 기록한다.

## 최종 사양

- `make desktop-package`가 macOS arm64 DMG와 Windows NSIS 빌드를 만든다. CPython, Node, Next.js `standalone`, FastAPI, 문서 도구, 고지와 폰트를 포함한다. 배포 워크플로는 수동으로 실행한다. [사용 사양](../../../docs/specs/desktop-runtime.md#시작과-종료)
- `desktop/smoke.cjs`가 임시 프로필에서 두 번 기동해 채팅·접근 제어·로컬 파일 재열기를 검사한다.
- 트레이의 **화면 메모리 해제**는 Node와 렌더러를 끝내고 Python을 남긴다.

## 예외 케이스

- 별도 파일 미리보기 창은 다른 앱 API를 읽을 수 없다.
- 화면 메모리 해제는 확인 단계에서 취소할 수 있다. 해제 후 채팅을 열면 새 UI 포트로 같은 FastAPI에 다시 연결한다.

## 결정

- 첫 배포는 macOS Apple Silicon이다. Windows는 실측 후 범위를 정한다.
- 데스크톱 화면은 Next.js `standalone`으로 제공한다. [001 결정](../done/261125_001_electron-local-runtime.md#결정)

## 검증

- 2026-11-25 서명 전 arm64 DMG를 읽기 전용으로 마운트하고 그 안의 실행 파일로 `desktop/smoke.cjs`를 실행했다. 새 프로필의 채팅에서 합성 HWP 5와 XLSX를 골라 B4를 12,000에서 15,000으로 확정했다. 미리보기 창의 API 차단, 화면 메모리 해제의 취소·허용, Next.js 포트 종료와 같은 FastAPI 재연결을 확인했다. 앱 종료 후 같은 프로필에서 확정본과 텍스트 첨부를 다시 열었다. 두 차례 기동이 통과했다.
- `hdiutil verify` 통과. 로컬 DMG 크기 377,630,944바이트, SHA-256 `cf7505b5682005fff2c1efd9f5be232b3ced092e1fe5733f2c5a6ff2a857c573`.
- macOS 26.5.2, Apple M2 Pro(10코어)·32 GiB에서 앱 트리 RSS를 1초 간격 16회 측정했다. [재현 명령과 측정 범위](../../../docs/testing.md#desktop-process-tree-memory)

  | 상태 | 중앙값 | 관측 피크 | 프로세스 |
  | --- | ---: | ---: | ---: |
  | 트레이 유휴 | 937.3 MiB (재측정 933.0 MiB) | 974.2 MiB | 6 |
  | 화면 메모리 해제 후 | 561.4 MiB (마지막 476.0 MiB) | 577.3 MiB | 4 |

  두 상태 모두 Windows 유휴 목표 300 MB를 넘었다.
- 남은 확인: 공개 서명·공증·업로드, 다른 기기에서의 업데이트, 클린 체크아웃의 잠금 파일 설치(네트워크 필요), 실제 Codex 스트리밍. [검증 범위](../../../docs/known-limitations.md)
