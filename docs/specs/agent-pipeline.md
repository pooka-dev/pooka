# 로컬 에이전트 파이프라인

루프백 FastAPI가 출처 수집부터 변경안 검증·확정까지 조정한다. Next.js는 방·작업의 상태와 근거를 읽고 사용자의 전송 확인·승인·복원을 전달한다. 실행기의 완료 이벤트 이후에도 문서는 검토·승인 대기일 수 있다. [실행과 업무 상태의 분리](../adr/0003-agent-runtime-contract.md)

## 여섯 계층의 책임과 평가 목표

| 계층 | 입출력과 제품 경계 |
| --- | --- |
| L1 수집·추출 | HWP/HWPX, Excel, 웹의 허용 범위에서 읽은 원문과 위치를 `SourceIR` 또는 대상 셀 정보로 기록한다. 위치가 확인된 근거를 도메인 판정에 사용한다. |
| L2 정규화·연결 | 로컬 원문 구간, 기준표, 방의 승인 규칙으로 대상 후보와 연결 근거를 만든다. 식별 값이 모호하거나 기준이 바뀌면 사용자 확인을 요청한다. |
| L3 개인정보 검사 | 선택한 대상과 근거, 발신 목적지에 맞춰 문맥을 가명처리한다. 같은 실행의 금고에서만 복원하며, 검사와 동의 조건을 충족하지 않으면 발신을 차단한다. |
| L4 실행 | 일반 채팅은 지원하는 구독 CLI에서 처리한다. 보호 문서 실행은 직접 입력 또는 [보호 정책을 충족한 실행기](protected-runtime.md)를 사용한다. 실행 이벤트와 로컬 업무 상태를 각각 관리한다. |
| L5 제안 검증·사본 | 구조화된 `ModelProposal`에서 같은 실행의 참조를 확인하고 필요 값을 복원한다. 승인된 범위의 기존 XLSX 셀에만 `set_cell_value` 형식의 변경을 적용하고 수식·서식·병합을 검사한다. |
| L6 게시·확정 | 초안·확정 버전과 회차의 결과를 SQLite와 로컬 파일에 보관한다. 사용자의 승인이 확인돼야 현재 확정본 포인터를 바꾼다. |

공용 계약 타입·오류와 JSON Schema 스냅샷은 `backend/pipeline/contracts/`에 있다. 제품 `app/schemas/documents.py`는 같은 계약을 내보낸다. 단계 모듈은 공통 타입과 주입된 포트를 사용하고 FastAPI, DB 세션, 파일 저장과 설정은 앱에서 조립한다. [공용 계약과 스냅샷](../../backend/pipeline/contracts/) · [제품 문서 계약](../../backend/app/schemas/documents.py)

### 수집과 같은 대상의 판별

