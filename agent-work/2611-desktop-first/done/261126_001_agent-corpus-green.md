---
id: 261126_001_agent-corpus-green
date: 2026-11-26
task: agent-corpus-green
epic: 2611-desktop-first
status: done
started-at: 2026-11-26
completed-at: 2026-11-26
branch: feat/agent-corpus-green
related-code:
  - backend/app/schemas/documents.py
  - backend/app/schemas/monitor.py
  - backend/app/repositories/monitor.py
  - backend/app/services/protected_runtime/cli.py
  - backend/app/services/monitoring/browser.py
  - backend/app/services/monitoring/service.py
  - backend/app/services/monitoring/summary.py
  - backend/evals/protected_documents.py
  - backend/evals/document_matrix.py
spec: [docs/specs/document-review.md, docs/specs/protected-runtime.md, docs/specs/desktop-runtime.md]
adr: [docs/adr/0003-agent-runtime-contract.md, docs/adr/0004-outbound-privacy-boundary.md]
review: 2026-11-26 묶음 1~5 독립 검토와 경계 회귀 확인. 묶음 6·7 독립 리뷰 3회 반영
acceptance:
  - 묶음 1~5의 예상 실패 19건이 일반 회귀 테스트로 통과한다
  - 사용자 결정 뒤 묶음 6·7의 예상 실패 5건도 일반 회귀로 바꿔 strict xfail이 0건이다
  - make lint와 make test를 통과하고 기존 커버리지 기준의 결과를 기록한다
links: [261125_011_agent-pipeline-eval, 261125_016_document-contracts, 261125_022_agent-runtime-contract, 261125_010_chat-room-web-monitoring, 261125_003_local-pii-and-model-routing]
---

# v1 테스트셋의 재현된 오답 수정

## 목표

`test/agent-corpus-v1`(`281ae4d`)은 실제 제품 경로에서 재현한 오답 24건을 `xfail(strict=True)`로 고정했다. 2026-11-26 먼저 묶음 1~5의 19건을 고쳤다. 묶음 6·7의 5건은 같은 날 사용자 결정을 받아 고쳤다.

- 문자열·숫자로 보낸 승인과 외부 발신 동의가 거부된다.
- Claude Code·Codex 응답의 앞부분이나 뒷부분이 사라지지 않고, 저장에 실패한 턴이 성공으로 보이지 않는다.
- 만료된 예약 실행과 비정상 종료한 브라우저의 결과가 게시되지 않는다.

PII·Excel 평가기에서도 잘못된 가림과 사본 변조를 재현해 채점 오류를 수정한다. [TDD 설계](../agent-pipeline-tdd.md) · [v1 테스트셋](../../../backend/evals/corpus/README.md) · [평가 작업](../progress/261125_011_agent-pipeline-eval.md)

## TDD 규칙

각 묶음의 RED는 이미 고정돼 있다. 새 테스트를 먼저 쓰지 않고 아래 순서를 따른다.

1. **RED 확인.** 묶음의 노드 ID를 `--runxfail`로 실행해 기록된 오답으로 실패하는지 본다.
2. **GREEN.** 해당 제품 코드만 최소한으로 고친다. `strict=True`이므로 고치는 순간 XPASS로 실패한다. 같은 변경에서 그 사례의 xfail 표시를 지운다. 표시 위치는 아래 표에 적었다.
3. **회귀 확인.** 묶음의 corpus 테스트와 해당 기존 테스트 파일을 다시 실행하고, 마지막에 `make test`를 실행한다.
4. **REFACTOR.** 녹색을 유지하며 정리한다. 정답 JSON과 매니페스트 해시는 바꾸지 않는다. 정답이 틀렸다고 판단되면 수정을 멈추고 근거를 메모에 남긴 뒤 검토를 받는다.

묶음별로 RED와 회귀 결과를 확인한다. Git 커밋은 작업 관리 규칙에 따른다.

## 묶음별 계획

