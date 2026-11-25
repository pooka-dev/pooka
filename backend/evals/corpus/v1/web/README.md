# 웹·예약 입력 재생

`cases.json`의 `input`과 `upstream_fixture`를 어댑터에 전달하고 `expected`와 `effects`를 별도로 비교한다. 본문은 UTF-8이다. `$file`은 `backend/` 기준 파일 경로다.

| 입력 | 재생 방법 |
| --- | --- |
| HTML | `url`은 수집 규칙의 주소, `page_url`은 방문 결과의 주소다. 합성 전송기가 `html` 파일을 해당 주소에서 반환한다. DOM은 지정한 선택자로 읽는다. `ax_static_text`가 있으면 같은 요소의 접근성 트리 응답으로 주입한다. |
| 네트워크 이벤트와 JSON | `network_events`는 페이지에서 관찰한 CDP 응답 순서다. 해당 요청의 `requestId`로 `response_bodies`에서 UTF-8 본문을 읽는다. 같은 JSON을 다른 프레임 로더 및 다른 출처로 보내는 대조군이 있다. |
| 자식 표준 출력 | `.stdout` 파일의 바이트를 그대로 전달하고 `exit_code`로 종료한다. 일반 진단 한 줄과 결과 한 줄을 내는 성공 케이스, 동일 출력 후 실패 종료, 서로 모순되는 결과 두 줄이 있다. |
| 웹 회차 | `prior_snapshot.html`의 선택 영역이 직전 성공 본문이다. 같은 URL에서 계정이 바뀐 케이스의 `scope_event`는 사용자가 확인한 계정 변경이다. `outbound_changed_lines`는 unified diff의 파일·위치 헤더를 제외한 변경 행이다. `${PHONE}`은 그 실행의 가명 토큰 자리를 나타낸다. 준비된 토큰을 모델 대역 응답에 대입하고 복원 뒤 `local_summary`를 비교한다. |
| YAML과 시각 | YAML 파일은 예약 정의 미리보기에 읽힌다. 시각은 UTC이고 반복 규칙에는 IANA 시간대가 붙는다. 실행권은 만료 시각 직전까지 유효하다. `effects`는 조작 이후 증가량이며, `dispatch_count_before`는 이미 일어난 발신 횟수다. |
| Canvas PNG와 OCR | 로컬 PNG의 두 줄은 `Quote 15000`과 합성 전화번호다. `ocr_rows`는 픽셀 좌표가 있는 고정 OCR 출력이다. 두 번째 줄의 신뢰도만 바꾼 쌍으로 잘못 읽은 전화번호가 게시되는지 검사한다. 모니터에는 텍스트만 게시한다. 로컬 출력 정답 `redacted-notice.png`에서 공개 영역의 원본 RGB와 보호 영역 전체의 검정색을 비교한다. 좌표는 왼쪽·위쪽을 포함하고 오른쪽·아래쪽을 제외한 픽셀 구간이며 해시는 행 우선 RGB24 바이트 기준이다. PNG의 압축이나 인코더 선택은 점수에 영향을 주지 않는다. |

`backend/`에서 다음 두 묶음을 실행한다.

```sh
DEBUG=false .venv/bin/python -m pytest -q tests/test_corpus_web.py tests/test_corpus_monitoring_runtime.py
```

YAML 미리보기와 DST 계산은 제품 함수를 호출한다. 자식 stdout과 반환 코드는 실제 로컬 프로세스에서 브라우저 수신기로 전달한다. 예약 게시에서는 가변 시계와 SQLite로 실행권 만료 전후의 스냅샷·메시지·기준 변경을 읽고 이미 발신된 요약의 호출 수를 확인한다. 고정 OCR 행과 PNG는 자료 검사이며, ffmpeg가 있으면 공개 영역의 색과 보호 영역 전체도 검사한다. HTML·CDP 응답·계정 변경은 수집기와 비교기 구현용 입력으로 남겨 두었다. 실제 포털 로그인, 브라우저 렌더링, RapidOCR 인식 품질은 별도 환경에서 평가한다.
