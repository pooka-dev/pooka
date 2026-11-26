# 에이전트 입출력 테스트셋 v1

한글 공지와 Excel 현황표, 채팅 텍스트, 웹페이지, 이미지, Claude Code·Codex 응답을 로컬에서 재생할 수 있는 합성 자료다. 106개 사례 각각에 입력, 직전 단계의 고정 상태, 관찰할 출력과 부작용 횟수가 있다. 같은 금액·URL·응답 본문을 유지하면서 행, 계정, 신호 순서, 시각 또는 입력 타입만 바꾼 사례를 함께 사용한다. [v1 파일 및 SHA-256 목록](v1/manifest.json) · [원래 TDD 설계](../../../agent-work/2611-desktop-first/agent-pipeline-tdd.md)

| 테스트셋 | 입력 매체 | 대표 입력과 기대 출력 |
| --- | --- | --- |
| [한글·Excel 22건](v1/documents/README.md) | HWP 5, HWPX, XLSX, 선택 근거와 모델 제안 JSON | 거래처 V-001의 견적 17000을 인용한 제안은 B4만 변경한 사본을 만든다. 값이 같은 다른 거래처의 행을 인용하면 검토 대기와 사본 0건이다. 근거나 대상 행의 승인된 식별 값이 비어 있으면 미검증 표시와 함께 사본을 만든다. 정상 XLSX와 C4 수식만 변조한 XLSX를 함께 제공한다. |
| [텍스트·보호·발신·실행 28건](v1/core/cases.json) | BOM·CRLF와 깨진 UTF-8이 있는 TXT, CSV, PDF, DOCX, 가명 토큰이 든 원응답, 바이트를 고정한 JSON 본문, 순서가 있는 실행 신호 | 반복 인명 중 한 곳만 가린 결과의 누락은 1/2이다. 동의는 준비한 본문 바이트와 목적지에 묶이고, JSON 값이 같아도 승인한 발신 본문과 바이트가 다르면 호출은 0회다. 검증된 NER 프로필이 없으면 문자가 남은 외부 발신은 0회다. CSV는 현재 보호 문서 경로에서 행별 UTF-8 텍스트로 읽는다. PDF·DOCX는 실제로 열리는 파일이며 이 경로에서 근거 IR 생성을 거절하는 대조군이다. |
| [CLI 22건](v1/cli/README.md) | Claude Code stream-json과 Codex JSON-RPC의 원시 NDJSON, 잘린 JSON 한 줄, 연결 종료·커밋 실패 시점, 준비 단계의 요청과 완료 턴 | 턴 시작 응답 전 도착한 텍스트와 이후 텍스트가 모두 사용자에게 표시되고 같은 답이 저장돼야 한다. 저장에 실패하면 오류 종결 1회, 완료 턴 0건이다. 준비 단계는 동의·보호 여부를 확인하고 선택한 최근 턴까지 가명 처리한 입력을 만든다. |
| [웹·예약·OCR 32건](v1/web/README.md) | HTML, 로더·출처가 붙은 JSON 응답, 자식 stdout과 종료 코드, 예약 YAML·UTC 시각, 원본 PNG·가림본 PNG와 OCR 행 | 같은 URL에서 포털 계정 변경이 확인되면 새 기준을 저장한다. 확인되지 않은 계정·범위 차이는 비교·발신·기준 갱신 0건이다. 만료 정각에 도착한 결과는 게시 0건이다. OCR은 전화번호 줄 전체를 가리고 공개 견적의 픽셀을 보존해야 한다. |

## 실행

저장소의 `backend/`에서 실행한다. 첫 명령은 사례 ID·구조·참조 파일의 해시를 검사한다. `--show`는 브랜치에서 단독으로 재생할 입력과 정답을 보여준다.

```sh
python3 -m evals.corpus_io
python3 -m evals.corpus_io --list
python3 -m evals.corpus_io --show doc.equal_quote_wrong_vendor
DEBUG=false .venv/bin/python -m pytest -q tests/test_corpus_*.py
```

CI와 루트의 `make test`는 같은 `tests/`를 수집한다. 문서 HTTP·가상 모델 전송, 구독 CLI의 원시 프레임과 SQLite, 예약 게시·브라우저 자식 종료, PII·문서 평가기를 각각 호출한다. 재현된 기존 오답은 `xfail(strict=True)`로 기록하고, 정답으로 바뀌면 XPASS가 CI를 실패시키므로 표시를 제거해 일반 회귀 테스트로 유지한다. 2026-11-26 결정 반영 후 남은 예상 실패는 없다. 다른 예외나 예상과 다른 오답은 즉시 실패한다.

