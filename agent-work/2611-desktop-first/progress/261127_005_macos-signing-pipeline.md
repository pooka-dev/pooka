---
id: 261127_005_macos-signing-pipeline
date: 2026-11-27
task: macos-signing-pipeline
epic: 2611-desktop-first
status: progress
started-at: 2026-11-27
related-code: [desktop/sign-release.sh]
spec: [docs/specs/desktop-runtime.md]
adr: 기존 macOS 배포 지원 범위 적용
review: 2026-11-27 독립 검토의 자격증명 환경 분리와 이미지 분리 오류 경로 반영
acceptance:
  - 키체인의 지정된 Developer ID 인증서가 없으면 빌드 전에 종료한다
  - 서명된 앱과 외부 DMG를 검증하고 공증이 수락된 뒤 스테이플링한다
  - 검증한 최종 앱을 임시 프로필로 실행하고 최종 DMG 해시를 생성한다
links: [261125_004_macos-desktop-release, 261127_001_macos-release-signing]
---

# macOS 안정판 서명·공증 실행 경로

## 목표

배포 권한이 준비된 Apple Silicon 호스트에서 같은 대상에 서명, 공증, 스모크와 최종 해시 계산을 순서대로 실행할 수 있게 한다. [안정판 검증](261125_004_macos-desktop-release.md)

## 결정

| 선택지 | 선택과 이유 |
| --- | --- |
| macOS 키체인 인증서와 공증 프로필을 사용하는 로컬 스크립트 | **채택.** 서명 호스트에서 기존 유효 인증서와 공증 프로필을 사용할 수 있다. 저장소에는 입력 이름과 검증 절차만 둔다. |
| GitHub Actions 전용 공개 서명 워크플로 | Actions에 배포 인증 정보와 환경을 등록한 경우에 이어서 검토한다. |
| 개발용 서명 또는 서명 전 패키지 | 비공개 테스트 채널의 범위다. 일반 설치 검증에는 Developer ID 공증 산출물이 필요하다. [Apple 배포 가이드](https://developer.apple.com/documentation/xcode/packaging-mac-software-for-distribution) |

## 예외 케이스

인증서 또는 공증 인증 정보가 준비되지 않은 경우 [수동 작업](../../manual-task/261127_001_macos-release-signing.md)의 전제가 필요하다. 다른 기기에서의 설치와 이전 앱의 데이터 재열기는 실제 안정판 검증에 남긴다.

## 최종 사양

[서명 스크립트](../../../desktop/sign-release.sh)는 macOS arm64 호스트와 일치하는 Developer ID Application 인증서를 빌드 전에 확인한다. 새 출력 폴더에서 앱과 외부 DMG를 서명하고, 외부 DMG 공증이 수락되면 티켓을 붙인다. 공증 티켓, 무결성, Gatekeeper, 번들 구성과 설치 후보 스모크가 통과한 뒤 최종 `SHA256SUMS`와 고지를 생성한다. 설치 중 쓰지 않는 환경 자격증명은 빌드 도구 자식 프로세스에 전달하지 않는다.

## 검증

- `bash -n desktop/sign-release.sh`, `git diff --check` 통과. 인증서 값 누락, 공증 프로필 이름 누락, 현재 키체인에 없는 인증서의 세 경우에 빌드 전에 중단됨을 확인했다.
- 읽기 전용 검토에서 인증서 요구식과 DMG 옵션을 확인하고, 현재 앱의 Node·Python·OfficeCLI가 서명기 탐색 범위에 포함되는 것을 확인했다. 실제 인증서 서명·Apple 공증·별도 환경의 정상 설치는 [수동 작업](../../manual-task/261127_001_macos-release-signing.md)의 전제가 준비되면 검증한다.
