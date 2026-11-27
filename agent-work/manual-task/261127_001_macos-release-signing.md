---
id: 261127_001_macos-release-signing
date: 2026-11-27
task: macos-release-signing
status: pending
owner: Apple Developer 팀의 배포 담당자
related-code: [desktop/package.json, .github/workflows/desktop-package.yml]
links: [261125_004_macos-desktop-release]
---

# macOS 공개 배포용 서명과 공증 준비

## 왜 사람이 해야 하나

Apple Developer 팀에 권한이 있는 사람이 Developer ID Application 인증서와 개인키를 서명 환경에 등록하고 공증 인증 정보를 준비해야 한다. 2026-11-27 검증 Mac에서 `security find-identity -v -p codesigning`은 유효한 인증서 0개를 보고했다.

## 절차

1. 서명 호스트의 키체인에 Developer ID Application 인증서와 연결된 개인키를 준비한다. `security find-identity -v -p codesigning`으로 해당 팀의 유효한 인증서가 표시되는지 확인한다.
2. 같은 호스트의 키체인에 `notarytool` 인증을 등록하고 프로필 이름만 배포 담당자에게 전달한다. CI에서 서명할 경우 인증서는 릴리즈 환경의 `CSC_LINK`, 인증서 암호는 `CSC_KEY_PASSWORD`로 관리한다. [electron-builder macOS 서명](https://www.electron.build/v26/docs/mac/)
3. 서명할 커밋의 저장소 루트에서 아래 명령을 실행한다. 스크립트는 외부 DMG에 서명하고 Apple 공증 서비스의 `Accepted`를 확인한 뒤 티켓을 붙인다. 스테이플링과 스모크를 통과한 DMG·`SHA256SUMS`·고지는 `desktop/dist/signed.*`에 생성된다. 공증 응답은 같은 폴더의 `notarization.json`에 저장된다. 응답의 제출 ID를 써서 `xcrun notarytool log`로 Apple 진단을 확인할 수 있다. [서명 스크립트](../../desktop/sign-release.sh) · [Apple 배포 패키징](https://developer.apple.com/documentation/xcode/packaging-mac-software-for-distribution) · [공증 자동화](https://developer.apple.com/documentation/security/customizing-the-notarization-workflow)
4. 별도 Apple Silicon Mac 또는 격리된 새 환경에서 실제 다운로드 경로와 Gatekeeper를 사용해 설치한다. 새 프로필과 기존 테스트 데이터 프로필을 각각 열어 채팅, HWP 근거, 확정본을 확인한다. 배포할 최종 DMG의 SHA-256을 계산해 검증 기록에 남긴다.

```sh
POOKA_MACOS_SIGNING_IDENTITY='<Developer ID Application 인증서 SHA-1>' \
  POOKA_MACOS_NOTARY_PROFILE='<notarytool 키체인 프로필 이름>' \
  desktop/sign-release.sh
```

## 완료 조건

- [ ] 배포 호스트에서 Developer ID Application과 공증 프로필을 사용할 수 있다.
- [ ] 공증 상태 `Accepted`와 DMG의 티켓 검증, 설치 경로에서 코드 서명과 Gatekeeper 검사를 기록했다.
- [ ] 별도 환경에서 새 설치와 기존 데이터 재열기 결과 및 최종 DMG 해시를 004에 기록했다.
