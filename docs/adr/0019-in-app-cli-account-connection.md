# ADR 0019 · 앱 안에서 Claude Code·Codex 계정 연결

2026-12-01 · 채택

## 맥락

일반 채팅은 사용자가 설치하고 로그인한 Claude Code 또는 Codex를 실행한다([ADR 0002](0002-subscription-cli-chat.md)). 지금까지 POOKA는 로그인 여부만 점검했다. 로그인되지 않았으면 시작 가이드, 설정, 채팅에 "터미널에서 `codex login`" 또는 "`claude auth login`"을 안내했다. 사용자는 실행기를 쓰려는 바로 그 화면에서 연결하기를 원했고, 설정에서도 연결과 해제를 관리하기를 원했다.

## 선택지

1. 지금처럼 터미널 명령을 안내한다.
2. 앱이 OAuth를 직접 구현해 토큰을 받아 CLI 설정에 쓴다. 공급자의 비공개 인증 흐름과 저장 형식에 의존하고, 앱이 계정 토큰을 다루게 된다.
3. 사용자가 **연결**을 누르면 앱이 각 CLI의 공식 로그인 명령을 실행한다. CLI가 브라우저를 열고 자기 위치에 자격 증명을 저장한다. 앱은 진행 상태와 로그인 페이지 주소만 표시한다.

## 결정

3번을 채택한다.

- **연결**은 Codex에 `codex login`, Claude Code에 `claude auth login --claudeai`(구독 계정)를 고정 인수로 실행한다. 실행 파일 위치와 환경 변수는 Runtime Doctor와 같은 제한을 따른다. CLI당 동시에 하나만 실행하고 10분 안에 끝나지 않으면 종료한다.
- CLI 출력에서는 공급자 로그인 호스트(`auth.openai.com`, `claude.ai`·`claude.com` 등)의 https 주소만 골라 **로그인 페이지 열기** 링크로 보인다. 그 밖의 출력은 화면이나 API로 보내지 않는다.
- Claude Code가 브라우저에서 로그인 결과를 자동으로 돌려받지 못하면 페이지에 코드를 표시한다. 이때 사용자가 붙여넣은 코드는 공백 없는 한 줄일 때만 대기 중인 CLI의 입력으로 전달한다.
- 로그인 명령이 성공적으로 끝나면 Runtime Doctor를 다시 읽어 실제 연결 여부를 표시한다. **연결 해제**는 설정에서만 제공한다. 이 기기 전체의 CLI 로그인이 해제되므로 확인 대화상자를 거쳐 `codex logout` 또는 `claude auth logout`을 실행한다.
- 같은 연결 컴포넌트를 설정 → 실행 환경, 시작 가이드, 채팅의 실행기 안내와 실행기 선택 팝오버에서 쓴다. 설치되지 않았거나 버전이 맞지 않는 CLI는 공식 설치·업데이트 안내로 연결한다.

## 영향

- 새 API `POST·GET·DELETE /runtime/cli-accounts/{engine}/login`, `POST /runtime/cli-accounts/claude/login/code`, `DELETE /runtime/cli-accounts/{engine}`가 추가된다. 기기 전체의 CLI 로그인을 바꾸며, 저장 한도 같은 다른 기기 설정과 같이 로그인한 앱 사용자에게 열려 있다.
- 앱 종료 시 진행 중인 로그인 명령을 종료한다. 로그인 결과 상태는 백엔드 메모리에만 두며 앱을 다시 시작하면 사라진다.
- 설치 자체를 앱에서 실행하는 흐름은 범위 밖이다.

[채팅방의 실행기](../specs/protected-runtime.md#채팅방의-실행기) · [데스크톱 사용](../specs/desktop-runtime.md)
