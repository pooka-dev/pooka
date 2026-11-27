---
id: 261125_016_document-contracts
date: 2026-11-25
task: document-contracts
epic: 2611-desktop-first
status: progress
started-at: 2026-11-25
related-code:
  - backend/kordoc/extract.mjs
  - backend/app/services/kordoc.py
  - backend/app/services/office
  - backend/pipeline/contracts/
  - backend/app/schemas/documents.py
  - frontend/src/components/a2ui/office-catalog.tsx
  - frontend/src/components/prototype/prototype-thread.tsx
spec: [docs/specs/document-review.md]
adr: [docs/adr/0003-agent-runtime-contract.md, docs/adr/0004-outbound-privacy-boundary.md]
review: 2026-11-26 행 식별 계약은 261126_001의 독립 리뷰 3회에서 검토. 계약 전체의 독립 리뷰는 아직
acceptance:
  - 기기 내부의 문서·출처 표현과 실행기에 주고받는 문맥·제안 스키마를 정의한다
  - 파일 해시와 이전 셀 값에 묶인 Excel 값 전용 변경안 및 검증 이유를 정의한다
  - BE와 FE가 같은 합성 자료로 성공·보류·거절 결과와 근거를 확인한다
links: [261125_008_bundled-skills-and-office-workflow, 261125_011_agent-pipeline-eval, 261125_012_agent-pipeline-backend, 261125_013_agent-pipeline-frontend, 261125_015_local-only-runtime, 261125_025_agent-stage-apis, 261126_001_agent-corpus-green]
---

# 공통 문서 표현과 타입이 지정된 JSON 변경안

## 목표

HWP/HWPX·Excel·웹의 확인 가능한 원문 위치를 하나의 계약으로 표현한다. 에이전트가 출처를 붙여 제안한 셀 변경을 앱이 같은 기준 파일의 동일 셀과 대조하고, 사용자가 검토할 수 있는 초안으로 연결하는 계약을 먼저 확정한다. 파서 확장, 실브라우저 연결, 모델 호출, OfficeCLI 적용과 채팅 연결은 이 계약을 소비하는 계획 작업에서 수행한다. [공통 파이프라인](../agent-pipeline.md)

## 범위

### Unified IR과 출처

- 기기 내부 `SourceIR`은 `schema_version`, `source_id`, `source_version_id`, `source_kind`, `fingerprint`, `extraction_status`, 자료별 `units`와 추출 진단을 담는다. 로컬 파일의 버전 해시는 저장한 원본 바이트의 SHA-256을 사용한다. 웹은 저장 스냅샷 버전과 해당 스냅샷 바이트의 해시를 사용한다. 문서가 바뀌면 별도 버전을 만든다.
- 모든 근거는 해당 버전과 확인 가능한 위치에 연결한다. HWP/HWPX는 문단 ID와 구간 또는 표 ID·행·열로 표현한다. 중첩표는 부모 셀을, 병합 셀은 시작점·범위와 상속 여부를 보존한다. Excel은 시트 ID와 단일 A1 셀에 타입이 있는 원시 값, 표시 문자열과 수식 유무를 연결한다. 웹은 스냅샷 버전 안의 발췌 위치와 원문 링크를 연결한다. 위치를 확인할 수 없는 경우 그 상태를 붙여 정확한 인용의 근거에서 제외한다.
- `완료`·`부분 추출`·`실패`를 구분한다. HWP의 현재 Markdown 추출에서 알 수 없는 셀 또는 페이지 위치와 웹의 로그인 대기·불완전 본문은 해석과 적용 단계에 드러낸다. 비교용 정규화 표현은 원문 표기와 분리한다.

### 추론 방향과 로컬 변경안