Excel 대상과 기준 파일은 방과 실행에 묶인다. 원문 위치, 후보와 사용자가 승인한 식별 열은 따로 기록한다. 자동 연결의 근거는 검증된 식별자다. 이름·공백·자모 유사도만으로 다른 행을 같은 대상으로 처리하지 않는다. 읽기가 불완전하거나 권한을 잃은 웹 회차는 마지막 성공 스냅샷을 교체하지 않는다. [문서 근거와 승인](document-review.md#근거와-승인) · [웹 읽기와 로그인](desktop-runtime.md#웹-읽기와-로그인)

## 제품 HTTP와 상태 경계

- 문서는 `/api/v1/conversations/{conversation_id}/documents` 아래의 `/runs`로 실행과 기준을 고정한다. `/runs/{run_id}/sources`는 권한을 확인한 근거를 반환한다. `/preview`는 외부 발신 전 확인을, `/execute`와 `/propose`는 제안 검증과 사본 생성을 맡는다. `/correct`는 정정 기록을 새 초안으로 남기고 `/approve`, `/reject`, `/restore`는 상태와 버전을 처리한다. [문서 API](../../backend/app/api/routes/v1/documents.py)
- 문서 실행의 상태는 `READY`, `EXECUTING`, `FAILED`, `REVIEW_REQUIRED`, `DRAFT_READY`, `APPROVED`, `REJECTED`다. 잘못된 실행 참조·토큰·값 타입을 거부하고 근거가 부족하면 사용자 검토로 넘긴다. 재연결은 저장된 작업·버전을 조회한다. [문서 검토 사양](document-review.md)
- 일반 CLI는 승인된 텍스트와 범위에 대한 시도 ID와 출력 이벤트를 관리한다. `GET …/cli-runs/{run_id}/events`는 읽기 전용이다. 웹 비교와 예약 등록·회차는 각각의 제품 API와 로컬 워커를 사용한다. 같은 회차의 중복 게시와 승인 전 외부 발신을 검증한다. [CLI 실행 사양](protected-runtime.md#실행-중-cli-세션-보기) · [예약 동작](desktop-runtime.md#방-작업)
- 보호 문서의 앱 관리 외부 발신은 목적지와 사용자가 본 실제 직렬화 바이트에 묶인 동의를 소비한다. 일반 채팅은 보내기 동작을 전송 확인으로 쓰고, 예약의 외부 요약에는 규칙 시간대의 당일 동의를 적용한다. 모델 출력은 파일 변경 권한을 얻을 수 없다. 기준 버전과 값, 허용 범위와 근거를 대조하고 실패·만료·늦은 완료에서 기존 확정본과 성공 기준을 보존한다. [보호 문서 발신](../adr/0004-outbound-privacy-boundary.md) · [일반 채팅 전송](../adr/0002-subscription-cli-chat.md) · [예약 요약 동의](../adr/0006-schedule-run-boundary.md)

## 단계별 HTTP 계약

별도 평가 앱은 임시 SQLite·파일과 고정 합성 자료를 사용한다. 평가 라우트는 제품 앱에 등록하지 않는다. `GET /api/v1/eval/cases`가 사례·단계·실행기를 반환하고 `POST /api/v1/eval/cases/{case_id}/runs`가 해당 사례에 묶인 `run_id`를 발급한다. 단계 경로는 `/api/v1/eval/runs/{run_id}` 뒤에 붙인다. `GET /api/v1/eval/report/latest`는 현재 코퍼스에 맞는 보고서를 읽는다. [평가 앱](../../backend/evals/eval_app.py) · [실행 방법](../../backend/evals/corpus/README.md)

| 단계 | 경로 |
| --- | --- |
| 문서 | `/extract`, `/resolve`, `/validate`, `/draft`, `/publication/transition` |
| 가명화·전송 | `/prepare`, `/consent`, `/replay`, `/score/privacy` |
| 조립·채팅 | `/workflow/replay`, `/cli/prepare`, `/cli/replay` |
| 웹·예약 | `/web/capture`, `/web/compare`, `/web/prepare`, `/web/validate`, `/schedule/plan`, `/schedule/finish` |

응답은 `schema_version`, `run_id`, `stage`, `outcome`, `reason_code`, `result`와 비교 관측값을 사용한다. 실행 환경에 필요한 자산이 없으면 `SKIPPED`와 이유를 기록한다. Bearer 인증 실패는 401, 없는 사례·실행은 404, 소비된 실행이나 다른 단계 호출은 409, 잘못된 요청 형태는 422다. 일부 실제 제품 경로는 별도 pytest가 담당하며 해당 평가 요청은 501로 그 경로를 알려 준다. `ROUTES`와 사례 분류가 단계별 평가 지원 범위의 기준이다. [평가 경로와 분류](../../backend/evals/stages.py) · [코퍼스 검증표](../testing.md#에이전트-파이프라인-검증)

## 병합과 교체 기준

1. 깨끗한 환경에서 교체 대상 단계와 선언한 의존성만 설치한다. 정상·거절·충돌 입력을 같은 버전의 계약과 합성 정답으로 확인한다.
2. 제품 조립에서 그 단계만 교체한다. 정답, 사유 코드, 타입·참조와 허용한 부작용을 비교한다. Excel 대상·셀 텍스트·헤더 읽기 교체 검증에서는 기본 읽기 호출도 확인한다.
3. 같은 제품 경로에서 허용한 발신 1회와 차단 경계의 발신 0회, 가명 원문 노출 0건, 중복 게시 0건을 비교한다. HWP/HWPX 근거 → XLSX 초안 → 명시적 승인·복원까지 검사하고, 실패·취소·경합에서는 이전 확정본·성공 기준을 재조회한다.
4. 실제 CLI 프로세스, ego-lite의 로그인 복귀, 서명한 설치본과 기기별 품질·자원은 환경과 범위를 기록해 따로 검증한다. [제품 검증 기준](../testing.md#제품-e2e와-설치본-검증) · [품질 기준](../testing.md#ci와-품질-평가)

## Windows 자원 예산

RAM 8 GB 실기기의 측정 목표는 유휴 300 MB 이하, 문서 처리와 PII 검사 피크 700 MB 이하다. 앱과 관리하는 자식 프로세스를 같은 시점에 관찰하고 브라우저·외부 CLI의 추가 사용량은 따로 기록한다. 경량 게이트웨이의 FastAPI와 NER 워커 동시 피크 350 MB 및 추가 설치 약 50 MB는 별도 목표다. 정답·지연·메모리는 콜드·웜, 작업 크기, 동시성 조건을 함께 남긴다. [데스크톱 사양](desktop-runtime.md) · [메모리 측정](../testing.md#desktop-process-tree-memory)