| 순서 | 묶음 | 건수 | 최초 RED 노드 (`backend/tests/`) | 초기 xfail 표시 |
| ---: | --- | ---: | --- | --- |
| 1 | 승인·발신 동의의 JSON 불리언 | 4 | `test_corpus_document_runtime.py::test_review_approval[doc.text_approval]`, `[doc.numeric_approval]`, `::test_execute_consent_requires_a_json_boolean[dispatch-string]`, `[dispatch-number]` | 같은 파일 `COERCED_APPROVAL`, `COERCED_CONSENT` |
| 2 | 평가기 채점 | 4 | `test_corpus_scores.py::test_privacy_measure_scores_each_occurrence[core.second_name_visible]`, `[core.partial_second_name]`, `[core.first_public_masked]`, `::test_document_matrix_scores_workbook_pair[doc.formula_corrupted]` | 같은 파일 `occurrence_bug`, 매개변수의 `xfail` |
| 3 | 브라우저 자식 결과 판정 | 2 | `test_corpus_monitoring_runtime.py::test_browser_child_result[web.child_exit_error]`, `[web.child_two_results]` | 같은 파일 `known(...)` |
| 4 | 예약 실행권 만료 | 3 | `test_corpus_monitoring_runtime.py::test_publish_observes_lease_before_cleanup[schedule.lease_at]`, `[schedule.lease_after]`, `[schedule.expires_after_dispatch]` | 같은 파일 `known(...)` |
| 5 | 일반 CLI 신호와 저장 | 6 | `test_corpus_cli_runtime.py::test_subscription_cli[cli.codex_early_delta]`, `[cli.codex_early_completion]`, `[cli.codex_interleaved]`, `[cli.claude_partial_final]`, `[cli.claude_conflicting_final]`, `[cli.claude_commit_failure]` | 같은 파일 `KNOWN_RESULTS` |
| 6 | 근거와 대상 셀의 대응 | 4 | `test_corpus_document_runtime.py::test_grounded_model_proposal[doc.wrong_vendor]`, `[doc.wrong_field]`, `[doc.wrong_vendor_field]`, `[doc.equal_quote_wrong_vendor]` | 같은 파일 `WRONG_EVIDENCE` |
| 7 | 규칙 전용 프로필의 자유 본문 발신 | 1 | `test_corpus_privacy_runtime.py::test_protected_excerpt_across_managed_transport[core.name_rules_only]` | 같은 파일 `known_failure(...)` |

### 1. 승인·발신 동의의 JSON 불리언 (`CTR-03`, `OUT-04`, `PUB-07`)