| 경로 | 주요 필드와 검증 책임 |
| --- | --- |
| FastAPI → 실행기 | 작업 목적, 허용 범위의 발췌, 작업별 `target_ref`와 `evidence_ref`. 외부 실행의 경우 송신 검사를 통과한 가명 문맥을 조립한다. 파일 경로, 원본 해시와 원문 IR은 기기에 유지하고 토큰 대응표는 작업 RAM에 둔다. |
| 실행기 → FastAPI | 버전이 있는 제안의 `changes[]`에는 `op: set_cell_value`, `target_ref`, 타입이 지정된 `value`, 하나 이상인 `evidence_refs`를 담는다. 발췌에서 직접 읽은 값과 파생 값은 구분해 표시한다. 제안과 근거 ID는 앱이 검증하는 입력이다. |
| 사용자 → FastAPI | 실행 요청의 `entity_binding`에 사용자가 승인한 식별 열(`source_id_column`)과 대상 행의 식별자(`rows`)를 담는다. 없으면 행을 비교하지 않는다. |
| FastAPI → 로컬 적용 | 검증된 로컬 변경안에는 `base_version_id`, `base_sha256`, `run_id`, 각 변경의 시트 ID, 단일 A1 셀, `expected_value`, 새 값과 근거를 묶는다. 파일과 이전 값은 기준 버전을 고정한 앱이 채운다. 토큰이 포함된 제안은 같은 작업의 금고로 복원하고 타입을 다시 검사한다. |
| FastAPI → FE | 검증 상태와 사유, 기준 버전, 허용된 셀의 이전·이후 값, 근거 참조와 초안 ID, 변경별 `row_key`·`grounding`·`grounding_issues`를 내려준다. FE는 합성 또는 BE 검증 결과를 표시하고 인증된 루프백 조회로 원문을 연다. 원문과 복원 값은 외부로 재전달하는 이벤트에 포함하지 않는다. |

