# 일반 CLI 표준 입출력 픽스처

`cases.json`의 각 입력은 승인된 일반 채팅 요청 한 건과 로컬 자식의 UTF-8 표준 출력으로 구성한다. 파일은 `stdout_files` 순서로 이어 읽는다. NDJSON의 줄 하나가 자식 → pooka 프레임 하나다. `claude-invalid-line.stdout`은 불완전한 JSON 한 줄 뒤에 유효한 성공 프레임을 둔다. 재생기는 원시 바이트를 그대로 보내 수신 측 오류와 늦은 성공의 폐기를 검사한다. `expected.child_input_text`는 반대 방향의 정답이다. Claude에서는 표준 입력 텍스트, Codex에서는 `turn/start.params.input[0].text`를 비교한다.

Codex의 가짜 자식은 pooka가 보낸 `initialize(1)`, `initialized`, `account/read(2)`, `model/list(10)`, `thread/start(30)`에 맞춰 handshake의 응답을 보낸다. 이어서 `turn/start(31)`를 받은 시점부터 두 번째 파일을 재생한다. 두 번째 파일의 `id=31` 전후 위치가 실제 도착 순서다. Claude는 일반 텍스트 한 건을 읽고 요청의 모델과 노력 수준을 확인한 뒤 프레임을 순서대로 보낸다.

`input.control`은 로컬 테스트 조작이다. 기본 `stdout_eof`는 마지막 줄 뒤 파이프를 닫는다. `client_disconnect`는 명시한 텍스트가 실제 클라이언트에 도달한 뒤 연결을 끊고, 닫힌 시도에 남은 프레임이 도착하는 경쟁을 재현한다. 이 경우 클라이언트 종결 이벤트의 정답은 JSON `null`이다. `fail_sqlite_commit`은 연결을 유지하고 모델 성공 뒤의 로컬 커밋만 실패시킨다. 저장 정답과 방 갱신 횟수는 트랜잭션 종료 후 새 세션에서 읽는다.

`client_text_joined`는 실제로 전달한 `text`의 결합값이다. 오류 전에 사용자에게 전달한 청크도 포함한다. `runtime_outcome`은 해당 시도의 CLI 처리 결과를, `client_terminal`은 저장까지 거친 뒤의 스트림 종결 이벤트를 뜻한다. `effects`는 해당 실행 한 건의 관측 증가량이다. `cancelled_streams_closed`는 취소 시 합성 자식의 파이프 컨텍스트를 닫은 횟수다.

가명 토큰 분할 사례의 `synthetic_vault`는 이 시도에만 주입하는 합성 대응표다. 단계 단독 재생에서는 고정 대응표를 쓰고 제품 경로에서는 준비 단계가 발급한 현재 토큰으로 같은 분할 위치를 재구성한다. 테스트 정답에는 로컬 방에서 보게 될 전화번호와 CLI가 받아야 하는 토큰을 각각 적었다. 토큰 `[T1#a1b2c3d4]`의 접미는 실행 금고 무작위 값의 앞부분이며, 재생기는 이 접미로 시작하는 12자리 값을 금고에 주입한다. 분할 사례는 접미 중간(`[T1#a1b` | `2c3d4]`)에서 청크를 나눈다.

`stage`가 `cli/prepare`인 4건은 자식 프로세스 없이 준비 단계만 평가한다. 요청 스키마(외부 전송 동의, 보호 문서 여부)를 통과하면 출시 모델, 노력 수준과 CLI가 받을 가명 입력을 비교한다. `prior_completed_turns`는 방에서 선택된 최근 완료 턴이며 `include_recent`가 참일 때만 입력에 들어간다. 자식 시작과 외부 호출은 각각 0회여야 한다. 평가 앱의 `/cli/prepare`가 [단계 실행기](../../../stages.py)로 재생한다.

## 제품 어댑터에 재생하기

`backend/`에서 실행한다.

```sh
DEBUG=false .venv/bin/python -m pytest -q tests/test_corpus_cli_runtime.py
```

테스트는 제품의 `stream_cli`, 실행기별 파서, 가명 복원, SQLite 쓰기를 사용한다. 가상 파이프가 명령의 표준 입력을 받고 버전이 고정된 바이트를 돌려준다. 새 DB 세션에서 턴과 방 갱신 횟수를 확인한다. 취소에서는 합성 클라이언트가 스트림을 닫은 후 가상 자식의 정리와 늦은 프레임의 폐기를 관찰한다. 실제 프로세스 반환 코드와 POSIX PID 소멸은 `test_disconnected_cli_process_ends`에서 검사한다. 로그인한 CLI의 신호는 설치 환경의 `NAT-01`·`NAT-06`에서 확인한다. [프로세스 회귀 테스트](../../../../tests/test_protected_runtime.py)

2026-11-26 기준 v1 신호 18건과 Codex 확인 전 버퍼·검증 대조 5건이 모두 통과했다. Codex는 턴 확인 전 청크와 완료를 이어서 처리하고, Claude는 최종 응답의 접미사를 복원한다. 최종 응답 충돌과 SQLite 커밋 실패는 `error`로 종료되며 턴을 저장하지 않는다. 케이스 하나는 `-k codex_early_delta`처럼 선택할 수 있다.
