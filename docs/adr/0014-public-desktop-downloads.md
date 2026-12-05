# 0014 GitHub Releases를 쓰는 데스크톱 설치와 업데이트

- 날짜 2026-11-29
- 상태 채택 · 첫 공개 안정판 인수 대기 · 2026-12-06 확인: `pooka-dev/pooka`는 공개 저장소가 됐고 **Production Release**가 GitHub Release를 바로 게시한다. 서명 없는 테스트 설치 파일은 [ADR 0020](0020-unsigned-installers-on-releases.md)에 따라 소스 저장소 릴리스에 첨부한다. 서명 설치 파일의 `pooka-downloads` 공개 결정은 유지한다.

## 맥락

랜딩의 다운로드 주소는 새 버전을 올려도 유지되어야 한다. 새 사용자는 GitHub에 로그인하지 않고 운영체제에 맞는 설치 파일을 받고, 기존 사용자는 앱에서 새 버전을 확인할 수 있어야 한다. `pooka-dev/pooka`는 비공개로 운영한다.

## 결정

- `pooka-dev/pooka-downloads`의 공개 GitHub Releases에 버전별 Mac·Windows 설치 파일, 체크섬, 제3자 고지를 첨부한다. 소스 저장소에서 양쪽 서명과 인수 기록을 확인한 뒤, 같은 파일을 공개 초안에 올려 해시를 다시 대조한다. 최신 안정판을 바꾸는 단위는 양쪽 파일을 갖춘 릴리스 하나다. 이전 태그의 첨부도 보관한다. [안정판 공개 기준](0013-local-xlsx-and-stable-release.md)
- 공개 태그마다 플랫폼별 파일명을 동일하게 유지한다. 랜딩과 GitHub Pages는 `releases/latest/download` 주소를 쓸 수 있다. 사용자는 릴리스 목록에서 버전을 지정해 받을 수 있다. [고정 주소와 운영 절차](../desktop-release.md#public-download-links)
- 설치 앱은 사용자가 트레이에서 업데이트를 확인할 때 공개 최신 릴리스를 조회한다. 현재 버전과 비교해 더 높은 안정판의 설치 파일을 기본 브라우저에서 받도록 안내한다. 사용자가 받은 설치 파일을 실행해 업데이트한다. [현재 동작](../specs/desktop-runtime.md#설치-파일과-업데이트)

## 대안과 영향

별도 S3 버킷과 CDN을 쓰면 호스트와 캐시를 관리해야 한다. GitHub Releases는 파일 보관과 최신 버전 주소를 한곳에서 제공한다. 공개 저장소의 GitHub Pages는 정적 랜딩이 필요할 때 사용할 수 있다. 설치 파일의 전송은 Releases가 담당한다. [GitHub Pages 소개](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages) · [GitHub Releases 한도](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases)

## 2026-12-06 서명 공개 보류

서명 자격이 없어 `pooka-downloads`의 서명 설치 파일 공개와 **Publish verified desktop stable**은 보류한다. 그동안 소스 저장소 릴리스의 서명 없는 테스트 설치 파일이 배포 경로다. [서명 없는 배포 유지](0013-local-xlsx-and-stable-release.md#2026-12-06-서명-없는-배포-유지)
