# POOKA WebKit 0.2.0

macOS 14 이상 Apple Silicon용 소스 빌드다. AppKit이 창과 트레이를 관리하고, macOS의 WKWebView가 기존 채팅 화면을 표시한다. Node는 화면을, Python은 FastAPI와 예약을 실행한다. 앱 번들에는 Electron이나 별도 Chromium 엔진을 포함하지 않는다.

## 빌드와 실행

Xcode Command Line Tools, [저장소에 고정된](../package.json) macOS arm64 Node 버전, npm, uv를 준비한다. 프런트엔드 의존성과 함께 묶을 도구를 설치한 뒤 앱을 만든다.

```sh
npm --prefix frontend ci
make officecli kordoc
make desktop-webkit
open 'desktop/webkit/out/POOKA WebKit.app'
```

기본 앱에서는 다이어그램 도구가 비활성화된다. 로컬 검증용으로는 `make archify` 후 `POOKA_DESKTOP_BUNDLE_ARCHIFY=1 make desktop-webkit`으로 빌드한다.

앱은 `~/Library/Application Support/POOKA WebKit`에 SQLite와 앱 파일을 저장한다. 같은 Mac에 설치한 기존 POOKA 프로필과 분리된다. 두 앱을 비교할 때는 각 앱의 전용 프로필을 사용한다. 저장된 채팅과 문서의 이전은 후보의 별도 검증 항목이다.

창을 닫으면 작성 중인 화면을 유지한다. 트레이의 **화면 메모리 해제…**를 확인하면 화면·미리보기와 Next.js를 닫고, 예약을 담당하는 FastAPI는 계속 실행한다. **채팅 열기**로 저장된 데이터를 다시 열 수 있다. 앱을 종료하면 예약 서비스도 종료한다.

## 검증과 측정

```sh
make desktop-webkit-smoke
POOKA_COMPARE_ELECTRON=1 make desktop-webkit-smoke
```

`POOKA_ELECTRON_EXECUTABLE`에 같은 소스로 패키징한 Electron 앱의 실행 파일을 지정하면 패키지끼리 비교한다. 지정하지 않으면 소스에서 기존 Electron 앱을 시작한다. 테스트는 각 앱에 새 임시 프로필을 두고 합성 채팅을 연다. macOS `ps`에서 앱과 자식 프로세스의 RSS를 합산한다. WebKit의 경우 실행 뒤 생긴 시스템 WebKit 보조 프로세스를 더한다. 비교 중에는 다른 WebKit 앱에서 새 작업을 시작하지 않는다. RSS는 공유 페이지를 포함하므로 이 값에는 프로세스 간 중복 합산이 있을 수 있다.

2026-11-28 Apple Silicon `Mac14,12`, macOS 26.5.2에서 같은 소스로 만든 패키지를 비교했다. 세 표본의 중앙값 기준으로 채팅 화면을 열어 둔 후보가 211 MiB, 약 23% 낮았다.

| 상태 | RSS 표본 (MiB) | 중앙값 (MiB) |
| --- | --- | ---: |
| Electron 채팅 화면 | 973, 900, 900 | 900 |
| WebKit 채팅 화면 | 689, 689, 689 | 689 |
| WebKit 화면 메모리 해제 | 315, 315, 315 | 315 |

화면 해제 후 같은 FastAPI를 유지하고 설정과 같은 로컬 사용자가 복구되는 것을 확인했다. 비교에는 실행 중인 실계정 모델, 포털과 문서 작업 부하가 포함되지 않았다.

로컬 앱 번들은 임시 코드 서명을 사용한다. 공개 설치에는 Developer ID 서명·공증, 깨끗한 Mac 설치·업데이트, 로그인 시 시작, 파일 업로드·저장과 프로필 이전 검증이 필요하다. Windows 설치본은 [데스크톱 빌드 사양](../../docs/specs/desktop-runtime.md)을 참고한다.
