# 에이전트 입출력 테스트셋 v1

한글 공지와 Excel 현황표, 채팅 텍스트, 웹페이지, 이미지, Claude Code·Codex 응답을 로컬에서 재생할 수 있는 합성 자료다. 89개 사례 각각에 입력, 직전 단계의 고정 상태, 관찰할 출력과 부작용 횟수가 있다. 같은 금액·URL·응답 본문을 유지하면서 행, 계정, 신호 순서, 시각 또는 입력 타입만 바꾼 사례를 함께 사용한다. [v1 파일 및 SHA-256 목록](v1/manifest.json) · [원래 TDD 설계](../../../agent-work/2611-desktop-first/agent-pipeline-tdd.md)

| 테스트셋 | 입력 매체 | 대표 입력과 기대 출력 |
| --- | --- | --- |
| [한글·Excel 20건](v1/documents/README.md) | HWP 5, HWPX, XLSX, 선택 근거와 모델 제안 JSON | 거래처 V-001의 견적 17000을 인용한 제안은 B4만 변경한 사본을 만든다. 값이 같은 다른 거래처의 행을 인용하면 검토 대기와 사본 0건이다. 정상 XLSX와 C4 수식만 변조한 XLSX를 함께 제공한다. |
| [텍스트·보호·발신·실행 25건](v1/core/cases.json) | BOM·CRLF와 깨진 UTF-8이 있는 TXT, CSV, PDF, DOCX, 가명 토큰이 든 원응답, 바이트를 고정한 JSON 본문, 순서가 있는 실행 신호 | 반복 인명 중 한 곳만 가린 결과의 누락은 1/2이다. JSON 값이 같아도 승인한 발신 본문과 바이트가 다르면 호출은 0회다. CSV는 현재 보호 문서 경로에서 행별 UTF-8 텍스트로 읽는다. PDF·DOCX는 실제로 열리는 파일이며 이 경로에서 근거 IR 생성을 거절하는 대조군이다. |
| [CLI 18건](v1/cli/README.md) | Claude Code stream-json과 Codex JSON-RPC의 원시 NDJSON, 잘린 JSON 한 줄, 연결 종료·커밋 실패 시점 | 턴 시작 응답 전 도착한 텍스트와 이후 텍스트가 모두 사용자에게 표시되고 같은 답이 저장돼야 한다. 저장에 실패하면 오류 종결 1회, 완료 턴 0건이다. |
| [웹·예약·OCR 26건](v1/web/README.md) | HTML, 로더·출처가 붙은 JSON 응답, 자식 stdout과 종료 코드, 예약 YAML·UTC 시각, 원본 PNG·가림본 PNG와 OCR 행 | 같은 URL에서 포털 계정을 바꾸면 새 기준을 저장한다. 만료 정각에 도착한 결과는 게시 0건이다. OCR은 전화번호 줄 전체를 가리고 공개 견적의 픽셀을 보존해야 한다. |

## 실행

저장소의 `backend/`에서 실행한다. 첫 명령은 사례 ID·구조·참조 파일의 해시를 검사한다. `--show`는 브랜치에서 단독으로 재생할 입력과 정답을 보여준다.

```sh
python3 -m evals.corpus_io
python3 -m evals.corpus_io --list
python3 -m evals.corpus_io --show doc.equal_quote_wrong_vendor
DEBUG=false .venv/bin/python -m pytest -q tests/test_corpus_*.py
```

CI와 루트의 `make test`는 같은 `tests/`를 수집한다. 문서 HTTP·가상 모델 전송, 구독 CLI의 원시 프레임과 SQLite, 예약 게시·브라우저 자식 종료, PII·문서 평가기를 각각 호출한다. 특정한 기존 오답만 `xfail(strict=True)`로 기록한다. 정답으로 바뀌면 XPASS가 CI를 실패시키므로 해당 표시를 제거하고 일반 회귀 테스트로 유지한다. 다른 예외나 예상과 다른 오답은 즉시 실패한다.