- 변경안은 Excel 업무용 타입 스키마다. 첫 적용 대상은 허용된 XLSX의 기존 셀 좌표와 값이다. 문자열·유한 숫자·불리언 및 빈 셀의 표현을 구분하고, 표시 형식은 비교의 대용으로 사용하지 않는다. 식별자 `"0012"`와 숫자 `12`, 빈 셀과 빈 문자열의 타입을 보존한다. 보호한 값을 통째로 바꿀 때 실행기는 타입이 표시된 토큰 참조를 반환할 수 있다. 앱은 원래 값을 복원하고 대상 셀이 허용하는 타입과 대조한다. 수식·이름 정의·매크로·서식·행과 열 구조의 편집, 범용 JSON Pointer 연산은 첫 범위 밖이다. [RFC 6902](https://www.rfc-editor.org/rfc/rfc6902)
- 적용 전 앱이 방·실행의 권한, 승인된 대상, 기준 버전과 실제 파일 SHA-256, 원시 이전 값과 타입을 대조한다. 모르는 참조와 토큰, 중복 셀, 대상 밖 주소, 수식 셀과 병합의 비기준 셀을 거절한다. 범위 밖 변경이나 전제조건 불일치가 있으면 해당 묶음을 적용하지 않는다.
- 근거 ID가 해당 실행과 승인된 자료 버전에 속하는지 검증한다. 직접 근거는 값, 열 머리글, 승인된 식별 열의 행 키가 모두 대상과 맞아야 검증됨이다(아래 행·열 대응). 직접 추출로 주장한 새 값은 해당 발췌에서 확인한다. 계산·판단 근거를 확인하지 못하면 사용자 검토 상태로 분리하고, 수동 정정은 인증된 사용자의 동작으로 기록한다.
- 적용기는 확인한 기준 파일의 사본에 허용된 값만 기록한 뒤 수식 표현식·서식·병합·대상 밖 셀을 비교한다. 수식처럼 보이는 문자열은 검증된 텍스트 타입으로만 반영한다. 파싱 실패, 저장 실패나 보존 위반 시 초안 게시를 중단하고 원본과 직전 확정본을 보존한다. 승인할 때 기준 버전과 초안 ID를 다시 확인한 후 SQLite의 확정본 참조를 갱신한다.

### 행·열 대응

동명 거래처처럼 값이 같아도 다른 행일 수 있으므로, 사용자가 승인한 식별 열(`거래처코드` 등)로 근거와 대상의 행을 비교한다. [261126_001 결정](../done/261126_001_agent-corpus-green.md#결정)

| 계약 | 필드 | 채우는 값 |
| --- | --- | --- |
| `Evidence` | `row_key`, `row_key_issue` | 같은 표 행의 승인 식별 열 값. 증명할 수 없으면 사유 코드 |
| `Evidence` | `column_header`, `header_path`, `header_ambiguous`, `record_ref`, `cell_role` | 열 머리글과 상위 머리글 경로, 같은 머리글 중복 여부, `section:table:row` 레코드, `header`·`data` 구분 |
| `Target` | `row_key`, `row_key_issue`, `column_header` | 라벨 셀이 승인 라벨과 같을 때의 식별자, 사유 코드, 기록된 열 머리글. `column_header`는 모델에 보내지 않는다 |
| `ReviewedChange` | `row_key`, `grounding`, `grounding_issues` | 앱이 채운다. 제안은 이 필드를 넣을 수 없다 |

| `grounding` | 조건 | 결과 |
| --- | --- | --- |
| `verified` | 값·열 머리글·행 키가 모두 일치 | 초안 |
| `unverified_row`, `unverified_column` | 어느 쪽 식별 값이나 머리글이 비어 있음(`ROW_KEY_EMPTY`, `ROW_KEY_NOT_APPROVED`, `ROW_KEY_NO_COLUMN`, `COLUMN_HEADER_MISSING` 등) | 셀 경고를 붙여 초안. 식별 값이 없으면 `row_key: null`. 확정은 사용자 승인 |
| `unbound` | 실행에 승인 식별 열이 없음 | 행을 비교하지 않고 초안. 실행 단위로 `ROW_KEY_UNBOUND`를 한 번 알림 |
| `unsupported` | 두 행 키가 다름(`ROW_KEY_MISMATCH`), 오래된 바인딩(`ROW_KEY_STALE_BINDING`), 식별 열·레코드 모호(`ROW_KEY_AMBIGUOUS_COLUMN`, `ROW_KEY_AMBIGUOUS_RECORD`) | `REVIEW_REQUIRED`, 초안 0건 |

null끼리는 일치로 보지 않는다. 대상 식별자는 실행마다 보내는 바인딩에서만 읽고 방 단위로 저장하지 않는다. 식별자 비교는 대소문자를 구분한다. [계약 코드](../../../backend/pipeline/contracts/documents.py) · [문서 검토 사양](../../../docs/specs/document-review.md)

### 첫 합성 사례

가상 거래처 현황표의 `B4` 견적액을 숫자 `12000`에서 `15000`으로 바꾸는 사례를 사용한다. 근거는 합성 HWP/HWPX의 표 안에 있는 숫자다. 인접한 `C4`에는 기존 수식이 있고, 제목 행은 병합돼 있다. BE와 FE용 자료에는 정상 변경과 함께 다음 검증 결과를 고정한다.

| 입력 조건 | 기대 결과 |
| --- | --- |
| 기준 해시와 이전 값, 근거가 일치 | 값 변경을 검증함. 초안 검토 상태를 표시하고 사용자가 승인할 때까지 확정본은 유지함. |
| 기준 파일이 바뀌었거나 이전 값 타입이 다름 | 기준 충돌로 거절함. 재검토할 기준을 표시하고 적용하지 않음. |
| 다른 작업의 근거나 허용 범위 밖·수식 셀을 사용 | 잘못된 근거 또는 대상으로 거절함. 묶음 전체를 적용하지 않음. |
| 승인된 발췌의 내용만으로 계산 결과를 검증할 수 없음 | 검토가 필요한 변경으로 표시함. 사용자 확인 또는 정정 전까지 해당 값을 적용하지 않음. |

## 완료 조건

- [ ] BE와 FE가 같은 버전의 스키마와 합성 JSON을 사용한다. 정상 HWP 문단·병합 또는 중첩 표, XLSX 셀·표시값, 웹 스냅샷의 근거를 열고 부분 추출과 로그인 대기를 구분한다. [011 평가 작업](261125_011_agent-pipeline-eval.md)은 이 최소 픽스처를 넓혀 평가한다.
- [x] 가상 HWP 견적과 XLSX 기준표에서 숫자 교체 제안을 만들고, 각 변경에 앱이 결합한 시트·셀·이전 값·기준 해시와 출처를 확인한다. 인접한 수식·서식·병합을 보존하는 기대 결과를 픽스처에 둔다.
- [ ] 기준 파일 해시의 변화, 이전 값 및 타입 불일치, 다른 실행의 근거, 불완전한 위치, 범위 밖·중복 셀, 수식 대상, 변경된 가명 토큰이 있는 입력을 거절하거나 검토 대기로 분류한다. 각 픽스처에 BE 결과와 FE 표시 상태를 함께 적는다.
- [x] 제안 스키마를 통과해도 승인 전 확정본 참조가 유지되는 경우와, 적용 중 실패하거나 기준 버전이 바뀌어 게시가 중단되는 경우의 기대 상태를 고정한다.

## 체크리스트

- [ ] 025(012 통합)와 013에서 타입 이름, 검증 결과·사유 코드, 근거 조회와 초안 승인 방향을 공통으로 사용하게 연결한다. BE는 [공용 계약 패키지](../../../backend/pipeline/contracts/)로 연결했다. FE 연결이 남았다.
- [x] 합성 데이터 문서와 기대 결과는 개인 정보·외부 호출 없이 검증할 수 있는 형태로 둔다.

## 구현 및 검증 기록

- 버전 1 `SourceIR`, 발신용 `ModelProposal`, 복원 후 `Proposal`, 검토 응답 `RunRead`를 고정했다. 모델 교환에는 작업별 참조와 선택한 근거만 넣는다. 검토 응답은 기기 내 원문 버전·근거 위치·시트·셀·이전 값과 실제 확정본 여부를 포함한다. 2026-11-26부터 `SourceIR`·`Evidence`·`Target`·`ModelProposal`·`Proposal`·`ReviewedChange`는 앱 없이 import하는 [공용 계약](../../../backend/pipeline/contracts/documents.py)에 있고, [제품 스키마](../../../backend/app/schemas/documents.py)는 같은 클래스를 다시 내보낸다. JSON Schema 스냅샷은 `python -m pipeline.contracts.schema`로 대조한다.
- 실수로 인접 셀의 수식을 바꾸는 경우 전체 시트 검증이 사본을 거절하는 회귀 시험을 추가했다. 직접 수치 근거는 전체 수치 필드·부호·소수·식별자 열을 확인한다. 값 타입, 수식, 병합, 사용자가 선택하지 않은 참조, 중복, 기준 버전 충돌 및 승인 전후 확정본 포인터도 검증했다. [합성 사례 시험](../../../backend/tests/test_document_workflow.py)
- A2UI `1.0` 검토 카드에는 검증된 셀 참조만 넣는다. 수정 시 새로운 셀·근거 참조를 발급하고, 확인되지 않은 값은 자료를 검토한 사용자의 명시적 승인을 받는다. 과거 승인 파일 복원은 그 파일의 바이트를 보존한 새 확정 버전을 만든다. [현재 사양](../../../docs/specs/document-review.md)
- 2026-11-26 행 식별 계약(위 행·열 대응)을 추가했다. v1 사례 `doc.wrong_vendor` 등 근거 대응 4건, 빈 식별 값 2건, 오래된 바인딩 1건이 제품 HTTP 경로에서 통과한다. [261126_001 검증](../done/261126_001_agent-corpus-green.md#검증)
- 평가 앱 `/extract` 실행기는 `SourceIR`의 위치 문자열을 구조화 좌표(섹션·표·행·열)로 바꿔 v1 정답과 비교한다. 제품 위치 형식이 바뀌면 불일치로 드러난다.
- 68의 거절·검토 분류에 다른 실행의 근거(`doc.foreign_evidence`), 다른 실행 토큰(`core.foreign_token`), 확정본이 바뀐 승인(`doc.outdated_approval`)의 백엔드 근거가 더해졌다. 기준 파일 SHA 변경 사례는 아직 없다.

## 미결 항목

- **BE·FE가 같은 JSON Schema를 쓰는 방식(완료 조건 66, 체크리스트 73).** BE 스냅샷은 `backend/pipeline/contracts/schema/`에 있다. FE가 이를 생성 타입으로 쓸지, 검증기로 읽을지, 수기 타입과 대조만 할지 정해야 한다.
- 계약 DTO는 기존 제품 검증의 관대함(`schema_version: true`, `exact: "true"` 등)을 유지해 생성된 JSON Schema보다 넓게 받는다. 좁힐지 정해야 한다. [025](261125_025_agent-stage-apis.md#남은-확인-사항)
- 66·68의 FE 표시 상태와 웹 스냅샷 근거 확인은 FE·브라우저 작업이다. 사유 코드와 화면 상태의 대응은 [013 미결 항목](261125_013_agent-pipeline-frontend.md#미결-항목)에서 정한다.
