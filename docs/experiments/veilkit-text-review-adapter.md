# VeilKit 011 보호 문서 발신 어댑터 실험

로컬 개발판 `0.1.1rc3.dev1`의 공개 `project_text_review`로 POOKA의 필수 가림 뒤 사용자 선택을 적용한다. 007-C가 최종 본문을 검사한 뒤 기존 단회 발신으로 연결한다. 한·영·혼용 합성 입력 3건에서 010을 끄고 검토 변경을 비우면 기존 경로와 발신 바이트 및 SHA-256이 일치했다. 설치본·실제 모델·새 블라인드 자료를 사용한 인수와 사용자 결정이 남아 있다.

문서 검토 실험의 기본값은 `off`다. 출시용 스테이징은 VeilKit `0.1.0`을 사용한다. 아래의 키 없는 텍스트 검토에는 별도 개발판이 필요하다.

## 보호 경로와 011의 대응

| POOKA 단계 | 011 계약 | 실험 연결 |
| --- | --- | --- |
| 선택한 지시·대상·근거와 방 사전·별칭·보호 열을 작업 금고에 넣음 | `analyze_text`가 원문 해시, 형식 버전, 호출자 정책 버전과 후보를 고정 | 기존 규칙·사전·별칭·보호 열·NER를 먼저 적용한다. `on_replacement`의 원문 좌표에서 필수 치환을 제외한다. 대상·근거에 남은 연속 원문 조각을 각각 분석한다. 고정 지시문은 추가 선택 대상에서 제외한다. |
| 006의 `prepare`가 사용자에게 검토 가능한 범위를 보여줌 | 후보는 조각 원문의 Python 코드 포인트 반열린 범위와 `kind`, `sources`를 제공 | 첫 `POST /runs/{run_id}/text-review`는 `kind: text-review`와 `review_id`, 대상 또는 근거 참조, 조각 텍스트, 조각 기준 UTF-16 후보 배열을 로컬로 응답한다. 실험 라우트의 성공 응답은 `Cache-Control: no-store`를 사용한다. 006 현재 모델에 범위 선택 상태가 필요하다. |
| 사용자가 후보를 유지하거나 누락 구간을 가림 | `approve_text_review`는 후보 기본 가림, 정확히 일치하는 `keep`, 겹치지 않는 `add`를 승인 | 둘째 `POST /runs/{run_id}/text-review`는 `text_review: {review_id, keep, add}`를 받는다. 각 선택은 `{segment_id, start, end}`다. 같은 조각의 UTF-16을 코드 포인트로 역변환하고 전체 필드의 문자소 경계를 확인한다. `keep`은 선택한 발생 위치에 한정된다. `add`는 `TERM`으로 발급하며 필수 치환을 넘을 수 없다. |
| 승인한 추가 가림을 기존 작업 금고와 합침 | `project_text_review`는 승인된 `veil` 구간마다 호출자의 치환 콜백을 실행하고 투영 문자열과 원문·출력 좌표를 반환 | 콜백에서 `NAME/ADDRESS/ORG`를 `PER/ADDR/ORG`로 매핑하고 작업 금고의 `issue_review_token`으로 발급한다. POOKA 토큰 패턴 전체와 일치하는 값만 허용한다. 원문 범위를 필드 코드 포인트로 되돌리고, 투영 문자열의 `output_start:output_end`에서 토큰을 가져와 기존 필수 치환과 합친다. 별칭 정규 표기와 전체 셀 복원은 기존 금고를 따른다. |
| 007-C가 선택한 필드의 실제 가림과 직렬화 본문을 검사 | 011 적용 완료는 라이브러리의 구간 승인 확인 | 기존 필수 치환과 011 추가 치환의 원문 범위를 합쳐 007-C에 넘긴다. 검사한 투영과 직렬화 바이트를 대조한 다음 기존 `RunPreviewRead`를 발급한다. 지금의 규칙 전용 자유문 제한도 최종 투영에 다시 적용한다. |
| 사용자가 정확한 본문과 목적지에 동의하고 `/execute`가 단회 발신 | 011 계획과 승인에는 발신 목적지·기한·단회 소비 계약이 없다 | 최종 미리보기 ID와 외부 허용이 모두 필요하다. 기존 주소·본문 동의와 별도 007-C 본문 SHA-256을 확인한다. 현행 기준 버전·편집·사전·열 정책·프로필·목적지를 발신 직전에 재확인하고 같은 바이트를 보낸다. |
| 원문·선택·정책 변경이나 만료 뒤 다시 준비 | 011은 조각 원문 해시와 호출자 정책 버전이 다르면 승인·적용을 거절 | 작업 범위, 목적지·모델, 전체 대상·근거, 스키마, 사전·별칭과 탐지 프로필을 기존 결합으로 대조한다. 여기에 어댑터 정책 버전을 포함한다. 편집·열 변경 취소 처리와 최신 항목 교체는 기존 미리보기 저장소를 공유한다. 계획과 최종 미리보기 기한은 각각 90초다. |