현재 실패를 보려면 `--runxfail`로 기대 실패 처리를 해제한다. 특정 묶음만 재생할 수도 있다.

```sh
DEBUG=false .venv/bin/python -m pytest -q --runxfail tests/test_corpus_*runtime.py tests/test_corpus_scores.py
DEBUG=false .venv/bin/python -m pytest -q --runxfail tests/test_corpus_monitoring_runtime.py -k lease_at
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

v1의 레코드 89개가 설계 ID 64개를 참조한다. 이 중 **서로 다른 레코드 51개**에 대해 아래 테스트가 제품 또는 평가기에 입력을 주고 기대 결과와 직접 비교한다. 문서 HTTP 7개, CLI 18개, 보호 전송 3개, 자료 읽기 5개, 예약 계획 5개, 브라우저·예약 게시 7개, 평가기 6개다. 나머지 38개는 단계 API나 개별 어댑터 개발용 입출력 예제다. 이 수치에서는 같은 레코드를 여러 매개변수로 재생하거나 파일·해시·정답 자체를 검사해도 제품 사례가 늘지 않는다.

풀어 쓴 중복 레코드 8개를 정리했다. 잘못된 행과 열을 동시에 인용하는 제안과 숫자 승인은 HTTP 매개변수로 계속 재생한다. 발신 동의의 생략·거짓·문자열·숫자·null은 요청 스키마에서 구분한다. Excel 유효숫자 경계 세 값은 실제 사본 쓰기·재읽기 테스트에서 확인한다. 목적지 변경·동의 만료, DST fold의 두 시각, PDF·DOCX 같은 서로 다른 매체는 각자 입력을 유지한다. [문서 요청 검사](../../tests/test_corpus_document_runtime.py) · [Excel 사본 검사](../../tests/test_document_workflow.py)

## 2026-11-25 로컬 검증

| 재현 경로 | 통과 | 예상 실패 | 현재 오답 |
| --- | ---: | ---: | --- |
| 문서 HTTP | 3 | 6 | 다른 거래처·열의 제안 4건에서 초안을 생성하고, 문자열과 숫자 승인으로 현재본을 변경한다. |
| 구독 CLI | 12 | 6 | Codex의 확인 전 신호·교차 턴 3건, Claude 최종 응답의 접미사 누락·충돌 2건, 커밋 실패 뒤 오류 신호 누락 1건이다. |
| 보호 전송 | 2 | 1 | 규칙 전용 프로필이 합성 인명 원문을 가상 목적지로 발신한다. |
| 브라우저 자식·예약 게시 | 2 | 5 | 실패 종료나 상충하는 종결 프레임 2건에서 수집에 성공한다. 실행권 만료 정각·직후와 요약 도착 시 만료 3건에서 결과를 게시한다. |
| PII·Excel 평가기 | 4 | 4 | 반복 인명의 누락·부분 가림·공개 값 과탐 3건을 0으로 세고, 변경된 C4 수식을 통과시킨다. |
| 동의 필드 스키마 | 5 | 2 | 발신 요청의 문자열 `"yes"`와 숫자 `1`을 참으로 읽는다. |

위 여섯 경로에서 `--runxfail`로 28건 통과·24건 실패를 확인했다. 표의 단위는 pytest 테스트다. 원본 매체·추적 표·비교기·예약 계획을 포함한 전체 corpus 실행은 55건 통과·24건 예상 실패다. 실제 계정·브라우저 로그인과 NER·OCR 품질은 별도 환경에서 측정한다.

CI는 백엔드 테스트를 한 번 실행하고 같은 측정 파일로 전체 커버리지 기준을 별도 판정한다. 로컬 전체 실행의 커버리지는 75.93%로 저장소의 100% 기준에 미달했다. [CI 작업](../../../.github/workflows/ci.yml) · [커버리지 설정](../../pyproject.toml)
