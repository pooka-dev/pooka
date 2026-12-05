# ADR 0027 · 앱에서 채팅 실행기 설치 시작

2026-12-05 · 채택 · [ADR 0019](0019-in-app-cli-account-connection.md)의 "설치는 범위 밖"을 개정

## 맥락

일반 채팅은 사용자가 설치한 Claude Code, Codex 또는 Antigravity CLI를 실행한다([ADR 0002](0002-subscription-cli-chat.md), [ADR 0023](0023-antigravity-cli-runner.md)). ADR 0019는 로그인을 앱 안으로 가져왔지만 설치는 범위 밖으로 두었다. CLI가 없는 사용자는 공급자 설치 페이지로 이동해 명령을 찾아야 했다. 설치한 뒤에도 앱이 시작할 때 정한 PATH에는 새 폴더가 없어서, 앱을 다시 열어야 CLI를 찾았다.

세 공급자는 모두 Node.js가 필요 없는 공식 한 줄 설치기를 제공한다. macOS·Linux는 `curl … | sh`, Windows는 PowerShell `irm … | iex`이며, 관리자 권한 없이 사용자 폴더에 설치한다.

웹 예약의 권장 브라우저 ego lite도 같은 문제가 있다. ego lite는 공개 저장소(`citrolabs/ego-lite`)에 macOS 설치 스크립트를 둔다. 이 스크립트는 DMG를 내려받아 `/Applications`(쓸 수 없으면 `~/Applications`)에 설치하고 앱을 연다. Windows는 설치 파일 다운로드만 제공한다.

## 선택지

1. 지금처럼 설치 페이지만 연결한다.
2. 앱이 설치기를 백그라운드에서 실행하고 진행률만 보인다. 사용자는 무엇이 실행되는지 보지 못하고, 실패 원인과 설치기 출력이 숨겨진다.
3. 앱에 포함한 스크립트를 사용자의 터미널에서 연다. 스크립트는 실행할 공식 설치 명령을 먼저 보여 주고 사용자가 Enter를 누른 뒤에만 공급자의 설치기를 내려받아 실행한다. 같은 명령을 화면에서 복사할 수도 있다.

## 결정

3번을 채택한다.

- **터미널에서 설치**는 CLI가 없을 때, **터미널에서 업데이트**는 설치된 CLI가 지원 버전보다 낮을 때 보인다. 앱 리소스의 `install-runner.sh`(macOS·Linux) 또는 `install-runner.ps1`(Windows)을 실행기 이름 하나만 인수로 해서 연다. 스크립트는 고정한 공급자 설치 주소만 호출한다.
  - macOS: Terminal.app에서 `/bin/sh` 스크립트를 실행한다.
  - Windows: 새 콘솔 창에서 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File`로 번들 스크립트만 실행한다. `cmd.exe /c start`를 거치지 않아 설치 경로의 `&`·`%` 같은 문자가 명령으로 해석되지 않는다. 실행 정책 완화는 이 프로세스에만 적용된다.
  - Linux: 패키지 빌드가 없으므로 같은 스크립트와 명령을 문서로 안내한다. 개발 실행에서 버튼을 누르면 기존 로그인 터미널과 같은 방식(`x-terminal-emulator`·`gnome-terminal`)으로 연다.
- ego lite도 같은 경로로 설치한다(2026-12-05 사용자 요청). macOS에서만 `install-runner.sh ego-lite`가 공개 저장소의 공식 스크립트를 실행한다. 응용 프로그램 폴더에 쓸 수 없으면 공급자 스크립트가 macOS 암호를 묻는다는 점을 실행 전에 알린다. `ego-browser` 명령은 ego lite 첫 설정에서 등록되므로, 설치 뒤 점검은 사용자가 첫 설정을 마친 다음 통과한다. Windows·Linux는 공식 다운로드 안내만 보이고 API `POST /runtime/installers/ego-lite`는 거부한다.
- Runtime Doctor는 기기 OS에 맞는 공식 설치 명령(`install_command`)을 함께 반환한다. 설치기가 없는 OS에서는 비워 둔다. 연결 카드의 **설치 명령 보기**에서 명령을 복사할 수 있다.
- 설치 버튼을 누르거나 명령을 복사하면 연결 카드가 5초마다 최대 10분 동안 다시 점검한다. CLI를 찾으면 바로 로그인 단계로 넘어간다.
- 실행 파일을 찾지 못하면 백엔드는 최대 15초에 한 번 검색 경로를 다시 읽는다. 대상은 공식 설치기의 기본 폴더(`~/.local/bin`, Windows `%LOCALAPPDATA%\agy\bin`)와 새 터미널이 받을 PATH다. macOS·Linux는 사용자 로그인 셸의 PATH, Windows는 레지스트리의 사용자·시스템 PATH를 읽는다. 기존 PATH 순서는 유지하고 새 폴더만 뒤에 붙인다.

## 영향

- 새 API `POST /runtime/cli-accounts/{engine}/install`이 추가된다. 터미널을 여는 것까지만 하고 설치 결과는 Doctor 점검으로 확인한다.
- 앱은 설치기를 직접 내려받거나 실행하지 않는다. 공급자 설치기의 내용과 무결성은 공급자의 HTTPS 배포에 의존한다. 사용자는 실행 전에 터미널에서 주소를 확인한다.
- ego lite 설치 주소는 공급자 저장소의 `main` 분기 경로다. 경로가 바뀌면 `installers.py`와 `install-runner.sh`를 함께 고친다.
- 공급자가 설치 주소를 바꾸면 `installers.py`와 두 스크립트를 함께 고친다. 시험이 두 스크립트와 Doctor 명령의 주소가 같은지 확인한다.
- 로그인 셸을 읽는 동작은 CLI를 찾지 못했을 때만 백그라운드 스레드에서, 3초 제한·최소 환경 변수·제어 터미널 없이 실행한다. 요청 처리는 기다리지 않으며 읽은 폴더는 다음 점검부터 쓰인다. 상대 경로는 무시한다.
- 설치 스크립트는 공식 설치기를 모두 내려받은 뒤에만 실행한다. 내려받기가 실패하면 빈 입력을 셸에 넘기지 않고 오류로 끝난다.
