# 한글 공지로 Excel 현황표 갱신

채팅방의 작업대에서 Excel 기준표와 근거 자료를 선택하면 앱이 검토할 셀을 기기에서 엽니다. **승인이 끝나야 방의 확정본이 바뀝니다.** 기준표 원본과 이전 확정본을 다시 내려받을 수 있습니다.

## 예제 실행

1. 저장소 루트에서 `make kordoc`, `make officecli`로 문서 런타임을 준비합니다. 개발용 백엔드와 프런트엔드를 실행한 뒤 로그인하고 채팅방을 엽니다. [로컬 실행](../deploy.md)
2. 채팅방 작업대에서 [합성 기준표](../../backend/tests/fixtures/documents/master.xlsx)와 [합성 HWP 공지](../../backend/tests/fixtures/documents/notice.hwp)를 선택합니다. 같은 내용의 [HWPX 공지](../../backend/tests/fixtures/documents/notice.hwpx)도 사용할 수 있습니다.
3. 시트 `Sheet1`과 셀 `B4`를 지정합니다. 공지의 두 번째 표 행과 두 번째 열에서 `15000`을 확인합니다. 수동으로 숫자 변경을 제안하거나, 연결한 보호 실행기로 선택한 근거를 보냅니다.
4. 카드에서 `12000 → 15000`과 출처를 확인하고 확정합니다. 확정 파일의 `C4` 수식은 `B4*1.1`이고 제목은 계속 `A1:C1`에 병합되어 있습니다. 다음 실행은 이 확정본을 기준으로 시작합니다.

## 근거와 승인

- SQLite에는 방·실행·자료 버전·변경안·현재 파일 참조가, 기기 파일 저장소에는 업로드와 버전별 사본이 남습니다. 인증된 방 소유자만 조회·변경할 수 있습니다. 방을 삭제하면 다른 방·메시지·모니터가 참조하는 파일을 보존하고 나머지 방 파일과 작업공간을 정리합니다.
- 입력 계약 `SourceIR`은 자료 버전과 SHA-256, HWP/HWPX 문단·표 위치, XLSX 대상의 시트·셀·원시 타입·확인한 표시값을 보존합니다. HWP 5는 kordoc의 오프라인 구조 보존 변환을 이용합니다. 원본 위치를 입증할 수 없는 Markdown 발췌나 미지원 표시 형식은 부분 추출로 표시합니다. 모니터에서 받은 텍스트 근거에는 해당 실행에 저장된 원문 URL이 붙습니다.
- 한 묶음에 최대 32개의 기존 셀을 선택할 수 있습니다. 실행기에는 선택한 발췌, 작업별 무작위 참조, 확인된 열 이름의 힌트만 전달합니다. XLSX 주소, 원본 파일명, 로컬 경로, 해시와 이전 값은 기기에 둡니다. 앱이 실제 대상과 근거를 검증한 뒤에만 로컬 카드가 표시됩니다.
- 외부 모델·사내 추론 서버에 보낼 때는 앱이 마스킹한 요청 본문 전체를 미리 보여줍니다. 사용자가 확인한 요청은 채팅방·실행에 묶여 최대 90초간 RAM에 보관되며 한 번만 사용할 수 있습니다. 근거·추가 가림 단어·모델 설정을 바꾸면 다시 미리봅니다. 미리보기만 열 때는 모델을 호출하지 않습니다.
- 문서의 외부 발신 동의 `allow_external`과 미검증 변경 승인 `confirm_unverified`는 JSON 불리언으로 받습니다. 생략하면 `false`이며 문자열, 숫자, `null`은 HTTP 422로 거절합니다.
- 실행을 만들 때 사용자가 승인한 식별 열과 대상 행 연결을 `entity_binding`으로 함께 보낼 수 있습니다. 예를 들어 `{"source_id_column": "거래처코드", "rows": [{"sheet": "Sheet1", "cell": "A4", "label": "가상거래처", "entity_id": "V-001"}]}`입니다. 지금 앱 화면은 이 값을 보내지 않습니다. 한 행에 식별 값을 두 개 승인하면 HTTP 422입니다.
  - HWP/HWPX 근거의 `row_key`는 같은 표 행에서 앞 1~3행의 머리글이 승인한 이름과 같은 열의 값입니다. 값이 없으면 `row_key_issue`에 이유를 남깁니다. 셀이 비면 `ROW_KEY_EMPTY`, 표에 그런 열이 없거나 표 밖의 글이면 `ROW_KEY_NO_COLUMN`, 같은 이름의 열이 둘 이상이면 `ROW_KEY_AMBIGUOUS_COLUMN`입니다.
  - 대상 셀의 `row_key`는 같은 행의 라벨 셀이 승인할 때의 라벨과 아직 같을 때만 승인한 식별 값이 됩니다. 라벨이 달라졌거나 오류·날짜 셀이면 `ROW_KEY_STALE_BINDING`, 그 행을 승인하지 않았으면 `ROW_KEY_NOT_APPROVED`입니다.
  - 근거 열 머리글은 알려진 머리글 목록에 없어도 표의 머리글 행에 있는 글을 씁니다. 머리글 행은 앞 1~3행 중 알려진 머리글이나 승인한 식별 열이 처음 나오는 행입니다. 대상의 항목은 모델에도 보내는 알려진 머리글(`field_hint`)만 씁니다.
