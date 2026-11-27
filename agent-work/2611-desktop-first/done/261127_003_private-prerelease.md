---
id: 261127_003_private-prerelease
date: 2026-11-27
task: private-prerelease
epic: 2611-desktop-first
status: done
started-at: 2026-11-27
completed-at: 2026-11-27
related-code: [docs/releases/v0.1.0-rc.1.md, .github/workflows/desktop-package.yml]
spec: [docs/specs/desktop-runtime.md]
adr: 기존 로컬 런타임과 배포 결정 적용
review: 2026-11-27 독립 서명 경로 및 릴리즈 산출물 검토
acceptance:
  - 검증 후보와 같은 소스에 고유한 태그를 연결한다
  - 기존 비공개 GitHub 저장소에 DMG와 체크섬, 서드파티 고지를 프리릴리즈로 게시한다
  - 게시자 권한에서 릴리즈를 다시 조회하고 내려받은 자산을 대조한다
links: [261125_004_macos-desktop-release, 261127_002_release-bundle-audit, 261127_001_macos-release-signing]
---

# macOS 테스트용 비공개 프리릴리즈

## 목표

저장소에 접근할 수 있는 테스터가 검증한 macOS Apple Silicon 후보와 재현 자료를 한 곳에서 받을 수 있게 한다. [설치본 검증](../progress/261125_004_macos-desktop-release.md#2026-11-27-릴리즈-후보-검증)

## 결정

| 선택지 | 판단 |
| --- | --- |
| Developer ID로 서명·공증한 공개 안정판 | 기존 제품 목표다. 현재 Mac의 유효한 인증서는 0개이며 저장소에 Actions 서명 시크릿과 환경이 없다. 별도 기기의 설치 검증도 남아 있다. [서명 준비](../../manual-task/261127_001_macos-release-signing.md) |
| 비공개 저장소의 테스트 프리릴리즈 | **채택.** 기존 접근 범위에서 검증한 DMG를 즉시 배포할 수 있다. `v0.1.0-rc.1`에 소스와 산출물을 고정하고 릴리즈 노트에 서명·Gatekeeper 제약을 표시한다. |
| 저장소 가시성을 공개로 변경 | 기존 저장소의 소스와 이력 전체가 공개된다. 이번 배포에는 현재 가시성과 테스터 범위를 적용한다. |
| 로컬 후보만 유지 | 원격에서 다운로드와 체크섬 재검증을 할 수 없다. |

## 최종 사양

릴리즈 후보는 `pooka-0.1.0-arm64.dmg`, `SHA256SUMS`, `THIRD_PARTY_NOTICES.md`와 [릴리즈 노트](../../../docs/releases/v0.1.0-rc.1.md)로 구성한다. 태그가 원격에서 가리키는 커밋을 확인한 뒤 GitHub에서 초안을 만들고 자산을 확인하고 게시한다. 안정판은 서명·공증을 검증한 별도 산출물과 태그를 사용한다.

## 예외 케이스

macOS Gatekeeper 정책에 따라 테스트 설치본의 실행이 차단될 수 있다. 운영체제 보안 설정을 변경하지 않은 일반 설치의 결과는 서명된 안정판에서 확인한다.

## 검증

- 로컬 후보 DMG 369,663,964바이트와 `SHA256SUMS` 일치. [빌드 및 스모크 기록](../progress/261125_004_macos-desktop-release.md#2026-11-27-릴리즈-후보-검증)
- 원격 태그 `v0.1.0-rc.1`의 대상은 `4c4394d853afaed632bc19a39e70ab55a6ae75b6`이다. 게시 전 GitHub 자산 API의 업로드 상태·크기·SHA-256을 파일 세 개와 대조했다.
- 2026-11-27 15:06 KST에 초안을 프리릴리즈로 게시했다. `gh release view`에서 `isDraft=false`, `isPrerelease=true`를 확인했다. 새 디렉터리에서 세 자산을 다시 내려받아 `cmp`로 고지·체크섬을 대조하고 `shasum -a 256 -c SHA256SUMS`를 통과했다. DMG SHA-256은 `668d757393b9b72bb1ed1eed1d1eba91812e513079d9d3621a320b2c38ab751f`다. [GitHub 프리릴리즈](https://github.com/doooss/pooka/releases/tag/v0.1.0-rc.1)
- 대상 저장소 `doooss/pooka`의 가시성 `PRIVATE`를 확인했다. 같은 커밋에서 macOS·Windows 패키징 검증을 실행했다. [패키징 검증](https://github.com/doooss/pooka/actions/runs/45949671995)