새 예상 실패를 추가했을 때는 `--runxfail`로 기대 실패 처리를 해제해 현재 오답을 볼 수 있다.

```sh
DEBUG=false .venv/bin/python -m pytest -q --runxfail tests/test_corpus_*runtime.py tests/test_corpus_scores.py
```

## 평가 API

[평가 앱](../eval_app.py)은 제품 앱과 분리된 FastAPI 앱이다. `POST /api/v1/eval/cases/{case_id}/runs`로 실행을 만들고 응답의 `route`를 `/api/v1/eval/runs/{run_id}` 뒤에 붙여 호출한다. 단계 실행기가 있는 사례는 제품 서비스의 결과를 정답과 비교해 `matches_oracle`과 첫 불일치 경로를 돌려준다. pytest로 비교하는 사례는 501과 실행기 파일을 반환한다. 계약이 정해지지 않아 보류한 사례가 생기면 같은 501에 보류 사유를 담는다. [단계 실행기](../stages.py)

```sh
DEBUG=false .venv/bin/python -m evals.report --out /tmp/eval-report.json
DEBUG=false .venv/bin/python -m pytest -q tests/test_eval_stage_app.py
```

## 개별 라이브러리에서 사용

1. 케이스의 `stage`와 `tdd_ids`로 작업을 고른다. 어댑터는 `input`과 `upstream_fixture`에서 입력·로컬 상태·재생 순서를 준비한다. `$file` 경로는 모두 `backend/` 기준이다. 호출 전 조립하는 저장소와 금고는 케이스마다 새로 만든다. 모델·CLI에는 케이스가 허용한 입력만 전달한다.
2. 단계의 실제 결과를 케이스의 `expected`에 명시된 관찰 항목으로 투영한다. 임의로 발급된 참조는 현재 방·실행의 실제 참조와 대응시킨다. 부작용은 가상 전송기의 호출 기록, 저장 후 새 SQLite 세션의 조회, 생성된 파일에서 읽는다. 관찰 구간과 입력 재생 방법은 각 자료군 설명에 있다.
3. 관찰값을 `{"case_id": "...", "output": {...}, "effects": {...}}` 형식으로 저장하고 `python3 -m evals.corpus_io --compare /경로/observation.json`을 실행한다. 숫자·불리언·문자열, 누락 필드, 배열 순서, 부작용 횟수도 대조한다. 일치 시 종료 코드 0, 결과 불일치 시 1, 입력이나 실행 환경 오류 시 2다.

예를 들어 `core.second_name_visible`은 평가기 자체에 고의로 덜 가린 텍스트 구간을 준다. 정상 평가기의 관찰 결과는 다음과 같다.

```json
{
  "case_id": "core.second_name_visible",
  "output": {"sensitive_count": 2, "missed": 1, "public_count": 2, "overmasked": 0},
  "effects": {"model_calls": 0}
}
```

산출물의 정답이 `{"$file": "..."}`이면 관찰값에는 `{"$artifact": "candidate.xlsx"}`처럼 관찰 JSON과 같은 디렉터리 아래 실제 출력 파일을 지정한다. Excel은 변경 시트의 XML과 나머지 ZIP 항목의 원래 바이트를 대조한다. PNG는 이미지 크기·픽셀·메타데이터를 검사하며 Pillow 또는 ffmpeg를 사용한다.

## 정답의 범위

각 `expected`는 해당 단계의 관찰 필드다. 도메인 상태·HTTP 응답·외부 발신·사용자에게 보인 텍스트·저장된 답변을 같은 값으로 간주하지 않는다. `core.privacy_prepare`의 검증 프로필은 고정 탐지 구간을 주입해 정책과 발신을 시험한다. 실제 NER의 탐지율, OCR 인식률, 구독 계정이나 실제 포털의 동작에는 독립 자료와 실행 환경이 필요하다.