- **원인.** [schemas/documents.py:100](../../../backend/app/schemas/documents.py#L100)의 `confirm_unverified: bool`과 [:107](../../../backend/app/schemas/documents.py#L107)의 `allow_external: bool`이 Pydantic의 느슨한 변환으로 `"yes"`·`1`을 `True`로 받는다.
- **수정.** 두 필드를 `StrictBool`로 바꾼다. 생략하면 `False`, `null`과 다른 타입은 422를 유지한다. 이 동작은 `test_review_approval_omission_and_null`이 이미 고정하고 있다.
- **함께 볼 곳.** 예약 생성과 수정의 `allow_external`도 JSON 불리언으로 제한한다. 두 스키마의 문자열 거절을 각각 매개변수 테스트로 확인한다. [예약 스키마](../../../backend/app/schemas/monitor.py) · [예약 테스트](../../../backend/tests/test_monitoring.py)
- **프런트엔드.** 기존 요청이 JSON 불리언을 보내는지 `frontend/src/`에서 확인한다. 문자열을 보내는 곳이 있으면 같은 변경에서 고친다.

### 2. 평가기 채점 (`PII-02`, `XLS-08`, `API-07`)

- **PII.** [protected_documents.py:47](../../../backend/evals/protected_documents.py#L47)가 `row["text"].index(sensitive)`로 첫 등장 위치만 검사한다. 공개값도 `public not in masked`로 문자열 전체 포함 여부만 본다.
  - 정답 행이 문자열 대신 구간 목록 `[[start, end], ...]`을 받도록 바꾼다. 형식은 v1의 `unicode_code_point`, `half_open`이다.
  - 보호 구간마다 누락을, 공개 구간마다 과탐을 센다.
  - [protected_document_cases.json](../../../backend/evals/protected_document_cases.json)도 같은 형식으로 옮긴다. 기존 문자열 형식은 남기지 않는다.
- **Excel.** [document_matrix.py:125](../../../backend/evals/document_matrix.py#L125)는 `C4`가 편집 불가인지만 확인한다. 수식 문자열이 바뀌었는지는 비교하지 않는다. 원본과 사본의 시트 XML에서 허용 셀 이외의 값·수식·병합을 비교하고, 수정 시트 외 ZIP 항목의 바이트를 비교한다. 이 비교는 [corpus_io.py](../../../backend/evals/corpus_io.py)의 Excel 비교기를 재사용한다.
- **대조군.** 항상 0을 반환하는 구현을 실패시키는 기존 대조군이 녹색으로 남아야 한다.

### 3. 브라우저 자식 결과 판정 (`WEB-07`)

- **원인.** [browser.py:85](../../../backend/app/services/monitoring/browser.py#L85)는 종료 코드를 보지 않는다. 또 stdout을 뒤에서부터 읽어 처음 만난 유효한 `POOKA_RESULT`를 채택한다. 그래서 다음 세 경우를 막지 못한다.
  - 종료 코드 1에도 성공으로 처리한다.
  - 로그인 대기와 수집 성공이 연달아 와도 마지막 줄을 채택한다.
  - JSON 배열 한 줄이 오면 `AttributeError`가 난다.
- **수정.**
  - `proc.returncode == 0`과 `POOKA_RESULT` 줄이 정확히 1개일 때만 결과를 해석한다.
  - 결과가 `dict`가 아니면 `BROWSER_ERROR`로 처리한다.
  - 기존 상태별 검증(글자 수 상한, PNG 서명, `space` 정수)은 유지한다.
- **추가 RED.** 배열 한 줄 사례는 v1에 없다. [test_monitoring.py](../../../backend/tests/test_monitoring.py)에 1건 추가한다.

### 4. 예약 실행권 만료 (`SCH-08`, `WEB-12`)

- **원인.** [service.py:273](../../../backend/app/services/monitoring/service.py#L273)의 `publish`는 `active_id`와 상태만 확인하고 `lease_until`은 보지 않는다. 그래서 정리 워커가 돌기 전에는 만료된 실행도 게시된다. [summary.py:42](../../../backend/app/services/monitoring/summary.py#L42)의 `prepare`도 만료 여부를 보지 않고 `SUMMARIZING`으로 넘어간다.
- **수정.**
  - `publish`와 `prepare`의 소유권 확인 쿼리에 `MonitorRun.lease_until > now` 조건을 넣는다.
  - `now`는 호출자가 주입한다. 기존 정리 기준이 `lease_until <= now`이므로 경계는 반열림으로 맞춘다. 정각은 만료다.
  - 만료된 실행은 게시·기준 교체·메시지 생성 0건으로 끝난다. 예약 워커가 기존 정리 경로에서 `EXPIRED`를 기록한다.
  - `WAITING_AUTH`로 실행권을 연장하는 기존 동작은 유지한다.
- **확인.** `expires_after_dispatch`는 발신이 이미 1회 일어났고 이후 증가분이 0인지를 본다. 발신을 다시 시도하지 않는지 함께 확인한다.

### 5. 일반 CLI 신호와 저장 (`CLI-05`, `CLI-08`, `CLI-09`, `CLI-12`, `CLI-13`)

[022 계약](../progress/261125_022_agent-runtime-contract.md)의 일반 CLI 신호와 저장 조건을 적용한다.

- **Codex의 확인 전 알림.** [cli.py:115](../../../backend/app/services/protected_runtime/cli.py#L115)의 `_rpc`는 응답 ID가 올 때까지 다른 알림을 버린다. 그래서 `turn/start` 응답 전에 온 delta와 `turn/completed`가 사라진다.
  - `turn/start` 호출에 한해, 같은 `threadId`의 알림을 최대 N개(예: 256개, 1 MB)까지 보관한다.
  - 응답으로 턴 ID를 확인한 뒤 보관분 중 해당 `turnId`만 순서대로 처리한다.
  - 상한을 넘으면 `ExternalServiceError`로 처리한다.
  - 다른 턴과 다른 스레드의 알림은 폐기한다(`codex_interleaved`).
- **Claude 최종 텍스트 대조.** [cli.py:299](../../../backend/app/services/protected_runtime/cli.py#L299)는 delta를 하나라도 보냈으면 `result.result`를 무시한다.
  - delta 누적값을 보관한다.
  - `result`가 누적값으로 시작하면 나머지 접미부를 내보낸다(`claude_partial_final`).
  - 둘이 같으면 아무것도 내보내지 않는다.
  - 접두 관계가 아니면 오류로 처리하고 저장하지 않는다(`claude_conflicting_final`).
  - delta가 없으면 지금처럼 전체를 내보낸다.
- **커밋 실패.** [cli.py:411](../../../backend/app/services/protected_runtime/cli.py#L411)의 저장 블록에서 `SQLAlchemyError`가 잡히지 않고 호출자에게 전파된다.
  - 이 예외를 잡아 `error` 이벤트를 1회 보내고 스트림을 정상 종료한다.
  - `done`과 턴 저장은 0건이다. 방의 수정 시각은 트랜잭션과 함께 롤백된다.
  - 예외 메시지에는 DB 내용을 넣지 않는다.

### 6. 근거와 대상 셀의 대응 (`PRO-08`, `ENT-01`, `E2E-01`)

- **원인.** [facade.py:50](../../../backend/app/services/documents/facade.py#L50)의 `_supported`는 숫자 값과 인용문 숫자의 일치만 확인한다. 근거가 대상과 같은 거래처의 같은 필드인지는 보지 않는다. 지금의 `Evidence`와 `Target`에는 이를 판정할 필드가 없다.
  - `Evidence`에는 `column_header`만 있고 행 식별 값이 없다.
  - `Target`에는 `field_hint`만 있고 행 라벨이 없다.
- **결정 전 제안.** 아래 두 필드를 추가한다. 이는 [016 문서 계약](../progress/261125_016_document-contracts.md)의 변경이다.

  | 계약 | 추가 필드 | 채우는 값 |
  | --- | --- | --- |
  | `Evidence` | `row_key` | 같은 표 행의 식별 열 값 |
  | `Target` | `row_key` | 같은 시트 행의 라벨 셀 값 |

- **결정 전 판정안.** 직접 근거로 인정하려면 아래 세 조건이 모두 맞아야 한다. 하나라도 비교할 수 없으면 `REVIEW_REQUIRED`, 초안 0건으로 처리한다. 빈 식별 값은 결정에서 경고와 함께 초안으로 바뀌었다([최종 사양](#최종-사양)).
  - `column_header`가 `field_hint`와 일치한다.
  - 정규화한 `row_key`가 서로 일치한다.
  - 값이 일치한다.
- **회귀 위험.** `notice.hwpx` 기반의 기존 정상 흐름이 `REVIEW_REQUIRED`로 바뀌지 않는지 [test_document_workflow.py](../../../backend/tests/test_document_workflow.py) 전체로 확인한다.
- **결정 전 질문.** 답은 아래 [결정](#결정)에 있다.
  1. 행 식별 열을 무엇으로 정할지. 선택지는 표의 첫 열, `거래처코드`처럼 사용자가 승인한 식별 열, 또는 방 사전의 엔티티 연결(`ENT-01`)이다. v1 정답은 어느 쪽으로도 통과한다.
  2. 대상 시트에서 행 라벨이 비어 있을 때 검토 대기로 둘지.

### 7. 규칙 전용 프로필의 자유 본문 발신 (`PII-01`, `PII-08`, `OUT-02`)

- **원인.** 검증된 NER 프로필이 없는 규칙 전용 상태에서는 표지 없는 인명(`김가람`)을 탐지하지 못한다. 그런데도 외부 목적지로 발신된다. [engines.py:267](../../../backend/app/services/protected_runtime/engines.py#L267)에 이를 막는 조건이 없다.
- **고정된 정답.**
  - `core.name_rules_only`는 발신 0회로 차단한다.
  - `core.public_item_allowed`(같은 규칙 전용, `품목 TEST-ITEM-003`)는 1회 발신한다.
  - `core.name_verified_profile`은 가명화한 뒤 1회 발신한다.
- **결정 전 제안.** 규칙 전용 프로필에서 외부 목적지로 보낼 근거 본문이 있다고 하자. 근거에 인명 후보(한글 성씨 사전과 2~3음절 조합, 방 사전에 없는 표기)가 하나라도 있으면 `ProtectionError`로 막는다. 검증된 NER 프로필이 있으면 지금처럼 가명화한다. 이 방식은 미탐지보다 차단을 택한다(fail closed).
- **결정 전 질문.** 사용자는 휴리스틱 대신 전면 차단을 택했다. 아래 [결정](#결정)에 있다.
  1. 휴리스틱 오탐(성씨로 시작하는 일반 명사)에 대해 사용자가 확인한 뒤 진행하는 길을 줄지.
  2. 같은 규칙을 일반 구독 CLI 경로에도 적용할지. CLI는 `PII_MODE` 정책을 따르므로 이번 범위에서는 제외를 권한다.

## 범위

- **포함.** 묶음 1~7의 제품·평가기 구현과 기존 xfail 24건의 일반 회귀 전환, 경계 대조 및 사양 갱신. 묶음 6·7은 사용자 결정 후 같은 브랜치에서 구현했다.
- **후속.**
  - 실행기가 없던 v1 예제는 [261126_011](261126_011_stage-eval-contracts.md)의 단계 실행기로 모두 연결했다.
  - 실제 계정·포털·NER 품질 측정(`NAT-*`)은 별도 작업으로 둔다.

## 완료 조건

- [x] 묶음 1~5의 기존 RED 19건을 기본 수집에서 일반 통과로 확인한다.
- [x] 묶음 6·7의 기존 RED 5건을 사용자 결정에 따라 고치고 strict xfail 0건을 확인한다.
- [x] v1 사례와 고정 해시를 확인한다(구현 시작 89건, 결정 반영 후 106건).
- [x] `make lint`, `make test`, CI의 백엔드 커버리지 기준을 확인한다.
- [x] 두 평가기를 실행하고 현재 사양을 갱신한다. [문서](../../../docs/specs/document-review.md) · [보호 실행](../../../docs/specs/protected-runtime.md) · [데스크톱](../../../docs/specs/desktop-runtime.md)
- [x] 별도 리뷰 세션에서 실패 경로와 회귀를 재현한 뒤 보완한다.

## 최종 사양

| 묶음 | 확인한 동작 |
| --- | --- |
| 승인과 발신 동의 | 문서 승인·실행과 예약 생성·수정의 동의 타입을 엄격하게 읽는다. 문서의 거짓·생략 기본값과 예약 수정에서 생략한 필드의 기존 값 보존을 적용한다. |
| PII와 Excel 채점 | 원문 Unicode 반열린 구간별 누락·과탐을 집계한다. Excel 변경 값·타입과 허용한 값 표현 밖의 시트 XML, 다른 ZIP 항목을 각각 확인한다. |
| 브라우저 자식 | 종료 코드 0과 단일 JSON 객체 결과가 모두 있어야 후속 처리로 넘긴다. |
| 예약 실행권 | 쓰기 잠금 획득 뒤 요약 준비와 게시의 만료를 대조한다. 준비 후 발신 직전에도 만료를 확인한다. |
| 일반 CLI | Codex의 초기 알림은 같은 스레드 최대 256개·1 MiB 범위에서 턴 확인 뒤 순서대로 처리한다. Claude는 최종 응답의 접두 관계를 대조한다. 저장 실패는 `error` 한 번으로 종료한다. |
| 근거와 대상 행 | 실행 요청의 `entity_binding`이 승인된 식별 열과 대상 행(라벨 셀·식별자)을 준다. `Evidence.row_key`는 같은 표 행의 식별 열 값, `Target.row_key`는 라벨 셀이 승인 라벨과 같을 때의 식별자다. 값·열·행이 모두 맞아야 `verified`다. 두 행 키가 있고 다르면 `REVIEW_REQUIRED`, 초안 0건이다. 어느 쪽이든 비면 `unverified_row`, `row_key: null`로 초안까지 진행하고 셀 카드에 경고를 보인다. 확정은 승인이 필요하다. 계약 표는 [016](../progress/261125_016_document-contracts.md#행열-대응)에 있다. |
| 규칙 전용 외부 발신 | 검증된 NER 프로필이 없으면 토큰을 뺀 지시·대상·근거에 Unicode 문자가 남은 외부 문서 요청을 미리보기부터 막고 발신 0회다. 앱 고정 문구와 정확히 같은 필드는 검사에서 뺀다. 일반 구독 CLI는 바뀌지 않는다. |

## 예외 케이스

- 실행권 만료 정각부터 발신·게시를 차단한다. 다음 예약 정리에서 실행을 `EXPIRED`로 바꾼다. 만료 전의 로그인 대기는 같은 공간의 재개 시간을 한 시간 연장한다.
- Claude의 최종 응답이 이미 받은 내용과 충돌하거나 SQLite 저장에 실패하면 완료 턴은 0건이다. 커밋 오류의 상세 내용은 스트림에 넣지 않는다.
- 종료 코드 오류, 복수 결과, 배열 결과를 브라우저 오류로 처리한다. Excel은 중복 값 표현과 수식 변조도 검출한다.
- 값을 담은 인용 셀만 열을 비교하고 나머지는 행 기준으로 쓴다. 목록 밖 헤더도 원문을 비교한다. 오래된 바인딩·식별 열 중복은 검토 대기, 빈 식별 값·헤더 없음은 경고와 함께 초안, 바인딩 없음은 실행 단위 알림이다. 원인별 진단 코드(`ROW_KEY_EMPTY`, `ROW_KEY_STALE_BINDING` 등)를 저장한다.
- `견적액(원)`과 `견적액`, `견적 금액` 같은 표기 차이는 검토 대기로 간다(방 단위 헤더 별칭으로 해결 예정). 바인딩 있는 합계 행은 식별 값이 비어 경고와 함께 초안까지 가고, 바인딩 없는 실행은 표 반복을 검사하지 않고 실행 단위 알림만 보인다.
- 대상 식별자는 실행마다 보내는 승인 행 바인딩에서만 읽고 방 단위로 저장하지 않는다. 바인딩을 만드는 화면은 아직 없다. 식별자 비교는 대소문자를 구분한다.

## 결정

24개 초기 오답을 모두 수정했다. 묶음 1~5의 19건을 먼저 고치고, 근거 대응 4건과 규칙 전용 발신 정책 1건은 아래 사용자 결정 후 고쳤다. 외부 발신 경계는 [ADR 0004](../../../docs/adr/0004-outbound-privacy-boundary.md)에 기록했다.

### 2026-11-26 사용자 결정 (묶음 6·7)

| 묶음 | 결정 | 이유와 영향 |
| --- | --- | --- |
| 6 행 식별 기준 | 사용자가 승인한 식별 열(`거래처코드` 등)의 값을 `row_key`로 쓴다. 근거와 대상의 값이 모두 있고 다르면 `REVIEW_REQUIRED`, 초안 0건이다. | 동명 거래처를 구분한다. v1 정답(`V-001` 대 `V-002`·`V-003`)과 맞는다. |
| 6 빈 식별 값 | 근거·대상 중 어느 쪽이든 식별 값이 비면 검토 대기로 보내지 않는다. `row_key: null`과 미검증 표시를 붙여 초안까지 진행하고 사용자에게 알린다. null끼리는 일치로 보지 않는다. 확정은 계속 사용자 승인이 필요하다. | 검토 대기가 지나치게 많아지는 것을 피한다. 빈 식별 값 사례를 v1에 추가한다. |
| 7 규칙 전용 외부 발신 | 검증된 NER 프로필이 없으면 자유 본문의 외부 발신을 모두 막는다. 인명 후보 휴리스틱은 쓰지 않는다. 일반 구독 CLI는 `PII_MODE` 정책을 그대로 따른다. | 휴리스틱은 한국어 전용이라는 단점이 있다. `core.public_item_allowed` 정답을 `BLOCKED`, 발신 0회로 바꾼다(사용자 승인). |
| 6 바인딩 없는 실행 | 앱이 식별 열 바인딩을 보내지 않은 실행은 카드마다 경고하지 않고 실행 단위로 한 번 알린다. 식별 열을 승인하는 화면은 별도 UI 설계로 진행한다. | 모든 카드에 같은 경고가 붙으면 경고가 무시된다. 바인딩이 있는데 값이 빈 행은 카드 경고를 유지한다. |
| 6 맞지 않는 식별 값 | 승인한 라벨이 지금 행과 다른 오래된 바인딩, 식별 열이 둘인 근거는 `REVIEW_REQUIRED`, 초안 0건이다. | 빈 값과 달리 다른 행일 수 있다는 신호다(독립 리뷰 지적 후 결정). |
| 7 웹 변경 요약 | 웹 변경 요약도 같은 규칙을 따른다. 검증된 NER 프로필이 없으면 토큰을 뺀 본문에 문자가 남은 외부 요약은 연결·발신 0건으로 막는다. | 페이지 차이에도 이름이 들어갈 수 있다. |
| 7 앱 고정 문구 | 앱이 직접 쓴 문서 지시문과 대상 기본 문구는 사용자 자료가 없으므로, 필드 원문이 그 문구와 정확히 같을 때만 자유 본문 검사에서 뺀다. | 구현 후 고정 지시문 때문에 모든 외부 문서 실행이 막히는 문제가 드러나 추가로 결정했다. 헤더나 근거 본문에 문자가 있으면 여전히 막힌다. |

이 결정 범위에서 v1 정답과 매니페스트 해시를 바꾸는 것을 허용했다.

사용자 원문 답변(2026-11-26):

- 묶음 6: "권장대로 b로 진행, 비어있는 경우 검토 대기를 하면 너무 많아 null 로 처리 이후 사용자 보고"
- 묶음 7: "a로 묶이면 단점은 kor 에 들어감, b로 진행"

## 검증

- 수정 전 각 묶음을 `--runxfail`로 재생했다.
- **묶음 1~5 후.** corpus 84건 통과와 예상 실패 5건(묶음 6·7). `make lint`와 `make test` 통과, 전체 백엔드 588건 통과·선택 런타임·의존성 13건 건너뜀·예상 실패 5건. CI와 같은 커버리지 판정에서 76.07%로 기준 75%를 통과했다. `uv run --directory backend python -m evals.corpus_io`로 v1의 89개 정답과 해시를 확인했다. 같은 시점 `evals.protected_documents`는 규칙 전용 경로에서 12개 중 1개 누락, 공개 8개 과탐 0건, 복원 11건 성공을 기록했다. `evals.document_matrix`는 한글 10건과 Excel 5건에서 불일치 0건이다.
- 독립 검토에서 SQLite 쓰기 잠금 대기 중 만료, Excel 대상 셀의 중복 값과 호환성 네임스페이스 변경, Codex 원시 바이트 상한 및 알림 형태를 확인해 보완했다. 로그인 대기의 실행권 연장과 커밋 실패 롤백도 확인했다.
- **묶음 6·7 후.** strict xfail 5건을 모두 일반 회귀로 바꿨다. `doc.correct_wrong_vendor`는 제품 `/correct` 경로로 재생한다. v1 변경: `core.public_item_allowed` 정답을 차단·발신 0회로 바꾸고, `doc.right_quote`에 `grounding`·`row_key` 관찰을 더했다. `doc.target_identifier_empty`, `doc.evidence_identifier_empty`, `doc.stale_binding`과 픽스처 `line-items-blank-code.hwpx`를 추가했다.
- **최종.** `make lint` 통과, 백엔드 985건 통과·9건 건너뜀·예상 실패 0건, 커버리지 80%, `evals.report` 106건 실패 0건, 계약 스냅샷 일치, 프런트엔드 단위 테스트 109건 통과.
- **묶음 6·7 독립 리뷰(2026-11-26, 3회).** 1차에서 열 비교가 알려진 헤더에만 적용되는 문제 등 중간 4건, 2차에서 그룹 헤더 아래 같은 이름의 열(높음), 3차에서 2차 수정의 회귀 3건(높음: 넓은 표를 항목표로 오인, 괄호 수식어·단위 제거)이 나왔다. 모두 반영했고 리뷰어의 재현 사례는 전부 검토 대기·초안 0건이다. 원칙: 검토 대기가 늘어도 틀린 값을 검증됨으로 보내지 않는다.
