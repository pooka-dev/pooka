# 보호 실행과 모델 연결

## 채팅방의 실행기

일반 채팅은 기기에 설치하고 구독 계정에 로그인한 두 CLI를 실행한다. Claude Code는 Claude Opus 5.5(`claude-opus-5-5`, CLI 2.1.280 이상), Codex는 GPT-6.2 Astra(`gpt-6.2-astra`)를 요청한다. 사용자는 낮음(`low`), 보통(`medium`, 기본), 높음(`high`) 중 하나를 고른다. 앱이 선택한 노력 수준을 매 요청 CLI에 전달한다. [Claude 모델과 노력 수준](https://code.claude.com/docs/en/model-config) · [Codex 모델](https://developers.openai.com/codex/models)

Runtime Doctor에서 설치·프로토콜·로그인을 점검한다. Codex 모델 목록은 해당 CLI의 카탈로그이며 실제 계정 권한은 실행 결과로 확인한다. 모델을 쓸 수 없으면 오류를 표시하고 사용자가 다시 선택한다. 앱이 개인 API 키나 다른 모델로 자동 재시도하는 경로는 없다. 기존 채팅 우선순위는 지원되는 CLI만 남겨 읽는다. 기기의 파일과 작업 설정은 유지한다.

외부 전송에 동의한 텍스트를 로컬에서 가명처리한 뒤 CLI에 입력하고, 응답을 복원해 방에 저장한다. 최근 대화를 포함하도록 선택하면 같은 방의 완료된 CLI 대화 최대 세 턴도 함께 검사한다. 과거의 첨부 원본과 문서 도구 결과는 일반 채팅에 전달하지 않는다. 아래의 보호 문서 실행기는 별도 방 작업에서만 사용한다.

로컬 모델 설정에서 기기 내 OpenAI 호환 서버의 `/v1` 주소를 입력하고 설치된 모델 목록을 조회해 하나를 고른다. 저장할 때 목록에서 다시 확인한다. 선택은 사용자별 SQLite 설정으로 유지하며 최초 기본값은 `DOCUMENT_LOCAL_BASE_URL`, `DOCUMENT_LOCAL_MODEL`이다. 루프백 호스트에 직접 연결하고 리디렉션과 환경 HTTP 프록시를 끈다.

| 문서 실행기 | 실제 추론과 전송 조건 |
| --- | --- |
| `local` | 기기 내 선택한 모델로 발췌를 보낸다. |
| `managed` | `DOCUMENT_EXTERNAL_MODEL=gpt-6.2-astra`와 `OPENAI_API_KEY`로 OpenAI에 한 번 요청한다. 실행별 외부 전송 동의를 확인한다. |
| `company` | `DOCUMENT_COMPANY_BASE_URL`의 HTTPS OpenAI 호환 엔드포인트에 `DOCUMENT_COMPANY_MODEL`을 요청한다. 사내 vLLM·Ollama를 HTTPS 게이트웨이 뒤에 연결할 수 있다. `DOCUMENT_COMPANY_API_KEY`는 선택 사항이다. 사용자에게 외부 경로로 표시하고 실행별 동의를 확인한다. |
| `claude-local`, `claude-managed` | 설치된 Claude Code를 macOS 샌드박스에서 실행하고 각각 기기 내 모델 또는 앱 관리 OpenAI 경로를 사용한다. 호환성을 확인한 네이티브 조합에서 활성화한다. 계정 로그인 정보는 프로세스에 전달하지 않는다. |
| `codex`, `claude` 일반 텍스트 채팅 | 사용자가 외부 전송을 선택한 한 턴의 입력을 별도 CLI에서 실행한다. 대화·첨부 경로를 전달하지 않는다. Codex App Server와 Claude의 출력 이벤트를 NDJSON으로 중계한다. 완료한 대화는 방에 저장한다. CLI 설정·공급자 연결에서 전체 발신을 통제할 수 없어 보호 문서 실행은 차단한다. |

보호된 Claude 어댑터는 macOS 26 arm64의 Claude Code 2.1.71, SHA-256 `f3d8129ec7ddaf158c10e193df546421499d69b7f44ec2f0b67c3fe54f601cb9`에서 검증했다. 다른 빌드는 Doctor에서 보호 실행 미지원으로 표시한다. 기존 구독형 CLI의 인증 범위와 호환성을 별도로 확인해야 한다.

프로세스는 빈 임시 홈과 세션용 일회성 키를 받는다. macOS가 앱에서 고른 임시 폴더와 모델 릴레이용 루프백 포트 하나를 허용한다. 릴레이는 호출자와 승인한 사용자 메시지를 확인한 뒤 앱이 조립한 발신 본문만 정해진 추론 서버에 전달한다. 사용자 계정, CLI 시스템 프롬프트, 파일 경로, 모델 서버 인증 헤더는 이 경계를 넘는 항목에서 제외한다. 출력이 릴레이가 받은 답변과 같은지 확인한 뒤 기기에서 복원한다. 실패·시간 초과 시 다른 업체로 자동 재시도하지 않는다.

## 마스킹과 전송 전 확인

규칙 검사는 NFKC 비교용 문자와 원문 인덱스 대응을 사용한다. 헤더로 지정한 값, 정형 전화·이메일·등록번호/카드 등 기존 규칙, `pyahocorasick` 사전에서 겹친 구간 전체를 보호한다. RapidFuzz가 한글 자모 점수로 별칭 후보를 제시한다. 사용자 확인 결과만 방별 별칭 사전에 보관한다. 같은 대상을 묶은 문서 제안에는 사용자가 정한 대표 표기를 복원한다. 정확한 원문 인용은 원본 근거에서 조회한다.

발신 미리보기에는 선택된 모델로 보낼 JSON 본문이 들어간다. 실행기, 기기 내 설정, 자료 범위, 사전과 필수 탐지 프로필을 해당 실행에 묶는다. 미리보기의 금고와 본문은 RAM에서 90초간 유지한다. 이후 실행은 같은 방·작업의 최신 미리보기 한 개를 한 번 소비한다. 사용자가 선택을 바꾸거나 앱을 다시 열면 새 미리보기를 만든다. 인증 헤더는 미리보기에 넣지 않는다.

검사에서 예약 토큰 표기, 무결성 오류 또는 1.5초 시간 초과가 발생하면 발신을 중단한다. 알려진 토큰의 전체 셀 복원에서는 문자열·유한 숫자·불리언을 검증한다. 작업이 끝나거나 취소되면 금고를 비운다. 기본 에이전트도 새 턴마다 RAM 금고를 사용한다. 이전 설치에서 만든 암호화 `.pii-vault` 파일은 새 요청에서 읽지 않는다.

완성된 한국어 웹 변경 요약은 복원한 한글 이름 바로 뒤의 은·는, 이·가, 을·를, 과·와, 으로·로를 받침에 맞춘다. 원문에서 그대로 인용한 표현, 코드·인용 구간과 발음을 결정하기 어려운 값은 보존한다. CLI 스트림과 Excel 셀은 원래 값 그대로 복원한다.

### 선택형 한국어 CPU NER

아래 명령은 저장소 루트에서 실행한다. 두 번째 명령은 고정된 파일 약 15.5 MB를 받아 SHA-256을 검사한 뒤 앱 데이터 폴더의 모델 디렉터리에 원자적으로 설치하고 이 프로필을 선택한다. 앱과 명령에서 같은 `MEDIA_DIR`를 사용한다.

```sh
uv sync --directory backend --extra korean-ner
uv run --directory backend --extra korean-ner pooka cmd install-korean-ner
```

개별 진단용 폴더에는 `--destination <폴더>`로 설치할 수 있다. 이 경우 명령이 출력하는 `DOCUMENT_NER_MANIFEST`와 `DOCUMENT_NER_MANIFEST_SHA256`으로 해당 프로필을 선택한다. ONNX Runtime과 Rust 토크나이저만 필요하다. 첫 보호 요청 때 모델을 로드하고 256토큰 창과 32토큰 중첩으로 처리한다. 5분 유휴 후 세션 참조를 해제한다. 선택한 파일이 손상되거나 필수 라이브러리가 빠지면 전송을 차단한다.

고정 모델은 KoELECTRA-small-v3를 한국어 개인정보 탐지용으로 미세 조정한 INT8 그래프다. 모델 카드에 가중치 Apache-2.0 및 두 외부 학습 자료 CC BY 4.0가 기재돼 있다. 설치본에는 고정한 모델 카드와 토크나이저가 함께 들어간다. 학습 데이터와 가중치는 앱에 번들하지 않는다. [고정 모델 카드](https://huggingface.co/atonlee/koelectra-ko-pii-ner/blob/1e75c01e707232401883cf364151bbe2e560c708/README.md)

## 터미널용 텍스트 프록시

`PII_PROXY_TOKEN`에 로컬 전용 무작위 토큰을 설정하고 다음 명령으로 켠다. 프록시는 `127.0.0.1`에만 바인딩하며 종료하면 수신을 멈춘다. 외부 경로는 `--engine company --allow-external` 또는 `--engine managed --allow-external`처럼 시작할 때 선택한다. 이 프로세스에는 명령을 실행하는 환경의 모델 설정이 적용된다.

```sh
export PII_PROXY_TOKEN="$(openssl rand -hex 32)"
uv run --directory backend pooka cmd pii-proxy --engine local --port 8893
```

클라이언트의 기본 주소를 `http://127.0.0.1:8893/v1`, 모델을 `pooka`으로 설정한다. OpenAI Chat Completions는 Bearer 토큰, Anthropic Messages는 `x-api-key`로 같은 로컬 토큰을 전달한다. 전송하는 모든 메시지와 시스템 지시를 매 요청 검사한다. 텍스트만 지원하며 도구·이미지·미지원 필드와 브라우저 Origin 요청을 거절한다. SSE 요청은 전체 응답의 보호 토큰을 검증한 뒤 완성된 텍스트를 반환한다. Anthropic 형식에는 공급자가 보고한 입력·출력 토큰 수가 필요하다. 이 주소로 보내지 않은 터미널 트래픽은 해당 프록시의 처리 범위 밖이다.

## 재현한 범위

2026-11-25 macOS arm64에서 합성 문장·셀 11개와 별칭 쌍 4개를 검사했다. 정답 범위의 모든 원문 문자가 가려졌을 때만 보호 성공으로 집계했다.

| 항목 | 결과 |
| --- | --- |
| 규칙·헤더·사전 | 12개 개인정보 구간 중 11개 전체 보호. 자유 본문의 단서 없는 인명 1개 누락 |
| 동일 자료 + 고정 INT8 실모델 | 12개 중 12개 전체 보호. 8개 공개 값 모두 유지, 로컬 복원 11개 모두 원문 일치 |
| 별칭 | 승인한 쌍 2개를 연결. 미승인 쌍 2개는 각각 유지 |
| NER 포함 평가 소요 | 이 Mac에서 두 번 측정한 첫 실행 219~310 ms, 같은 프로세스의 다음 실행 약 20 ms. 짧은 자료 세트 전체 기준 |
| 네이티브 CLI | 실제 Claude Code가 제한된 루프백 릴레이를 호출. 합성 모델 서버에서 이름·전화 원문 0건. 별도 파일·포트 차단, 선택 파일·포트 접근 성공. 진행 중 추론은 취소하고 실패한 모델 요청은 1회에서 종료 |
| 실제 로컬 생성 | macOS 32 GiB에서 오프라인 llama.cpp와 Qwen2.5-0.5B-Instruct Q4_K_M을 구동했다. 실제 보호 Claude를 거쳐 합성 연락처 셀을 정확히 복원했고 근거 ID를 유지했다. 웹 공지 날짜 3월 2일 → 9일 변경도 기기의 같은 모델에서 한국어로 요약했다. |

이 테스트에서 소형 Qwen은 전화번호가 포함된 자유 문장을 주면 문장 전체를 셀 값으로 제안했다. 근거를 전화번호 셀로 좁히면 기대한 값만 돌려줬다. 사용자는 근거와 값을 함께 확인한 뒤 초안을 승인한다. 모델 목록에 있으면서 실행에 실패하는 경우도 재현했다. 기기 내 Ollama에 등록된 구형 GGUF의 텐서 형식을 현재 런타임이 해석하지 못했다. 이 오류에서는 다른 제공자를 호출하지 않고 종료한다. 검증용 Qwen은 임시 파일에서 구동했다. [테스트 모델](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67)

독립 한국어 평가 세트의 누락률·오병합률, 실제 서비스 계정, Windows 8 GB에서의 앱 전체 피크 RAM은 추가 검증 대상이다. 다음 명령으로 고정 자료를 재평가한다. 실제 모델 평가는 위의 선택형 모델을 설치한 환경에서 실행한다.

```sh
cd backend
uv run python -m evals.protected_documents
uv run --extra korean-ner python -m evals.protected_documents --with-ner
uv run --extra korean-ner pytest tests/test_protected_runtime.py
POOKA_NATIVE_PRIVACY_TEST=1 uv run pytest tests/test_protected_runtime_native.py
# 보호 CLI를 지원하는 Mac에서 선택한 로컬 모델로 합성 문서·웹 요약까지 실행
DOCUMENT_LOCAL_MODEL="내-모델명" DOCUMENT_LOCAL_BASE_URL=http://127.0.0.1:11434/v1 \
  POOKA_NATIVE_PRIVACY_TEST=1 POOKA_LIVE_LOCAL_MODEL=1 uv run pytest tests/test_protected_runtime_native.py
```
