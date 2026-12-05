# ADR 0030 · Antigravity CLI 앱 안 로그인과 로그인 방식 선택

2026-12-06 · 채택 · [ADR 0023](0023-antigravity-cli-runner.md)의 "터미널에서만 연결"을 개정하고 [ADR 0019](0019-in-app-cli-account-connection.md)의 앱 안 연결을 Antigravity CLI로 넓힌다

## 맥락

ADR 0023을 정할 때(`agy` 1.5.21) Antigravity CLI에는 별도 로그인 명령이 보이지 않아 인수 없는 `agy`를 터미널에서 실행하는 **터미널에서 연결**만 두었다. 사용자는 Claude Code·Codex처럼 앱 안에서 연결하고, Orca처럼 로그인 방식(Google 계정·Google Cloud·API 키)을 고르기를 원했다.

2026-12-06 이 기기의 `agy` 1.5.25에서 확인한 사실. 실제 로그인은 끝내지 않았고, 사용자의 로그인과 `~/.gemini`는 건드리지 않았다. 출력은 이메일·토큰을 가린 뒤에만 읽었다.

- **로그인 명령**: `agy help acp`에 `--login`("Log in with Google interactively, then exit (ACP terminal auth)")이 있다. 빈 임시 `HOME`에서 터미널 없이(stdin 파이프) 실행하면 `Open this link in a browser to log in with Google:` 아래에 `https://accounts.google.com/o/oauth2/auth?...&redirect_uri=https://antigravity.google/oauth-callback...` 주소를 출력하고 `Then paste the authorization code, or the full URL of the page you land on, and press Enter:`에서 stdin을 기다린다. 콜백이 로컬 주소가 아니라 `antigravity.google` 페이지라서 코드 붙여넣기가 항상 필요하다. 형식이 틀린 코드를 보내면 `couldn't log in: token exchange failed: oauth2: "invalid_grant" ...`를 출력하고 종료 코드 1로 끝난다.
- **터미널 화면의 방식**: 인수 없는 `agy`는 `1. Google OAuth`, `2. Use a Google Cloud project`를 보인다. 2번은 `Continue with Google Cloud`·`Use advanced SSO config`(Workforce Identity Federation)로 나뉘고, OAuth 뒤에 프로젝트·결제 방식(구독/종량제)·라이선스·지역을 CLI 화면에서 고른다.
- **API 키·ADC**: 내장 변경 기록 기준으로 Gemini API 키는 `GEMINI_API_KEY` 환경 변수와 `settings.json`의 `modelProvider: "gemini"`로, Application Default Credentials는 `AGY_ADC_AUTH` 환경 변수로 쓴다. 둘 다 로그인 명령이 아니라 실행마다 넣는 환경이다.
- **로그아웃**: 터미널 화면의 `/logout`뿐이고 명령행 로그아웃은 여전히 없다.
- **설정 폴더**: 숨은 `--gemini_dir` 인수는 받지만 빈 폴더를 주어도 `agy models`가 성공했다. 로그인이 macOS 키체인에 있어 이 인수로는 계정이 나뉘지 않는다. `HOME`을 빈 임시 폴더로 바꾸면 "로그인 안 됨"이 되지만, 이는 키체인 조회 위치가 `HOME`을 따라 바뀐 부수 효과이고 Windows 자격 증명 관리자에는 해당하지 않는다.

## 선택지

1. 지금처럼 터미널에서만 연결한다.
2. Google 계정은 `agy acp --login`으로 앱 안에서 연결하고, 나머지 방식은 선택 목록에서 알맞은 경로로 안내한다.
3. 2번에 더해 API 키·ADC를 `agy` 실행 환경에 넣어 앱이 모든 방식을 처리한다.

## 결정

2번을 채택한다.

- **연결**: Antigravity CLI의 **연결**은 `agy acp --login`을 ADR 0019와 같은 제한된 환경·작업 폴더·10분 제한으로 실행한다. 출력에서는 `accounts.google.com`의 https 주소만 **로그인 페이지 열기**로 보인다. 로그인 중에는 코드 입력란을 펼쳐 두고, 공백·제어 문자 없는 한 줄(코드 또는 도착한 페이지의 전체 주소, 2,048자까지)만 대기 중인 CLI의 입력으로 보낸다. 종료 코드 0이면 Runtime Doctor를 다시 읽어 `agy models`로 실제 연결을 확인한다.
- **로그인 방식 선택**: 연결 전 Antigravity CLI 카드에 **로그인 방식**을 둔다.
  - **Google 계정**(기본): 앱 안 연결. **터미널에서 연결**도 함께 둔다.
  - **Google Cloud 프로젝트**: 프로젝트·결제·라이선스 선택이 CLI 화면에 있어 **터미널에서 연결**만 둔다. 터미널에서 `Use a Google Cloud project`를 고르라고 안내한다.
  - **Gemini API 키**: 키를 `agy`에 넘기지 않는다. 실행기 자식 환경에 앱이 보관한 키를 넣지 않는다는 원칙([ADR 0028](0028-api-key-chat-runners.md))을 지키고, 같은 키는 실행 환경의 **Google API** 실행기에 연결하라고 안내한다.
  - ADC(`AGY_ADC_AUTH`)는 목록에 두지 않는다. 실행마다 환경 변수를 넘겨야 하고 사용자의 gcloud 자격 증명에 의존하므로 제한된 실행 환경에 예외를 두는 별도 결정이 필요하다.
- **연결 해제**: 명령행 로그아웃이 없으므로 지금처럼 `agy`에서 직접 하라고 안내한다.
- **계정 추가**: Antigravity CLI는 [ADR 0029](0029-added-runner-accounts.md)의 계정 추가에 넣지 않는다. 지원되는 계정 폴더 변수가 없고 `HOME` 교체는 운영체제마다 결과가 다르다.

## 영향

- `POST /runtime/cli-accounts/agy/login`과 `POST /runtime/cli-accounts/agy/login/code`가 동작한다. 코드 요청 본문의 최대 길이가 512자에서 2,048자로 늘어난다.
- `acp --login`이 없는 이전 `agy`에서는 연결이 실패로 끝나고 **다시 연결**과 **터미널에서 연결**이 남는다. Doctor는 이 인수를 따로 점검하지 않는다.
- 처음 로그인하는 Google 계정에 CLI 화면의 추가 설정(약관·요금제 선택 등)이 필요하면 `agy models`가 계속 실패할 수 있다. 이때 카드는 다시 연결 필요로 돌아가며 사용자는 **터미널에서 연결**을 쓴다. 실제 계정으로 확인하는 일은 수동 점검으로 남긴다.
- `acp --login` 출력 형식이 바뀌어 로그인 주소를 찾지 못하면 링크 없이 대기하다 10분 뒤 끝난다.

[채팅방의 실행기](../specs/protected-runtime.md#채팅방의-실행기) · [데스크톱 사용](../specs/desktop-runtime.md)