- 직접 근거는 값, 열, 행이 모두 대상과 맞아야 합니다. 인용한 단위 중 제안 값이 있는 단위만 대상 항목과 비교하고, 같은 행의 거래처명·식별 셀 같은 나머지 단위는 행 확인에만 씁니다. 변경에는 `grounding`과 원인 목록 `grounding_issues`를 저장하고, 실행 진단에는 원인 코드를 한 번씩 붙입니다. 카드는 원인마다 한국어 문구를 보여줍니다. 확정에는 언제나 사용자 승인이 필요합니다. 정정한 실행도 원래 실행의 식별 값을 그대로 씁니다.

  | 상황 | `grounding` | 결과 |
  | --- | --- | --- |
  | 값·열·행 식별 값 일치 | `verified` | 초안, 일치한 `row_key` 기록 |
  | 열 머리글이나 행 식별 값이 다름(`COLUMN_HEADER_MISMATCH`, `ROW_KEY_MISMATCH`), 승인 라벨이 바뀜(`ROW_KEY_STALE_BINDING`), 식별 열이 둘 이상(`ROW_KEY_AMBIGUOUS_COLUMN`), 값·근거 부족 | `unsupported` | `REVIEW_REQUIRED`, 초안 0건 |
  | 식별 값이 빔(`ROW_KEY_EMPTY`, `ROW_KEY_NOT_APPROVED`, `ROW_KEY_NO_COLUMN`) | `unverified_row` | 초안, `row_key: null`, 카드 경고 |
  | 근거나 대상에 열 머리글이 없음(`COLUMN_HEADER_MISSING`) | `unverified_column` | 초안, 카드 경고 |
  | `entity_binding` 없이 값·열 일치 | `unbound` | 초안, 카드 경고 없이 실행 진단 `ROW_KEY_UNBOUND`와 검토 화면 안내 한 번 |

  빈 값끼리는 일치로 보지 않습니다.