필수 치환을 거치지 않은 조각에서만 011 좌표를 사용한다. 후보와 사용자 선택은 원문 조각을 기준으로 하고, 치환 토큰은 길이가 바뀐 투영 문자열의 좌표로 자른다. POOKA 텍스트 발신 토큰 `[<종류><번호>#<16진 접미>]`는 작업 금고에서 복원한다. 투영은 메모리에서 실행되며 키셋과 임시 파일을 생성하지 않는다. VeilKit `235d5d5`의 소비자 계약은 `docs/specs/modules/text-review.ko.md`에 있다.

## 실험 범위와 남은 결정

| 설정 | 동작 |
| --- | --- |
| `DOCUMENT_TEXT_REVIEW_EXPERIMENT=off` | 기본값. 기존 `/preview`의 요청·응답·OpenAPI와 발신 동작을 사용한다. `text_review`를 포함한 기존 미리보기 요청은 스키마 검사에서 422를 반환한다. |
| `manual` | 010 off. 자동 후보 집합이 비어 있는 정책으로 011을 호출한다. 기존 필수 탐지가 이미 실행되었으며 사용자가 원문 조각에 수동 가림을 추가할 수 있다. |
| `candidates` | 010의 KR·ko 인명·기관·주소 후보를 잔여 조각에 한정해 생성한다. 각 후보를 기본 가림하거나 선택적으로 유지할 수 있다. |

실험 적용 대상은 외부 보호 문서 경로 `managed`, `company`, `claude-managed`다. 플래그가 활성화된 상태로 앱을 시작하면 실험 라우트를 등록한다. 이때 해당 외부 실행기는 실험 라우트에서 발신 미리보기를 준비한다. 합성 REST 검증은 `managed`·`company`로 수행했다. 로컬 실행, 일반 구독 CLI 채팅, 예약·웹 요약, 파일 사본의 영구 금고는 기존 경로를 사용한다. 시작점 `f1c78f8`에는 007-C가 없었다. `backend/app/services/protected_runtime/outbound_guard.py`와 `backend/pipeline/privacy/normalization.py`는 019 `f1a1a5b`와 바이트가 동일한 사본이다. 실험 브랜치의 rc2 lock은 그대로 두고 새 개발판은 임시 의존 경로에서만 검증했다.

