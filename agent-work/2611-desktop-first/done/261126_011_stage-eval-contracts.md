---
id: 261126_011_stage-eval-contracts
date: 2026-11-26
task: stage-eval-contracts
epic: 2611-desktop-first
status: done
started-at: 2026-11-26
completed-at: 2026-11-26
branch: feat/agent-corpus-green
related-code:
  - backend/pipeline/contracts/
  - backend/evals/eval_app.py
  - backend/evals/stages.py
  - backend/evals/report.py
  - backend/evals/corpus/
  - backend/app/schemas/documents.py
  - backend/app/services/protected_runtime/engines.py
  - backend/app/services/monitoring
  - backend/tests/test_eval_stage_app.py
  - backend/tests/test_pipeline_contracts.py
  - backend/tests/test_corpus_document_runtime.py
spec: [docs/specs/document-review.md, docs/specs/protected-runtime.md, docs/specs/desktop-runtime.md]
adr: [docs/adr/0003-agent-runtime-contract.md, docs/adr/0004-outbound-privacy-boundary.md]
review: 2026-11-26 평가 API 독립 리뷰 11건과 결정 반영분 독립 리뷰 3건(보호 전송·문서·웹), 재리뷰 2회의 지적을 모두 반영
acceptance:
  - 제품 앱과 분리된 평가 FastAPI 앱이 v1 사례를 단계 경로로 실행하고 정답과 비교한다
  - 단계 요청·결과와 016 문서 DTO를 앱 없이 import하는 공용 계약 패키지에 두고 JSON Schema 스냅샷을 대조한다
  - 2026-11-26 사용자 결정 8건을 구현하고 v1 106건에서 보류 사례와 사례 없는 계획 경로가 0건이다
links: [261125_025_agent-stage-apis, 261125_016_document-contracts, 261125_022_agent-runtime-contract, 261126_001_agent-corpus-green]
---

# 단계 평가 앱과 공용 계약 패키지

[025 단계 API 계획](../progress/261125_025_agent-stage-apis.md)에서 구현을 마친 부분을 분리했다. 단계별 독립 설치(CTR-07)와 한 단계 교체 조립(CTR-06)은 025에 남는다.

## 최종 사양