- 거래처 이름 해석(`entities.resolve_entity`)은 기기 안에서만 계산합니다. 검증된 식별자가 같은 방의 기준 행 하나와 일치하면 자동으로 연결합니다. 라벨만 같으면 후보를 식별자 오름차순으로 돌려주고 `REVIEW_REQUIRED`로 둡니다. 라벨 비교는 폭·대소문자·공백을 무시하고, 식별자는 대소문자와 선행 0을 그대로 둡니다. 후보도 없으면 별개 엔티티(`DISTINCT`)입니다. 승인 별칭은 자동 연결에 쓰지 않습니다.
- 숫자 `12`, 문자열 `"0012"`, 빈 셀, 빈 문자열은 서로 다른 값으로 처리합니다. 직접 가져온 숫자는 근거의 전체 수치 필드와 일치해야 합니다. 값이 계산·판단을 포함하거나 추출 위치를 입증하지 못하면 사용자의 추가 확인을 받습니다. 중복·미등록 참조, 타입 충돌, 수식 셀, 병합의 비기준 셀, 기준 버전 충돌은 묶음 전체를 차단합니다.
- 변경은 XLSX 사본의 지정한 값에 적용합니다. 초안 게시 전에 수정한 시트의 전체 XML에서 허용한 셀 값과 타입을 제외한 구조가 같은지, 다른 패키지 항목의 바이트가 같은지 대조합니다. 셀 내부에 개별 글꼴 서식이 있는 값과 Excel의 유효숫자 15자리를 넘기는 새 숫자는 차단합니다. 수식처럼 보이는 문자열도 명시적인 텍스트로 저장합니다. 승인 시 기준 및 초안 해시를 다시 확인하고 SQLite에서 현재 파일 포인터를 조건부 갱신합니다. 복원하면 선택한 과거 파일과 내용이 같은 새 버전이 생깁니다.
- 사용자가 검토 중인 제안의 값이나 근거를 정정하면 새로운 초안이 생깁니다. 변경한 셀은 사용자 정정으로 표시하고 이전 초안과 변경하지 않은 셀의 작성 주체를 보존합니다. 이번 실행에서만 쓸 별칭과 가림 단어는 방 사전에 기록하지 않습니다.
- 작업대에서 선택한 셀의 열 보호 규칙을 기억할 수 있습니다. 헤더는 해당 셀보다 앞선 1~3행에서 고릅니다. 방과 기준 통합문서가 같으면 다음 작업에도 규칙을 적용하며, 선택한 셀의 원시 값과 표시 문자열이 근거 본문에 등장할 때 함께 가립니다. 설정에는 시트·열·헤더 행·헤더 배열의 지문·보호 유형·규칙 버전을 기록합니다. 헤더 문구나 배치가 바뀌면 미리보기와 모델 실행을 중단하고, 새 헤더를 확인하거나 규칙을 해제할 수 있습니다. 규칙을 변경하면 해당 방과 통합문서의 이전 미리보기도 만료됩니다.
- 모델 호출 직전에 실행권을 SQLite에 기록합니다. 같은 실행의 중복 요청은 거절합니다. 앱이 실행 도중 중단돼 `EXECUTING`이 남으면 사용자가 해당 작업을 반려하고 새 작업을 만들 수 있습니다. 외부 송신을 자동으로 반복하지 않습니다.
- 실행 상태는 이름 붙은 신호로만 바뀝니다. 현재 상태가 받을 수 없는 신호는 HTTP 409이며 상태·초안·확정본을 바꾸지 않습니다. 사용자가 반려한 뒤 도착한 모델 결과도 이렇게 버립니다. `start`, `done`, `error`는 [022 CLI 이벤트](../../agent-work/2611-desktop-first/pending/261125_022_agent-runtime-contract.md)와 뜻이 같습니다. [전이표](../../backend/app/services/documents/workflow.py)

  | 신호 | 전이 | 뜻 |
  | --- | --- | --- |
  | `claim` | `READY → EXECUTING` | 발신 전 실행권 기록 |
  | `start` | `EXECUTING` 유지 | 실행기 요청 시작 |
  | `result` | `EXECUTING` 유지 | 실행기 답변 수신 |
  | `verified` | 유지 | 참조·타입·직접 근거 검증 통과 |
  | `review` | `→ REVIEW_REQUIRED` | 직접 근거 부족 |
  | `done` | `→ DRAFT_READY` | 검증한 사본 저장 |
  | `error` / `expired` | `EXECUTING → FAILED` / `READY` | 실행 실패 / 미리보기 만료 |
  | `rejected` | 확정 전 상태 `→ REJECTED` | 사용자 반려 |
  | `approved` | `DRAFT_READY`·`REVIEW_REQUIRED → APPROVED` | 사용자 확정 |

## 이미지 공지

데스크톱 기본 빌드는 RapidOCR와 CPU 모델을 포함하며, 이미지 읽기를 요청할 때 OCR 작업자를 시작합니다. 경량 배포본을 만들 때는 패키징 환경 변수 `POOKA_DESKTOP_EXTRAS`에서 `image-ocr`를 제외할 수 있습니다. 백엔드 소스 환경에서는 `uv sync --extra image-ocr`로 설치하고, 함께 쓸 선택 기능에는 해당 `--extra`를 추가합니다. [합성 이미지](../../backend/tests/fixtures/documents/notice-image.png)를 작업대의 이미지 입력에서 선택해 기기에서 글을 읽습니다.