- **007-A 채택(2026-12-06).** 실험 경로의 최종 미리보기도 남은 자유문을 `confirmation: review-and-consent`로 반환하고, 실행은 그 미리보기의 본문 해시·주소에 묶은 `review_confirmation`을 요구한다. 011 후보 적용은 공개 본문 검토 확인보다 앞선다. [현재 계약](../specs/protected-runtime.md#마스킹과-전송-전-확인)
- **007-B를 선택하면** 최종 투영을 확인된 출처·구조형 값·발급 토큰으로 판정한다. 허용 범위 밖이면 미리보기 ID 발급 없이 `blocked / restricted-text`로 돌려보낸다. 두 안 모두 007-C 실패를 `blocked / known-value`로 연결할 수 있다.
- **E1 후보는 별도 결정이다.** 010 off에서도 수동 추가가 동작한다. E1 선택 시 검토 범위·정확도·지연을 별도로 인수한다. 이번 합성 후보의 검출과 유지는 블라인드 탐지 품질을 판정할 근거가 아니다. 007-A/B와 E1 채택 여부가 확정되면 제품 플래그·006 화면·서버 결정을 함께 연결한다.

### 필요한 변경

- **제품화 전 해소 사항 (c)은 실험에서 해소했다.** VeilKit `235d5d5`의 공개 투영 API로 옮겨 `_DiscardKeyset`과 비공개 `_save` 의존을 제거했다. 제품 반영에는 VeilKit 정식 `0.1.1rc3` 번호·배포 산출물 확정과 POOKA pin 변경 승인이 필요하다. 한 글자만 잡힌 후보를 더 큰 구간으로 바꾸려면 현재의 비겹침 `add` 계약 아래에서 인접 가림을 두 번 선택하거나 POOKA의 선택 표현으로 다시 분석한다. 한 번의 범위 확장을 지원할 경우 011의 승인 계약을 별도로 조정해야 한다.
- **POOKA**는 006에 `text-review`와 UTF-16 범위 입력을 추가하고 007의 정책 결정을 최종 투영에 연결한다. 007-C, 019 전체 vault 정규화, 사전·보호 열 적용 범위와 리비전 무효화를 같은 기준에서 합친 다음 타임아웃·회복·실수신을 확인한다. 현재 `regex`는 테스트 환경에 있다. 배포 시 007-C와 019의 의존성 선언을 기준으로 설치를 확인한다.
- **weever 통합 충돌**은 `backend/app/api/routes/v1/documents.py`, `backend/app/schemas/documents.py`, `backend/app/services/documents/facade.py`, `backend/tests/test_document_workflow.py`, `docs/specs/protected-runtime.md`에서 확인했다. 프런트 연결 시 `document-dialog.tsx`, `document-panel.tsx`, `manual-change.tsx`, 한·영 메시지와 workbench E2E가 006의 예상 통합 지점이다. 독립 모듈을 먼저 맞추고 최종 작업대의 라우트·편집·복구 계약에 어댑터를 연결한다. 007-C·019 측 변경은 공용 가드·정규화 파일을 공유하므로 중복 적용을 피한다.

## 위험과 실험 경계

| 위험 | 동작과 남은 검증 |
| --- | --- |
| 이중 가림과 토큰 충돌 | 필수 치환을 분석·선택 구간에서 제거하고 011 키셋 표기를 발신에서 배제한다. POOKA가 같은 종류·값이면 토큰을 재사용한다. 기존의 짧은 토큰 접미 충돌 가능성과 같은 표기의 종류가 다를 때 별개 토큰이 되는 동작은 남는다. 들어온 VeilKit 예약 표기와 POOKA 예약 표기를 차단한다. |
| 1.5초 필수 검사 | 첫 요청은 필수 마스킹·분석, 둘째는 승인·적용·가드·직렬화를 기존 워커 풀의 1.5초 제한으로 각각 실행한다. 제한을 넘기면 발신 ID를 발급하지 않는다. 실행 중인 스레드는 끝날 때 정리된다. 실제 CPU NER 콜드·웜, 다량 발췌, 양 OS 시간·피크 메모리는 인수에서 따로 측정한다. |
| 동의 무효화와 경합 | `review_id`는 최종 `preview_id`와 별개이며 실행에 사용할 수 없다. 한 번만 후보 적용을 시작할 수 있고 같은 범위의 최신 요청이나 편집·열 변경이 이전 계획을 취소한다. 적용 중 교체된 계획은 새 발신 동의를 덮어쓸 수 없다. 최종 미리보기도 기존 방식으로 한 번 소비한다. |
| 007-C 순서와 반복값 | 검토를 적용한 뒤, 본문을 보일 권한을 만들기 전에 알려진 값과 필드 좌표를 검사한다. 이후 바이트 해시는 전송 동의와 별도로 검증한다. 한 곳을 가리고 동일한 보호 원값을 다른 곳에 남기거나 유지하면 007-C가 그 두 번째 위치를 차단할 수 있다. 발생 위치별 `keep`과 값 단위 가림·유지 정책의 관계는 007-A/B 결정에서 정한다. |
| 019 정규화와 범위 정합 | 019 비교는 제외 문자와 정규화된 글자를 원래 문자소의 좌표에 연결한다. 실험 vault는 분기점의 버전이라 비-`Cf` 기본 무시 문자가 끼면 검사와 탐지 결과가 달라질 수 있다. 합성 `U+034F`에서 007-C가 남은 표현을 차단하고 원문 전체를 추가 선택하면 통과했다. 정규화한 문자열의 좌표는 011에 넘기지 않는다. 019 전체와 합친 뒤 문자소·필드 경계 및 m-n1 잔존을 재검증한다. |
| 실패와 원문 수명 | `TextReviewValidationError`는 `PREVIEW_EXPIRED`로 매핑한다. 새 공개 API가 없거나 콜백이 실패하면 `PROTECTION_BLOCKED`로 끝난다. 일부 토큰을 발급한 뒤 콜백이 실패해도 작업 금고를 닫고 그 미리보기의 발신을 거절한다. 오류 응답에는 라이브러리의 원문과 세부 메시지가 들어가지 않는다. 남은 원문은 인증된 로컬 미리보기에만 보이고 작업 금고·계획은 RAM에서 기한 내 유지된다. 실제 사용자 자료로 검증하기 전에 화면·로그에서의 표시 범위와 수명을 확인한다. |

## 검증과 재현

macOS arm64와 CPython 3.12.7에서 네트워크를 차단하고 임시 `HOME`과 `ORT_DISABLE_TELEMETRY=1`로 실행했다. VeilKit `235d5d5`의 로컬 코어·native-formats·native-xlsx wheel 세 개의 SHA-256을 대조한 뒤 `0.1.1rc3.dev1`을 임시 경로에 오프라인 설치했다. 기본 pin 대조는 008 스테이징에 보관된 `0.1.0` 모듈을 사용했다. HTTP 검증은 테스트 전송기에서 목적지와 바이트를 계수했다. VeilKit `235d5d5`의 `plans/veilkit-next/evidence/keyless-text-review.ko.md`에 wheel 해시가 있다.

- 독립 리뷰는 기본 off 동등성 36건을 두 pin에서 재현했다. 후속 검증에서 기본 off OpenAPI 전체의 정규 JSON SHA-256은 분기점 `f1c78f8`과 같았다. 기존 `/preview`에 실험 필드를 보내면 422, 비활성 실험 경로는 404였다.
- 키셋 없는 API로 옮기기 전 집중 백엔드 회귀 6개 파일에서 rc2는 209건 통과·10건 건너뜀, 0.1.0은 182건 통과·37건 건너뜀이었다. 이행 뒤 같은 6개 파일에서 로컬 개발판은 217건 통과·10건 건너뜀, 0.1.0은 183건 통과·44건 건너뜀이었다. 0.1.0에서는 공개 투영 API가 필요한 사례를 건너뛰고 실험 플래그를 켠 발신 차단과 수신 0건을 확인했다.
- 정적 검사에서 어댑터의 VeilKit 비공개 가져오기 0건을 확인했다. 여러 치환을 투영하는 동안 파일·임시 파일과 SQLite 연결이 생성되지 않았다. 변형 정책에 대한 공개 검증 오류 매핑, 토큰 패턴 위반 차단, 첫 토큰 발급 뒤 콜백 실패 시 금고 폐기와 발신 0건도 확인했다. [회귀 테스트](../../backend/tests/test_text_review_experiment.py)
- 변이 검사에서 007-C 본문 해시 재검사 제거, 비활성 상태의 검토 선택 거부 제거, 발신 직전 검토 정책 재확인 제거를 각각 탐지했다. 발신 직전 프로필 전환도 본문이 전송되기 전에 차단됐다.
- 010 off 무편집 비교는 동일한 합성 작업 scope 토큰 접미를 주입해 난수를 고정했다. 전각 정형값, 사전·별칭, 공개 문장, 이모지 이후 위치를 포함하며 기존 경로와 3/3 본문·해시 일치다. 007-C가 보호값 잔존을 찾는 경우는 실험에서 추가로 차단된다.
- 인증된 문서 라우트에서 검토 준비·추가 가림·미리보기·동의·초안 변환을 재현했다. 검토 준비와 적용은 수신 0회이며 최종 동의 후 1회다. 승인된 실제 수신 본문에서 나온 토큰을 기존 금고로 숫자 셀에 복원했다. 보호 열 업데이트 후 이전 검토는 만료되고 새 검토에 원값이 노출되지 않았다.
- 실제 후보의 유지·기본 가림, 수동 추가, 잘못된 UTF-16·문자소 위치, 연속 검토 교체, 정책·자료·사전·리비전 변경, 시간 초과와 지연 워커 정리, 직렬화 변조, 007-C의 반복값 잔존 차단을 다시 검증했다.

인계 문서의 `dist/keyless-review-rc3-dev1`를 `VEILKIT_KEYLESS_WHEEL_DIR`로 지정해 저장소 루트에서 실행한다. 기본 pin 대조는 `PYTHONPATH`의 임시 개발판 위치를 기존 0.1.0 모듈 디렉터리로 바꿔 같은 테스트를 실행한다.

```sh
set -eu
scratch=$(mktemp -d)
mkdir "$scratch/home" "$scratch/tmp" "$scratch/uv-cache"
export HOME="$scratch/home" TMPDIR="$scratch/tmp" UV_CACHE_DIR="$scratch/uv-cache"
export ORT_DISABLE_TELEMETRY=1 PYTHONDONTWRITEBYTECODE=1
printf '%s\n' '(version 1)' '(allow default)' '(deny network*)' > "$scratch/no-network.sb"
core="$VEILKIT_KEYLESS_WHEEL_DIR/core/veilkit-0.1.1rc3.dev1-py3-none-any.whl"
formats="$VEILKIT_KEYLESS_WHEEL_DIR/native-formats/veilkit_native_formats-0.1.1rc3.dev1-cp311-abi3-macosx_11_0_arm64.whl"
xlsx="$VEILKIT_KEYLESS_WHEEL_DIR/native-xlsx/veilkit_native_xlsx-0.1.1rc3.dev1-cp311-abi3-macosx_11_0_arm64.whl"
printf '%s  %s\n' \
  7e9d436577b818221ca6e458ea0fb5f0541fa7c216de6600d69f3db01583a3c6 "$core" \
  657f99490b6e61db6977a9e737c8eea52f76fd5cfa51d0e7f18f631a9b213c86 "$formats" \
  265b25f71ce5ae349bbb59c411dbb900765695e36f64a1cbeb8009f9f9a405c4 "$xlsx" | shasum -a 256 -c
sandbox-exec -f "$scratch/no-network.sb" uv pip install --offline --no-deps \
  --target "$scratch/dev1" "$core" "$formats" "$xlsx"
export PYTHONPATH="$PWD/backend:$scratch/dev1:$BACKEND_SITE_PACKAGES"
sandbox-exec -f "$scratch/no-network.sb" "$BACKEND_PYTHON" -m pytest -q -p no:cacheprovider \
  backend/tests/test_{text_review_experiment,document_workflow,protected_runtime,corpus_privacy_runtime,eval_stage_app,cli_input_plan}.py
```

양 OS 설치본, 006의 실제 화면, 보호 Claude 네이티브 통합, 실제 NER 모델과 005 및 독립 블라인드 세트는 후속 인수 범위다.
