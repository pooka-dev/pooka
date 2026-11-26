# 261125_025_agent-stage-apis 야간 진행 결과

2026-11-26 · 에이전트 라이브러리 병렬 개발·단계 API·교체 검증 · [작업 문서](../../progress/261125_025_agent-stage-apis.md)

## 결과

작업 파일을 `pending/`에서 `progress/`로 옮기고(`status: progress`, `started-at: 2026-11-26`) 관련 링크 8곳을 고쳤다.

### 변경 파일

| 파일 | 내용 |
| --- | --- |
| `backend/evals/eval_app.py` (신규) | 제품 앱과 분리된 평가 FastAPI 앱. `/api/v1/eval`의 케이스 목록, 실행 발급, 단계 경로 18개(API-08의 17개 + `/score/privacy`). |
| `backend/evals/stages.py` (신규) | 단계 실행기 6종, 부작용 트랩, 경로·처리 방식 표. |
| `backend/evals/report.py` (신규) | `python -m evals.report [--out] [--case]`. 종료 코드: 일치 0, 불일치 1, 하네스 오류 2. |
| `backend/app/services/protected_runtime/engines.py` | `run_protected_document`의 응답 파싱·토큰 복원을 `restore_proposal()`로 분리했다. 예외 경로와 동작은 같다. |
| `backend/tests/test_eval_stage_app.py` (신규) | 실행기 27건과 API-01·02·04·05·06·07·08 계약 테스트. |
| `backend/tests/test_corpus_document_runtime.py` | `doc.foreign_evidence`, `doc.numeric_text`, `doc.outdated_approval`의 제품 HTTP 재생을 추가했다. |
| `backend/evals/corpus/README.md`, TDD 추적표 API-01·02 행, 025 작업 문서 | 사용법과 구현 기록. |

### 구현 동작

- **단계 실행기 6종.** 제품 서비스에 사례 입력을 넣고, 결과를 정답의 필드 구성으로 바꿔 비교한다.
  - `/extract`: `source_ir`. HWP는 kordoc 구조 변환을 쓰고, 설치돼 있지 않으면 `KORDOC_UNAVAILABLE`로 건너뛴다.
  - `/replay`(전송 모드): `RunExecute`의 엄격한 불리언, `engines.connection`의 외부 전송 허용 판정, 미리보기 저장소의 1회 소비·범위·만료를 쓴다. 만료는 주입한 시계로 판정한다.
  - `/validate`(기록 응답): `restore_proposal`과 `Proposal` 스키마로 검증한다.
  - `/draft`: 제품 `_verify_copy`로 판정하고, 위반 내역은 평가기가 셀 단위로 설명한다.
  - `/schedule/plan`: `next_due`와 YAML `preview`를 쓴다.
- **부작용 실측.** `EffectTrap`이 HTTP 발신, 초안 생성, 확정본 이동, 모니터 게시, 규칙 생성, 브라우저 실행 호출 수를 센다. 상수로 적지 않는다.
- **참조 게이트.** 동의를 직렬화된 바이트와 목적지에 묶는 부분은 제품에 아직 없다(아래 결정 2). 실행기 안의 참조 구현으로 두고 `REFERENCE_GATES`에 표시했다.
- **HTTP 계약.**
  - 인증은 미들웨어가 본문 파싱 전에 Bearer 토큰을 확인한다(401).
  - 미등록 케이스·실행 404, 다른 단계 경로·재호출 409, 형태 오류 422, pytest로 비교하는 사례·보류 사례 501.
  - 422 본문에는 오류 위치(`body`)와 종류만 담고, 제출한 키나 값은 넣지 않는다.
  - 응답 `result`에는 부작용 수와 출력 필드 이름만 담는다. 값은 넣지 않는다(025의 복원 값·원문 비보고 규칙).
- **처리 방식(89건).** 실행기 27건(모두 통과. HWP 구조 추출 1건은 kordoc이 없으면 건너뜀), pytest 비교 42건, 보류 20건. 보류 사유는 아래 결정 필요 절에 있다.

### 검증

- 실행기 27건이 모두 정답과 일치했다.
- 독립 리뷰가 쓴 변이 시나리오 4종으로 실행기가 제품 결함을 잡는지 확인했다. 미리보기 수명 무한대, 동의 무시, 미등록 토큰 통과, 바인딩 무시 모두 불일치로 검출됐다.
- `tests/test_eval_stage_app.py`와 `tests/test_corpus_document_runtime.py`: 56건 통과, 4건 예상 실패(묶음 6).
- 전체 수치는 [요약](README.md)에 있다.