v1의 레코드 106개가 설계 ID 67개를 참조한다. 60개는 [평가 앱](../eval_app.py)의 단계 실행기가 제품 서비스를 호출해 비교하고, 46개는 pytest 모듈이 제품 HTTP·CLI·브라우저 자식·평가기 경로에서 비교한다. 보류한 레코드는 없다. 레코드별 처리 방식은 `GET /api/v1/eval/cases`의 `disposition`에 있다. 같은 레코드를 여러 매개변수로 재생하거나 파일·해시·정답 자체를 검사해도 레코드 수는 늘지 않는다.

2026-11-26 사용자 결정으로 v1을 아래와 같이 바꿨다. 사례 17건을 추가했고 기존 정답 2건(`core.public_item_allowed`: 발신 1회 → 차단·발신 0회, `doc.right_quote`: `grounding`·`row_key` 관찰 추가)과 가명 토큰 형식(`[PII:KIND_scope_NN]` → `[P1#a7]`)을 갱신했다. [결정 기록](../../../agent-work/2611-desktop-first/progress/261125_025_agent-stage-apis.md)

풀어 쓴 중복 레코드 8개를 정리했다. 잘못된 행과 열을 동시에 인용하는 제안과 숫자 승인은 HTTP 매개변수로 계속 재생한다. 발신 동의의 생략·거짓·문자열·숫자·null은 요청 스키마에서 구분한다. Excel 유효숫자 경계 세 값은 실제 사본 쓰기·재읽기 테스트에서 확인한다. 목적지 변경·동의 만료, DST fold의 두 시각, PDF·DOCX 같은 서로 다른 매체는 각자 입력을 유지한다. [문서 요청 검사](../../tests/test_corpus_document_runtime.py) · [Excel 사본 검사](../../tests/test_document_workflow.py)

## 2026-11-26 로컬 검증 (결정 반영 전)

| 재현 경로 | 통과 | 예상 실패 | 검증 결과 |
| --- | ---: | ---: | --- |
| 문서 HTTP | 5 | 4 | 문자열과 숫자 승인 요청은 422로 거절된다. 다른 거래처·열의 근거로 초안이 생기는 4건은 남아 있다. |
| 구독 CLI | 23 | 0 | Codex의 확인 전 신호를 보존하고 프레임 수·바이트 한도, 다른 턴과 잘못된 모델을 검사한다. Claude 최종 응답과 저장 실패 종결을 대조한다. |
| 보호 전송 | 3 | 0 | 규칙 전용 프로필의 외부 발신 2건은 미리보기에서 차단되고 발신 0회다. 검증 프로필은 미리보기 바이트 그대로 1회 발신한다. |
| 브라우저 자식·예약 게시 | 11 | 0 | 실패 종료, 복수·배열 결과를 거절한다. 만료 정각의 요약 준비·발신·게시와 SQLite 쓰기 대기 중 만료를 검사한다. |
| PII·Excel 평가기 | 9 | 0 | 반복·부분 마스킹 오류, 변경된 수식과 허용 셀의 추가 값 표현을 검출한다. |
| 문서 동의 필드 스키마 | 7 | 0 | JSON 불리언과 생략을 처리하고 문자열·숫자·`null`을 거절한다. |

기존 예상 실패 24건 중 19건을 일반 회귀 테스트로 전환했다. 표의 단위는 pytest 테스트다. 원본 매체·추적 표·비교기·예약 계획을 포함한 전체 corpus 실행은 84건 통과·5건 예상 실패다. 실제 계정·브라우저 로그인과 NER·OCR 품질은 별도 환경에서 측정한다. [구현과 검증 기록](../../../agent-work/2611-desktop-first/progress/261126_001_agent-corpus-green.md)

## 2026-11-26 결정 반영 후 검증

남은 예상 실패는 0건이다. 백엔드 전체는 911건 통과, 선택 런타임(kordoc·Chromium 등)이 없을 때의 건너뜀 9건이다. `python -m evals.report`는 106건 중 실행기 60건이 정답과 일치하고 46건은 pytest 모듈이 비교한다. 브라우저 사례는 Playwright Chromium 대체 실행기로 제품 스크립트를 실행하며, 실제 ego-lite 검증은 별도로 남는다. [결정과 구현 기록](../../../agent-work/2611-desktop-first/progress/261125_025_agent-stage-apis.md)

CI는 백엔드 테스트를 한 번 실행하고 같은 측정 파일로 전체 커버리지 기준 75%를 판정한다. [CI 작업](../../../.github/workflows/ci.yml) · [커버리지 설정](../../pyproject.toml)
