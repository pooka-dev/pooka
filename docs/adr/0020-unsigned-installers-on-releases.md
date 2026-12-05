# ADR 0020 · 정식 릴리스에 서명 없는 설치 파일 첨부

2026-12-01 · 채택

## 맥락

**Production Release**는 태그와 GitHub Release만 만들고 설치 파일을 빌드하지 않는다([배포 규칙](../../.claude/rules/branch-workflow.md#5-releases-publish-directly)). 설치 파일은 **Local desktop installers**를 태그로 직접 실행한 뒤 workflow artifact에서 내려받아 Release에 손으로 올렸다(`v0.1.1`의 `-test` 파일). 서명본 공개 흐름(**Publish verified desktop stable**)은 Apple Developer ID와 Windows 코드 서명 인증서를 전제로 하며 아직 쓸 수 없다. 사용자는 정식 릴리스가 끝나면 설치 파일이 자동으로 첨부되기를 원했다.

## 선택지

1. 지금처럼 수동으로 빌드하고 첨부한다.
2. **Production Release** 안에 빌드 단계를 넣는다. macOS·Windows 빌드가 실패하면 릴리스가 막히므로 "릴리스는 바로 게시한다"는 규칙과 충돌한다.
3. Release가 게시되면 별도 워크플로가 같은 설치 파일 검사를 재사용해 빌드하고 첨부한다.

## 결정

3번을 채택한다. 사용자가 이 후속 워크플로를 승인했다.

- `release-installers.yml`은 정식 Release의 `published` 이벤트와 수동 실행(태그 입력)으로 시작한다. `desktop-package.yml`을 `workflow_call`로 불러 태그를 빌드하고 기존 스모크 검사를 그대로 거친다.
- 두 플랫폼이 모두 통과하면 검증 때 기록한 체크섬을 다시 확인한다. 그 뒤 `pooka-VERSION-macos-arm64-test.dmg`, `pooka-VERSION-windows-x64-test.exe`, `SHA256SUMS-test`, `THIRD_PARTY_NOTICES.md`를 첨부하고 릴리스 본문에 서명 없는 빌드 안내를 한 번 덧붙인다.
- 릴리스 자체는 기다리거나 되돌리지 않는다. 실패하면 같은 태그로 다시 실행한다.
- canary pre-release는 `package.json` 버전이 이전 정식 버전이라 빌드하지 않는다.
- 서명본 공개 흐름은 정확한 서명본 이름만 내려받도록 좁혀 `-test` 파일이 서명 검증에 섞이지 않게 한다. 공개 저장소 `pooka-downloads`는 계속 서명본만 받는다([ADR 0014](0014-public-desktop-downloads.md)).

## 영향

- 소스 저장소가 private이므로 첨부 파일은 저장소 구성원만 내려받는다. 서명 없는 빌드를 공개 배포할지는 별도로 결정한다.
- macOS 첫 실행은 **시스템 설정 → 개인정보 보호 및 보안 → 그래도 열기**, Windows는 SmartScreen의 **추가 정보 → 실행**이 필요하다. README에 안내한다.
- 정식 릴리스마다 macOS·Windows 러너 시간이 든다. 서명 인증서를 갖추면 서명 빌드로 바꾸고 이 첨부를 다시 검토한다.

[데스크톱 릴리스](../desktop-release.md#unsigned-test-installers-on-each-stable-release) · [README 설치 안내](../../README.md#install-the-desktop-app)

## 2026-12-06 변경

hosted runner에서 설치본 스모크(`installed demo chat…`), Windows 트레이·예약·CIM 메모리 측정이 반복 실패해 첨부가 한 번도 되지 않았다(v0.1.2 첨부 0개). **Local desktop installers**에서 이 단계들을 빼고 번들 구조·서명 전 해시·Windows 무인 설치와 버전 확인만 남긴다. 설치본 스모크와 메모리 측정은 실기기 인수에서 실행한다. [Windows 설치 CI](../testing.md#windows-installer-ci) · [기기 인수](../desktop-acceptance.md)