### 독립 리뷰 (2026-11-26, 서브에이전트)

HIGH 4건과 MEDIUM·LOW 7건이 나왔고 모두 반영했다.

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

## 결정 필요

1. **공통 계약 타입의 위치와 버전(CTR-01, CTR-07).** 025는 `backend/pipeline/contracts/`와 단계별 패키지를 제안했지만 확정하지 않았다. 이번 구현은 `backend/evals/`에서 제품 서비스를 직접 호출한다.
   - 권장: 먼저 `backend/pipeline/contracts/`에 단계 요청·결과 Pydantic 모델과 JSON Schema 생성 검사를 두고, 실행기를 그 타입으로 옮긴다.
   <!-- 권장대로 진행 -->
2. **발신 동의의 바인딩 단위(OUT-02, OUT-05).** 제품 미리보기는 요청 필드의 정규화 digest에 묶인다. v1 정답(`core.dispatch_body_reencoded`)과 025는 실제 직렬화 바이트에 묶을 것을 요구한다. 같은 JSON을 다른 바이트로 보내면 제품은 막지 못한다.
   - 선택지: (a) 제품도 직렬화 바이트를 한 번 만들어 해시하고 그 바이트를 그대로 전송한다 (b) JSON 동등성으로 충분하다고 보고 정답을 고친다.
   - 권장: (a). 미리보기와 실제 발신의 바이트 일치를 증명할 수 있다.
   <!-- 권장대로 진행, 심지어 길이도 비슷하면 좋겠어 -->
3. **엔티티 연결 계약(`/resolve`, `doc.verified_entity`·`doc.homonymous_entity`).** 제품에 대응 구현이 없다. 정규화 규칙, 자동 연결 조건, 후보 정렬을 정해야 한다. [261126_001 묶음 6](261126_001_agent-corpus-green.md)의 행 식별 기준과 함께 정하길 권한다.
4. **워크플로 신호 어휘(`/workflow/replay`, `core.model_done` 등 3건).** 사례의 `sent`, `model_completed`, `copy_verified` 같은 이름은 코드에 없다. 022 실행 이벤트와 같은 어휘를 쓸지 정해야 한다. 권장: 022 이벤트 이름으로 통일하고 사례를 v2에서 갱신한다.
<!-- 같은 어휘 사용, 단 바로 진행  -->
5. **포털 계정 범위(`/web/compare` 6건).** 제품 모니터는 URL·선택자·응답 범위만 비교하고 계정 개념이 없다. 계정 식별자를 규칙·스냅샷에 저장할지 정해야 한다.
<!-- 이걸 하나씩 만드려면 힘듬, 에이전트 의존방식  -->
6. **브라우저·OCR 실행기(`/web/capture` 6건, `web.ocr_*` 2건).** `read-page.mjs`를 CI에서 돌릴 헤드리스 브라우저와 RapidOCR을 CI 의존성으로 둘지 정해야 한다.
<!-- 우선 추가 다만 주석으로 제거 가능 테스트 필요 로 적어놔 필요시 분리할거야, OCR 모델들은 꼭 분리(의존성 없게)  -->
7. **사례가 없는 계획 경로 4개(`/consent`, `/cli/prepare`, `/web/prepare`, `/web/validate`).** v1 정답 수정 규칙상 사례 추가는 검토가 필요하다. 권장: v2에서 추가한다.
<!-- 지금 우선추가 추가 -->
8. **평가 API 응답에 합성 출력 값을 넣을지.** 지금은 필드 이름만 반환한다. 디버깅을 위해 합성 값 반환을 허용할지는 025 비보고 규칙의 해석 문제다. 권장: 유지.
<!-- 유지 -->

사용자 답변(2026-11-26)은 [작업 문서](../../progress/261125_025_agent-stage-apis.md)의 "2026-11-26 사용자 결정"에 정리했다.

## 건너뜀

- `backend/pipeline/` 패키지 분리, 단독 설치 검증(CTR-07), 한 단계 교체 조립(CTR-06): 결정 1이 먼저다.
- `doc.correct_wrong_vendor`: 시작 상태가 묶음 6 버그에 의존해 보류(`GROUNDING_CONTRACT`)했다.