| 구성 | 동작 |
| --- | --- |
| [평가 앱](../../../backend/evals/eval_app.py) | `/api/v1/eval`의 케이스 목록, 케이스에 묶인 실행 발급, 단계 경로(API-08의 17개와 `/score/privacy`). 앱별 Bearer 토큰을 미들웨어가 본문 파싱 전에 확인한다(401). 미등록 케이스·실행 404, 다른 단계 경로·재호출 409, 형태 오류 422, pytest로 비교하는 사례 501. 요청 본문은 `schema_version`만 받는다. 제품 앱에는 등록하지 않는다. |
| [단계 실행기](../../../backend/evals/stages.py) | 제품 서비스에 사례 입력을 넣고 결과를 정답의 필드 구성으로 바꿔 비교한다. `/extract`, `/replay`, `/validate`, `/draft`, `/schedule/plan`, `/resolve`, `/workflow/replay`, `/consent`, `/cli/prepare`, 웹 단계를 포함한다. `EffectTrap`이 HTTP 발신, 초안 생성, 확정본 이동, 모니터 게시, 규칙 생성, 브라우저 실행 호출 수를 실측한다. |
| [보고서](../../../backend/evals/report.py) | `python -m evals.report [--out] [--case]`. 일치 0, 불일치 1, 하네스 오류 2로 종료한다. 필드 경로 외의 입력값을 기록하지 않는다. |
| [공용 계약](../../../backend/pipeline/contracts/) | 단계 봉투·요청·결과(`StageResult`, `StageRequest`, `RunCreated`, `Observation`, 오류 코드)와 016 DTO(`SourceIR`, `Evidence`, `Target`, `ModelProposal`, `Proposal`, `ReviewedChange`). FastAPI·SQLAlchemy·`app` 없이 import된다. `app/schemas/documents.py`는 같은 객체를 다시 내보낸다. JSON Schema 스냅샷 8개를 `python -m pipeline.contracts.schema`로 대조한다. wheel, 데스크톱 `stage.cjs`, CI 커버리지에 `pipeline`을 넣었다. |
| 발신 바이트 바인딩 | 미리보기 때 본문을 한 번 직렬화하고 `sha256(목적지 + "\0" + 본문)`과 필드 digest에 동의를 묶는다. 전송 시 그 시점의 목적지로 다시 확인한 뒤 같은 바이트를 보낸다. 미리보기 응답과 화면은 그 본문 원문, 바이트 수, 해시, 목적지를 보여준다. |
| 가명 토큰 | `[P1#a7]` 형식. 유형 코드 21개는 한 글자, 그 밖의 NER 라벨은 `X`+라벨. salt는 원문 길이에 맞춰 2~12자. 다른 실행 토큰은 금고에 없으므로 거절한다. |
| 규칙 전용 외부 발신 | 검증된 NER 프로필이 없으면 토큰을 뺀 지시·대상·근거에 문자가 남은 외부 문서 요청을 미리보기부터 막는다. 앱 고정 문구와 정확히 같은 필드는 검사에서 뺀다. 웹 변경 요약도 같은 규칙을 따른다. |
| 문서 근거와 연결 | 승인된 식별 열의 `row_key`로 근거와 대상 행을 비교한다. `/resolve`는 검증된 식별자 일치만 자동 연결한다. 문서 실행 신호 10개(`workflow.advance`)를 정의하고 v1 신호 이름은 실행기 별칭표로 매핑한다. [016 행·열 대응](../progress/261125_016_document-contracts.md#행열-대응) |
| 웹 | 계정 라벨을 감시 규칙과 기준 범위에 저장한다(마이그레이션 `0038`). 범위가 다르면 비교·요약·기준 갱신 0건이다. OCR 실행기는 사례의 OCR 행과 Pillow만 쓴다. 브라우저 사례는 Playwright Chromium 대체 실행기로 제품 `read-page.mjs`를 그대로 실행하며 "제거 가능 테스트 — 필요 시 분리"로 표시했다. |
| 사례 | v1에 17건을 추가했다(`/consent` 3, `/cli/prepare` 4, `/web/prepare`·`/web/validate`와 계정 차단 6, 웹 규칙 전용 차단 1, 빈 식별 값 2, 오래된 바인딩 1). 106건 중 실행기 60건, pytest 46건이다. |
| 제품 HTTP 재생 | `doc.foreign_evidence`, `doc.numeric_text`, `doc.outdated_approval`을 [문서 런타임 테스트](../../../backend/tests/test_corpus_document_runtime.py)에서 재생한다. `run_protected_document`의 응답 파싱·토큰 복원은 `restore_proposal()`로 분리했고 동작은 같다. |

## 예외 케이스

- 422 본문에는 오류 위치(`body`)와 종류만 담고 제출한 키나 값은 넣지 않는다. 응답 `result`에는 부작용 수와 출력 필드 이름만 담는다.
- HWP 구조 추출 사례는 kordoc이 없으면 `KORDOC_UNAVAILABLE`로 건너뛴다.
- 2자 salt 토큰이 다른 실행에서 우연히 일치할 확률은 약 1/256이며 사양에 기록했다.
- 앱이 식별 열 바인딩을 아직 보내지 않아 문서 실행마다 "바인딩 없음" 알림이 한 번 표시된다.
- 남은 확인 사항은 [025](../progress/261125_025_agent-stage-apis.md#남은-확인-사항)에 있다.

## 결정

야간 결정 필요 8건에 대한 2026-11-26 사용자 결정이다. 이 결정 범위에서 v1 정답과 매니페스트 해시를 바꾸는 것을 허용했다.

| 번호 | 결정 | 사용자 원문 |
| --- | --- | --- |
| 1 계약 타입 위치 | `backend/pipeline/contracts/`에 단계 요청·결과 모델을 두고 실행기를 그 타입으로 옮긴다. 제품이 가져다 쓰므로 wheel 패키지 목록, 데스크톱 `stage.cjs` 복사 목록, CI 커버리지 대상에 `pipeline`을 함께 추가한다. | 권장대로 진행 |
| 2 발신 동의 바인딩 | 미리보기 때 요청 본문을 한 번 직렬화해 그 바이트와 목적지의 SHA-256에 동의를 묶고, 같은 바이트를 그대로 보낸다. 미리보기 화면은 그 본문을 다시 직렬화하지 않고 그대로 보여준다. | 권장대로 진행, 심지어 길이도 비슷하면 좋겠어 |
| 2 가명 토큰 길이 | 가명 토큰의 길이를 원문과 비슷하게 한다. 형식은 `[종류코드번호#salt]`이고, salt는 실행 범위의 무작위 값 앞부분이다. 길이는 원문 길이에 맞춰 2~12자로 정한다. 예: `김가람` → `[P1#a7]`, `010-0000-0001` → `[T1#a7f3c2e1]`. 다른 실행의 토큰은 계속 거절한다. | (2와 같음) |
| 3 엔티티 연결 | 검증된 식별자가 일치할 때만 자동 연결한다. 라벨만 일치하면 후보 집합(식별자 오름차순)과 함께 `REVIEW_REQUIRED`로 둔다. | (원문 답변 없음) |
| 4 워크플로 신호 | 제품의 문서 실행 신호 이름으로 통일한다. v1 사례의 신호 이름은 그대로 두고, 실행기의 별칭표로 바로 진행한다. 022는 CLI 스트림 이벤트만 정의하므로 뜻이 같은 이름만 맞춘다. | 같은 어휘 사용, 단 바로 진행 |
| 5 포털 계정 범위 | 포털별 계정 판별은 만들지 않는다. 에이전트나 사용자가 불투명한 계정 라벨과 전환 확인 이벤트를 넘기고, 제품은 (방, 계정, URL, 선택자)로 결정적으로 비교한다. 라벨이 없거나 기준과 다르면 비교·외부 요약·기준 갱신 0건으로 차단하고, 확인된 전환에서만 새 기준을 저장한다(v1 `WEB-10` 정답). | 이걸 하나씩 만드려면 힘듬, 에이전트 의존방식 |
| 6 브라우저·OCR 실행기 | 지금 추가한다. 브라우저 테스트는 "제거 가능 테스트 — 필요 시 분리"로 표시해 나중에 분리할 수 있게 한다. OCR 모델은 의존성에서 분리한다. v1 OCR 사례는 OCR 행을 입력으로 주므로 Pillow만 개발 의존성에 둔다. | 우선 추가 다만 주석으로 제거 가능 테스트 필요 로 적어놔 필요시 분리할거야, OCR 모델들은 꼭 분리(의존성 없게) |
| 7 사례 없는 경로 4개 | `/consent`, `/cli/prepare`, `/web/prepare`, `/web/validate`의 사례를 지금 v1에 추가한다. | 지금 우선추가 추가 |
| 8 평가 응답의 값 | 출력 필드 이름만 반환하는 현재 방식을 유지한다. | 유지 |

- 결정 1 전의 1차 구현은 실행기를 `backend/evals/`에 두고 제품 서비스를 직접 호출했다. 결정 1 이후 단계 타입을 `backend/pipeline/contracts/`로 옮겼다.
- 동의를 바이트와 목적지에 묶는 부분은 1차 구현에서 실행기 안의 참조 게이트(`REFERENCE_GATES`)였다. 결정 2로 제품에 옮겼다. [ADR 0004](../../../docs/adr/0004-outbound-privacy-boundary.md)
- 웹 변경 요약에도 규칙 전용 차단을 적용했다(사용자 결정). [261126_001 결정](261126_001_agent-corpus-green.md#결정)

## 검증

- **1차 구현(2026-11-26 야간).** 실행기 27건이 정답과 일치했다. 독립 리뷰가 쓴 변이 시나리오 4종(미리보기 수명 무한대, 동의 무시, 미등록 토큰 통과, 바인딩 무시)이 모두 불일치로 검출됐다. `tests/test_eval_stage_app.py`와 `tests/test_corpus_document_runtime.py` 56건 통과. 당시 전체 백엔드 632건 통과·13건 건너뜀·5건 예상 실패(261126_001 묶음 6·7), 커버리지 76%, `evals.report` 89건 실패 0.
- **1차 독립 리뷰.** HIGH 4건과 MEDIUM·LOW 7건을 모두 반영했다.

| 지적 | 반영 |
| --- | --- |
| 쿼리 `?_route=`로 `STAGE_MISMATCH` 우회 | 엔드포인트 팩토리로 바꿨다. 회귀 테스트 추가. |
| 발신 실행기가 동의·만료·스키마를 자체 구현 | 제품 `RunExecute`·`connection`·미리보기 시계를 쓰게 했다. 바이트 바인딩만 참조 게이트로 표시했다. |
| 응답 실행기가 `propose` 검증을 복제 | 복제를 제거하고 복원·스키마 단계만 남겼다. 미등록 토큰과 타입 실패를 제품 오류 메시지로 구분한다. |
| 부작용 카운터가 상수 | `EffectTrap` 실측으로 바꿨다. |
| API-08 검사가 코드 자신과 비교 | 경로 17개와 실행기 사례 27건을 테스트에 직접 고정했다. |
| 422가 제출 키를 그대로 노출 | 위치·종류만 반환한다. |
| 인증 전에 본문 파싱 | 미들웨어로 바꿨다. |
| YAML 거절 사유를 일괄 지정 | 제품 예외의 원인 유형으로 판정한다. |
| 문서 테스트의 무의미한 전송 트랩 | `engines.completion` 호출 수 실측으로 바꾸고, 사용자 경로라는 한계를 docstring에 적었다. |
| 응답이 복원 값·원문을 반환 | 출력 필드 이름만 반환한다. |

- **결정 반영 후.** `make lint` 통과(`evals/`를 ruff 대상에 추가), 백엔드 985건 통과·9건 건너뜀·예상 실패 0건, 커버리지 80%, `evals.report` 106건 실패 0건, `evals.corpus_io` 106건 해시 일치, 계약 스냅샷 일치, 마이그레이션 head 1개, 프런트엔드 type-check·단위 테스트 109건 통과.
- **결정 반영분 독립 리뷰.** 3건(보호 전송·문서·웹)에서 심각도 높음 0건, 중간 7건, 낮음 14건을 반영했다. 주요 수정: CLI 스트림 종료 시 전체 응답 재검증, NFKC 기준 글자 판정, 웹 요약 발신 직전 동의·실행 재확인, 규칙 수정과 실행의 경쟁 제거(실행에 선택자·응답 범위 기록), 실행권 225초와 잔여 시간 확인, 값 셀 기준 열 비교와 행 기준 셀 분리. 재리뷰 2회에서 나온 회귀(실행을 큐에 넣을 때 DB의 범위 사용, Claude 격리 실행의 차단 상태 보존, 괄호를 뺀 토큰 거절, 표 헤더 경로·모호성 검사)도 반영했다.