PNG·JPEG·WebP 단일 이미지(최대 400만 픽셀)를 로컬 CPU에서 읽습니다. 인식한 영역만 새 PNG로 복사하고 개인정보를 탐지한 줄은 전체를 검정으로 덮습니다. 원본의 메타데이터는 제거합니다. 흐릿한 줄, 잘못된 좌표, 줄 사이에서 위치를 확인하기 어려운 민감정보, 45초의 OCR 작업 제한을 넘기면 결과 게시를 중단합니다. 사용자가 가림본을 열어 확인하고 마스킹된 텍스트를 근거로 선택합니다. 페이지 모니터에서 사용자가 `canvas#notice`처럼 캔버스 하나를 선택하면 해당 영역에도 같은 로컬 OCR 검사가 적용됩니다. 모니터는 가림 처리된 텍스트를 스냅샷으로 사용하며 캔버스 원본을 저장하지 않습니다. 가림 상태는 OCR 및 탐지 품질에 따라 달라집니다. 이 경로에서 외부 실행기로 이미지 픽셀을 전송하지 않습니다. 모델 파일은 고정된 RapidOCR 패키지에 포함된 모델을 사용합니다. [RapidOCR 모델 안내](https://rapidai.github.io/RapidOCRDocs/main/en/model_list/)

## 적용 범위

기존의 값 셀을 선택해 업데이트합니다. 새 행·열, 수식 편집, 매크로·서명된 문서, 보호 시트, 병합 해제, 일부 날짜·로캘별 표시 형식은 별도 지원이 필요합니다. 유지한 수식의 재계산은 통합문서를 여는 Excel의 계산 설정을 따릅니다. 검사 수치와 픽셀 검증은 저장소의 합성 자료 범위입니다.

검증은 `backend/`에서 `uv run pytest tests/test_document_workflow.py`로 실행합니다. 실제 HWP를 여는 검증에는 설치된 kordoc, 실제 이미지 검증에는 `image-ocr` 선택 의존성을 사용합니다. 지원되는 네이티브 Claude Code·프로세스 격리·루프백 소켓을 갖춘 호스트에서 `POOKA_NATIVE_PRIVACY_TEST=1 uv run pytest tests/test_document_workflow.py -k native_hwp_to_approved_excel`을 실행하면 실제 CLI와 합성 응답 서버를 거쳐 승인된 XLSX의 값을 검증합니다.

근거 행 대응, 빈 식별 값, 바뀐 승인 라벨, 검토 대기 제안의 정정은 `uv run pytest tests/test_corpus_document_runtime.py`가 제품 HTTP 경로로 재생합니다. 평가 앱의 `/resolve`는 거래처 해석 2건을, `/workflow/replay`는 v1 신호 이름을 위 제품 신호로 바꿔 임시 SQLite에서 정상 초안·근거 부족·반려 뒤 늦은 결과 3건을 재생합니다. 이때 발신·초안·확정본 변경 횟수를 측정합니다. `python -m evals.report`로 실행합니다.

문서 DTO `SourceIR`, `Evidence`, `Target`, `ModelProposal`, `Proposal`, `ReviewedChange`는 앱 없이 가져다 쓰는 공용 계약 [`pipeline/contracts/documents.py`](../../backend/pipeline/contracts/documents.py)에 있습니다. 제품은 같은 클래스를 `app.schemas.documents`에서 다시 내보내므로 API 요청·응답 형식과 검증은 바뀌지 않습니다. 실행 생성·조회 같은 제품 요청·응답 모델은 `app.schemas.documents`에 남습니다. 평가 앱의 단계 응답 봉투와 오류 코드는 [`pipeline/contracts/stages.py`](../../backend/pipeline/contracts/stages.py)에 있습니다. 모델별 JSON Schema는 `backend/pipeline/contracts/schema/`에 커밋합니다. 계약을 바꾸면 `backend/`에서 `python -m pipeline.contracts.schema --write`로 다시 만들고, `uv run pytest tests/test_pipeline_contracts.py`로 스냅샷·JSON 왕복 타입·앱 없는 import를 확인합니다.

문서 회귀 행렬은 `backend/`에서 `python -m evals.document_matrix`로 실행합니다. 합성 HWP/HWPX 10건의 근거 위치와 보호 헤더를 검사합니다. Excel 5건의 변경 값과 타입을 읽고 허용한 셀의 값 표현을 제외한 시트 XML과 나머지 ZIP 항목의 바이트를 각각 비교합니다.
