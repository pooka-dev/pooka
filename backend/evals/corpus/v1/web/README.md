# 웹·예약 입력 재생

`cases.json`의 `input`과 `upstream_fixture`를 어댑터에 전달하고 `expected`와 `effects`를 별도로 비교한다. 본문은 UTF-8이다. `$file`은 `backend/` 기준 파일 경로다.

| 입력 | 재생 방법 |
| --- | --- |
| HTML | `url`은 수집 규칙의 주소, `page_url`은 방문 결과의 주소다. 합성 전송기가 `html` 파일을 해당 주소에서 반환한다. DOM은 지정한 선택자로 읽는다. `ax_static_text`가 있으면 같은 요소의 접근성 트리 응답으로 주입한다. `space_id`는 가상 브라우저가 배정하는 Space 번호다. |
| 네트워크 이벤트와 JSON | `network_events`는 페이지에서 관찰한 CDP 응답 순서다. 해당 요청의 `requestId`로 `response_bodies`에서 UTF-8 본문을 읽는다. 같은 JSON을 다른 프레임 로더 및 다른 출처로 보내는 대조군이 있다. |
| 자식 표준 출력 | `.stdout` 파일의 바이트를 그대로 전달하고 `exit_code`로 종료한다. 일반 진단 한 줄과 결과 한 줄을 내는 성공 케이스, 동일 출력 후 실패 종료, 서로 모순되는 결과 두 줄이 있다. |
| 웹 회차 | `prior_snapshot.html`의 선택 영역이 직전 성공 본문이고 `prior_snapshot.scope`는 그 기준이 저장된 범위(방·계정·URL·선택자·JSON 범위 `response_scope`)다. 관찰값 `current_snapshot_scope`에는 읽은 브라우저(`browser`, 기본 `ego-lite`)도 들어간다. 계정은 에이전트나 사용자가 붙인 불투명한 이름이며 비교는 같은지 여부만 본다. 같은 URL에서 계정이 바뀐 케이스의 `scope_event`는 사용자가 확인한 계정 변경이다. 확인 없이 계정이 다르거나 계정 이름이 빠진 회차는 비교·요약 없이 차단되고 기준이 유지된다. `outbound_changed_lines`는 unified diff의 파일·위치 헤더를 제외한 변경 행이다. `${PHONE}`은 그 실행의 가명 토큰 자리를 나타낸다. 준비된 토큰을 모델 대역 응답에 대입하고 복원 뒤 `local_summary`를 비교한다. `outbound_excludes`는 실제 발신 바이트에 없어야 하는 문자열이다. 실행 프로필에는 NER 번들이 없다. 외부 요약의 변경 행에 문장이 남는 `sentence.html` 케이스는 발신 없이 `rules_only_free_text`로 차단된다. |
| 요약 준비와 검증 | `web/prepare`는 제품이 만든 가명 요약 요청을 미리 본 뒤 제품 발신 경로(실행권·재확인·단일 발신 지점)에 넘긴다. 가상 전송기가 받은 실제 바이트와 목적지를 제품 인코더로 직렬화한 미리보기와 비교한다. `web/validate`는 기록된 응답을 같은 실행의 금고로 복원한 뒤 게시한다. `other_run.token_binding`의 자리는 별도 금고에서 같은 원문으로 발급한 다른 실행의 토큰이다. |
| YAML과 시각 | YAML 파일은 예약 정의 미리보기에 읽힌다. 시각은 UTC이고 반복 규칙에는 IANA 시간대가 붙는다. 실행권은 만료 시각 직전까지 유효하다. `effects`는 조작 이후 증가량이며, `dispatch_count_before`는 이미 일어난 발신 횟수다. |
| Canvas PNG와 OCR | 로컬 PNG의 두 줄은 `Quote 15000`과 합성 전화번호다. `ocr_rows`는 픽셀 좌표가 있는 고정 OCR 출력이다. 두 번째 줄의 신뢰도만 바꾼 쌍으로 잘못 읽은 전화번호가 게시되는지 검사한다. 모니터에는 텍스트만 게시한다. 로컬 출력 정답 `redacted-notice.png`에서 공개 영역의 원본 RGB와 보호 영역 전체의 검정색을 비교한다. 좌표는 왼쪽·위쪽을 포함하고 오른쪽·아래쪽을 제외한 픽셀 구간이며 해시는 행 우선 RGB24 바이트 기준이다. PNG의 압축이나 인코더 선택은 점수에 영향을 주지 않는다. |

`backend/`에서 다음 묶음을 실행한다. 단계 실행기는 `uv run python -m evals.report`로도 비교한다.

```sh
DEBUG=false .venv/bin/python -m pytest -q tests/test_corpus_web.py tests/test_corpus_monitoring_runtime.py tests/test_corpus_web_browser.py tests/test_eval_stage_app.py
```

YAML 미리보기와 DST 계산은 제품 함수를 호출한다. 자식 stdout과 반환 코드는 실제 로컬 프로세스에서 브라우저 수신기로 전달한다. 예약 테스트는 가변 시계와 SQLite로 실행권 만료 전후의 발신과 게시 효과를 확인한다. 요약 준비가 쓰기 잠금을 기다리는 동안 실행권이 끝나는 경우도 재생한다.

HTML 수집 케이스는 제품 브라우저 어댑터가 `evals/browser_shim`의 Playwright-Chromium 대역을 `ego-browser`로 실행하고 제품 `read-page.mjs`를 수정 없이 넣는다. 대역은 `https://vendor.example/*`만 픽스처로 응답하고 나머지 요청을 막는다. CDP 응답과 AX 결과는 케이스 값으로 주입한다. 이 대역은 ego-lite가 아니며 제거할 수 있는 테스트다(제거 가능 테스트 — 필요 시 분리). Node, playwright-core, Chromium이 없으면 건너뛴다. 대역 디렉터리에서 `npm ci`와 `npx playwright-core install --only-shell chromium`으로 준비한다.

웹 회차·요약 준비·검증 케이스는 브라우저 없이 고정 수집 어댑터가 HTML의 선택 요소 텍스트를 읽고, 임시 SQLite 프로필에서 모니터 서비스의 회차 선점·요약·게시를 재생한다. 모델 발신은 HTTP 클라이언트 아래의 가상 전송기가 받는다. Canvas 케이스는 고정 OCR 행을 제품 정규화·가림 함수에 넣으며 OCR 모델을 쓰지 않는다. Pillow가 없으면 건너뛴다. 실제 포털 로그인, ego-lite의 같은 Space 재개, RapidOCR 인식 품질은 별도 환경에서 평가한다.
