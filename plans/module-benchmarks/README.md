# POOKA 모듈별 오픈소스 후보와 벤치마크

2026-11-27 KST · 제품 기준 `19b84a0`

재현 가능한 합성 작업에서는 실제 라이브러리를 실행해 결과 정확도와 시간을 함께 확인했다. 이 문서는 현재 모듈과 비교 후보, 첫 측정 결과를 찾는 곳이다. 제품 출고에 필요한 기능 검증과 실기기 작업은 별도 기록을 따른다. [측정 표](results/2026-11-27-macos-arm64.md) · [원본 JSON](results/2026-11-27-macos-arm64.json) · [Phase 1·2 잔여 작업](../../agent-work/2611-desktop-first/phase-1-2-remaining.md)

## 후보와 우선 검증 범위

| 현재 모듈 | 후보와 비교할 경계 | 측정 항목 |
| --- | --- | --- |
| **파일 보호·한글·Office·OCR·NER.** POOKA 가명 모듈, kordoc, lxml, OfficeCLI, RapidOCR, 고정 ONNX NER. | python-hwpx·rhwp, openpyxl·Calamine, python-docx·Open XML SDK, ahocorasick_rs, Presidio, Korean PP-OCRv5·Tesseract `kor`. 모델 버전, 라이선스, 입력 계약과 지원 범위를 따로 기록한다. [후보별 조사와 출처](document-candidates.md) | 민감 값 탐지·복원과 원본 보존을 먼저 검증한다. 수식·병합·원문 위치, 문서 파트와 픽셀 잔류를 확인한 뒤 단계 시간과 전체 왕복을 잰다. |
| **문서 엔티티·조정·발행.** 검증된 식별자, 명시적인 방 단위 연결, POOKA 단계 실행권과 SQLite 전이. | 같은 규칙의 Python 인덱스와 현재 순회 방식, 별칭 추천에 같은 스코어를 구현한 대조군을 검토한다. 장기 실행 저장 후보 PydanticAI의 StepPersistence도 기존 초안·승인·복원 권한과 저널에 남는 데이터를 비교한다. [현재 엔티티](../../backend/pipeline/entities/__init__.py) · [조정기](../../backend/pipeline/workflow/__init__.py) · [RapidFuzz](https://github.com/rapidfuzz/RapidFuzz) · [PydanticAI 실행 지속성](https://pydantic.dev/docs/ai/capabilities/durable_execution/overview/) | 동명이인·충돌에서 오연결 0건, 오래된 기준에서 새 게시 0건을 확인한다. 100·1,000개 행의 조회 시간, 경쟁 승인과 취소 복구의 지연·저장 횟수를 기록한다. |
| **예약 의도·회차.** 한국어 의도 규칙, 표준 `zoneinfo`, 로컬 SQLite 워커. | `dateutil.rrule`과 APScheduler의 트리거를 달력 계산 후보로 둔다. 기존 참조 시각·DST·회차 묶음 계약과 POOKA 사용자 확인은 따로 시험한다. [예약 계산](../../backend/pipeline/schedule/__init__.py) · [dateutil 반복 규칙](https://dateutil.readthedocs.io/en/stable/rrule.html) · [APScheduler 누락 회차와 병합](https://apscheduler.readthedocs.io/en/3.x/userguide.html#missed-job-executions-and-coalescing) | 같은 시각 입력과 다음 회차·누락 회차 수로 비교한다. 타임존·DST, 중복 확정, 종료·절전 뒤 확인 전 실행 0건을 별도로 확인한다. 회차 계산과 사용자 확인 이후 실행은 따로 잰다. |
| **웹 수집·변경 비교.** ego-lite의 계정·Space 경계, POOKA 범위 검증과 `difflib`. | Playwright·Puppeteer의 브라우저 컨텍스트를 읽기 어댑터 후보로, patiencediff를 줄 비교 후보로 둔다. 브라우저 컨텍스트 자체가 로그인 인계 정책을 대신하지는 않는다. [브라우저 어댑터](../../backend/app/services/monitoring/browser.py) · [Playwright 컨텍스트](https://playwright.dev/docs/browser-contexts) · [Puppeteer 컨텍스트](https://pptr.dev/api/puppeteer.browser.createbrowsercontext) · [patiencediff](https://github.com/breezy-team/patiencediff) | 고정 로컬 페이지에서 로그인 대기·재개, 외부 출처 차단, 반복 줄·변경 순서·범위 불일치를 먼저 재생한다. 브라우저 시작, DOM 읽기, 변경 비교, 재개를 각각 기록한다. |
| **CLI 실행기와 로컬 API.** Python stdio/NDJSON, FastAPI·Pydantic. | JSON 객체 디코드 비교에는 orjson을 쓴다. ACP의 대화·취소는 어댑터 계약 후보이며 가명 검사·응답 저장·실행기 인증을 기존처럼 적용해야 한다. API 오버헤드는 같은 인증·스키마·응답을 건 Starlette와 비교할 수 있다. [CLI 어댑터](../../backend/pipeline/runtime/cli.py) · [orjson](https://github.com/ijl/orjson) · [ACP](https://agentclientprotocol.com/protocol/v1/overview) · [Starlette 요청](https://starlette.dev/requests/) | 합성 프레임 512개의 디코드 시간과 별도로, 프로세스 준비·첫 이벤트·취소·응답 저장을 잰다. 누락 프레임·길이 상한·취소 뒤 게시 0건을 확인한다. |
| **로컬 저장.** SQLite, SQLAlchemy, aiosqlite. | 표준 `sqlite3`와 APSW 드라이버를 같은 WAL·내구성·트랜잭션 수에서 비교한다. 드라이버 비교에서 SQLite 리비전이 다르면 결과에 같이 표시한다. [저장소 연결](../../backend/app/db/sqlite.py) · [SQLite WAL](https://sqlite.org/wal.html) · [APSW](https://github.com/rogerbinns/apsw) | 임시 파일의 쓰기·재열기, 성공 커밋 수와 읽기 결과를 먼저 확인한다. 앱의 승인·예약 쓰기 경합, 실패 시 직전 확정본과 복구 지연은 별도 시나리오다. |
| **데스크톱·채팅 화면·다이어그램.** Electron/Next.js, assistant-ui·A2UI, Archify. | Tauri와 Wails에서 같은 POOKA 백엔드를 붙인 패키지로 데스크톱 비용을 비교한다. UI의 메시지 전송은 AI SDK `useChat`으로 같은 이벤트를 재생하고 기존 카드·키보드 시나리오를 유지한다. Mermaid는 로컬 다이어그램 렌더의 부분 후보로, Archify의 검증·SVG·HTML까지 포함하려면 동일 출력을 갖춘 경로끼리 잰다. [Electron 프로세스 지표](https://www.electronjs.org/docs/latest/api/app#appgetappmetrics) · [Tauri 사이드카](https://v2.tauri.app/develop/sidecar/) · [Wails](https://wails.io/faq/) · [AI SDK UI](https://ai-sdk.dev/docs/reference/ai-sdk-ui/use-chat) · [Mermaid](https://mermaid.js.org/config/setup/mermaid/usage.html) | 첫 입력 준비까지 시간, 유휴·트레이·피크 프로세스 트리 메모리, 설치 용량, 긴 입력 포커스, 카드 스트림 사용성을 확인한다. 설치 앱·다이어그램 후보 수치는 별도 증거로 관리한다. |

## 실행과 보고서

앱 저장소 루트에서 실행한다. Python·OS·아키텍처·CPU 모델과 수·임시 저장 볼륨, 라이브러리 버전, 합성 픽스처 및 정답의 SHA-256, 개별 표본, p50·p95를 JSON에 기록한다. `--tag`에 커밋 또는 실험 ID를 넣는다. 두 보고서를 비교할 때 `--context`에 같은 기기·전원·저장·부하 조건을 나타내는 식별자를 준다.

```sh
uv run --directory backend python -m evals.benchmarks list
uv run --directory backend python -m evals.benchmarks run --warmups 2 --samples 15 --context lab-arm64-ac --tag baseline --out /tmp/pooka-bench-before.json
uv run --directory backend python -m evals.benchmarks run --warmups 2 --samples 15 --context lab-arm64-ac --tag candidate --out /tmp/pooka-bench-after.json
uv run --directory backend python -m evals.benchmarks compare /tmp/pooka-bench-before.json /tmp/pooka-bench-after.json --out /tmp/pooka-bench-comparison.json
uv run --directory backend python -m evals.benchmark_markdown /tmp/pooka-bench-after.json > /tmp/pooka-bench-after.md
uv run --directory backend python -m evals.benchmark_markdown /tmp/pooka-bench-comparison.json > /tmp/pooka-bench-comparison.md
```

선택 후보는 버전을 고정한 별도 개발 환경에 설치한다. 예를 들어 임시 대상 디렉터리에 다음 휠을 설치하고 같은 Python에서 `PYTHONPATH`로 전한다. `--workload`를 반복해 필요한 작업만 실행할 수 있다. RapidOCR는 실제 번들 Python 또는 OCR 옵션을 갖춘 별도 Python에서 실행하고, Tesseract에는 `eng` 모델이 필요하다. [openpyxl 3.1.5](https://pypi.org/project/openpyxl/3.1.5/) · [APSW 3.54.1.0](https://pypi.org/project/apsw/3.54.1.0/) · [ahocorasick-rs 1.0.4](https://pypi.org/project/ahocorasick-rs/1.0.4/) · [orjson 3.11.5](https://pypi.org/project/orjson/3.11.5/)

```sh
candidate_dir=$(mktemp -d)
uv pip install --target "$candidate_dir" --only-binary ':all:' \
  'openpyxl==3.1.5' 'et-xmlfile==2.0.0' 'apsw==3.54.1.0' \
  'ahocorasick-rs==1.0.4' 'orjson==3.11.5'
PYTHONPATH="$candidate_dir" uv run --directory backend python -m evals.benchmarks run --context lab-arm64-ac --out /tmp/pooka-bench-candidates.json
```

## 결과를 해석하는 기준

- 각 표본의 출력이 정답과 일치할 때 해당 측정의 시간 통계를 낸다. 미설치·환경 불가, 오류, 정답 불일치는 사유와 함께 기록한다. 비율은 같은 측정 환경 식별자를 기록하고 OS·CPU·저장 볼륨·Python·측정 방법·픽스처·정답·측정 범위가 일치할 때 계산한다.
- p50·p95는 표본 하나의 워크로드 전체 시간이다. `operations_per_sample`에서 표본당 일의 양을 확인한다. 후보/기준 또는 이후/이전 배율은 1보다 작을 때 해당 표본의 시간이 줄었다는 의미다. 같은 기기라도 전원·부하 상태를 맞추고 순서를 바꿔 반복 측정한다. 현재 보고서가 파일 자체를 식별하지 않는 Tesseract 언어 데이터나 시스템 시간대 데이터가 달라지면 측정 환경 식별자에도 변경을 반영한다.
- 첫 Excel 후보는 동일한 셀 두 개를 읽는다. POOKA는 추가 구조 검사와 메타데이터도 계산하므로 두 수치를 표에 남기고 후보 대비 비율은 내지 않는다. 저장 측정은 같은 WAL과 `synchronous=FULL`을 설정하되 SQLite 자체 버전이 다를 수 있다.
- OCR 첫 결과는 영문·숫자 합성 PNG 한 장의 새 프로세스 판독이다. RapidOCR 제품 작업자는 좌표·신뢰도까지 만들고 Tesseract 후보는 텍스트를 출력한다. 각 시간은 남기고 두 엔진의 직접 비교 배율은 생략한다. 한국어 정확도, 이미지 영구 가림과 잔여 검사, 100쪽 처리량은 별도 독립 정답과 워크로드가 필요하다. 현재 도구는 시간과 정답을 기록한다. 메모리 RSS·설치 크기·플랫폼 E2E는 시나리오별로 따로 기록한다.
- 확장 시 `benchmark_workloads.py` 또는 모듈별 파일에 `Workload`와 `Variant`를 추가한다. 고정 합성 데이터, 독립 오라클, 타이밍 구간과 후보 의존성 버전을 정의한다. 실행 중 원본 문서, 로그인 세션, 원문·복원 값, 외부 추론은 사용하지 않는다. [워크로드 계약](../../backend/evals/benchmark_contract.py) · [지속 검증 태스크](../../agent-work/2611-desktop-first/progress/261127_016_module-benchmarks.md)
