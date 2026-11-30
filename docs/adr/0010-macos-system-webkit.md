# 0010 macOS 시스템 WebKit 데스크톱 후보

- 날짜 2026-11-28
- 상태 종료. 데스크톱 셸을 Electron으로 통일했다.

## 맥락

macOS 첫 공개를 준비하면서 문서·채팅 보관과 UI의 메모리 소비를 줄였다. 데스크톱 셸이 별도의 Chromium 프로세스군을 유지하는 비용도 측정하고 줄일 수 있도록 별도 후보를 마련한다.

## 선택지와 결정

Electron은 플랫폼 간 같은 렌더링 동작과 기존 출시 도구를 제공한다. Tauri는 운영체제의 WebView를 사용하고 여러 플랫폼에 공통 셸을 제공한다. 첫 설치 대상인 macOS Apple Silicon에서는 Swift AppKit과 시스템 WKWebView를 후보에 채택한다. 시스템의 창·트레이·WebView를 사용하고 기존 Next.js, Python 예약 서비스와 SQLite 구조를 재사용한다. 시스템 WebKit을 사용하는 macOS 버전별 동작은 출고 전에 확인한다.

후보는 앱 ID와 작업 프로필을 분리한다. 셸이 기기 루프백에만 서버 두 개를 열고, WebView 세션을 매 실행마다 인증한다. 화면을 해제하면 화면과 Next.js만 중단한다. FastAPI와 예약은 앱 종료까지 유지한다. [0001의 로컬 저장·통신 경계](0001-local-only-runtime.md)를 적용한다.

## 영향

기존 배포의 교체 여부는 같은 업무의 실제 메모리와 동작을 확인한 뒤 결정한다. 비교에는 채팅 유휴, 화면 해제, 예약 실행, 문서 처리의 피크를 포함한다. 앱 이전과 공개 배포는 별도 검증이 필요하다.

## 2026-11-30 후보 종료

채팅, 문서 처리와 트레이 수명 주기는 macOS와 Windows에서 Electron으로 운영한다. Swift 후보의 별도 실행·패키징·인수 경로는 종료했다. Electron의 창 해제 모드에서 백엔드가 예약을 계속 처리하는 동작은 설치본 검증에 포함한다. 후보 프로필은 별도 디렉터리에 보관한다.

[후보의 빌드와 측정 기록](https://github.com/pooka-dev/pooka/blob/fb8121c/desktop/webkit/README.md) · [Electron 사양](../specs/desktop-runtime.md)
