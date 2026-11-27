# POOKA Phase 1·2 모듈 E2E 보고서

2026-11-27 KST · 앱 `feat/agent-corpus-green` · 기준 `a3dafad` 위 작업 트리

[로드맵](../roadmap.md) · [Archify 로드맵 HTML](../../.archify/explainer-pooka-roadmap-20261127-023700/pooka-roadmap.html) · [채택한 결정](../roadmap-decisions.md) · [에픽 태스크와 상태](README.md#작업) · [v1 체크포인트](v1-checkpoints.md)

## 적용한 기본안

- 예약에서 XLSX의 지정한 셀에 변경 초안을 만들고, 매 회차 사용자가 검토·승인해 새 버전을 확정한다. 원래 방에 요약이 남고 예약에서 해당 문서의 상세 변경 내역을 연다.
- 긴 입력은 전체를 앱의 로컬 API에서 검사한 뒤 사용자가 확인한 구간 하나를 보낸다. 같은 실행에서 보낸 값과 남은 원문을 구분한다.
- 규칙 시간대의 당일 동의는 웹 변경분의 외부 요약에만 적용한다. 방 자료 예약은 기기 안에서 실행한다.
- 사용자가 선택한 Claude Code 우선과 영구 픽셀 가림·가명 치환을 반영했다. 지원 선언은 확인한 OS·실행기·형식에 한정한다.

## 모듈별 검증

| 모듈 | 확인한 제품 경로 | 확인 범위와 남은 검증 |
| --- | --- | --- |
| 예약 제안·실행·복구 | 채팅 요청 가로채기, POOKA 등록, 반복·동시 확정 한 건, 확인 전 발신 0회. 놓친 회차를 확인한 뒤 실행하며 로그인 재개와 마지막 체크포인트를 보존한다. | 브라우저는 YAML에서 이어진 예약과 채팅에서 등록한 알림을 확인했다. 012·013의 실제 ego-lite 포털 로그인과 Space 인계는 별도 실측이 남았다. [회차](progress/261127_012_schedule-worker-assembly.md) · [등록](progress/261127_013_schedule-task-registration.md) |
| 예약의 방 자료·문서 | 지정 파일의 첫 6줄 검토 또는 첫 3줄 요약, 고정 알림, XLSX의 지정 셀 수정 초안, 원래 방의 요약과 문서 승인 연결을 검증했다. | 현재 제품의 방 자료 요약은 범위를 표시한 발췌다. 상호작용하는 체크리스트, 일반 지시를 해석하는 예약 실행, 다중 셀 일괄 수정은 추가 구현이 필요하다. [로컬 작업 사양](../../docs/specs/desktop-runtime.md) |
| 웹 수집·변경 비교·전송 동의 | 계정·출처·셀렉터가 다른 기준의 재사용을 거절한다. 동의는 규칙 시간대 날짜·목적지·읽기 범위를 재확인한다. 첫 기준·무변경에서는 모델 호출 0회다. | 웹 비교는 독립 포트를 연결했고 합성 캡처와 회귀를 실행했다. 실제 로그인 환경과 가린 방문 화면 7일 보관 검증이 남았다. [수집](progress/261127_010_browser-capture-stage.md) · [비교](progress/261127_011_web-snapshot-comparison.md) · [일일 동의](progress/261126_020_daily-summary-consent.md) |
| 문서 원본·워크북·엔티티 | 세 읽기 포트에 대역을 주입하고 기본 읽기 0회, 식별 열 연결과 보호 헤더 반영을 HTTP에서 확인했다. 실제 HWPX와 Excel의 초안·수정·승인·복원·다운로드를 Chromium에서 실행했다. | 독립 원문 추출·엔티티 단계는 제품 경로에 연결했다. 검증된 식별자에 연결하고 이름만 같은 경우 후보를 제공한다. 기타 한글 표 배치와 장기 승인 별칭은 별도 범위다. [Excel](progress/261127_002_workbook-reader-stage.md) · [원문](progress/261127_003_document-source-stage.md) · [엔티티](progress/261127_004_document-entity-stage.md) |
| 문서 제안·확정·통합 | 원문 근거·값 타입·현재 버전을 확인하고 유효한 초안만 저장한다. 중복·낡은 기준·원본과 수식·병합 보존을 시험했다. | 고정 Claude Code 2.1.71에서 파일 읽기·루프백 목적지 격리, 합성 HWP에서 가명 발신 1회와 Excel 승인까지 검증했다. 독립 `pipeline.workflow`의 실행과 제품 연결을 확인했다. 006·008의 전용 평가 HTTP와 제품 단계의 전체 교체 표는 남았다. [제안](progress/261127_005_document-proposal-stage.md) · [확정](progress/261127_006_document-publication-stage.md) · [조립](progress/261127_007_protected-workflow-integration.md) |
| 긴 입력·같은 실행의 질문과 추가 입력 | 최초·중간 긴 입력에서 전체 가명 처리와 한 구간 전송, 늦거나 중복된 응답 거절을 검증했다. 실제 Claude Code 2.1.332의 같은 프로세스 추가 입력과 질문 처리는 격리된 합성 루프백 모델을 사용해 확인했다. | 실계정 외부 왕복, Windows, Codex 실행 중 입력 지원은 별도 검증 사항이다. 질문의 자유 답변은 가명 처리 후 전송하고, 답변에 대한 미리보기는 남아 있다. [채팅](progress/261126_022_agent-chat-basics.md) · [실행기](progress/261127_009_local-runtime-stage-integration.md) |
| 파일 가명·복원 | MD·TXT·CSV·DOCX·XLSX·HWPX 합성 견본, 앱 HTTP에서 검증된 탐지 프로필 요구, 방 암호화 금고, 타 방 복원 차단, 잔여 재검사를 시험했다. | 위험한 삽입 부위는 사본 생성을 차단한다. 실제 NER 품질·배포 검증, 별도 CLI와 실행기의 직접 파일 작업이 남았다. [파일 보호](progress/261126_023_file-pseudonymization.md) |
| Phase 2 이미지 | 단일 PNG/JPEG/WebP 경로에서 영구 픽셀 가림, 가명 프롬프트 치환자, 다시 읽지 못한 사본 차단을 확인했다. OCR 결과가 제공된 실제 HTTP 발신 준비와 합성 모델 발신을 검사했다. | 실제 RapidOCR는 단일 합성 공지로 확인했다. 삽입 이미지·다중 페이지 및 100쪽 성능·독립 정답 평가, 외부 이미지 사본 배포는 남았다. [이미지](progress/261127_015_image-prompt-masking.md) |
| 공용 계약과 개발 평가 | 독립 wheel 7개를 별도 import 경로에서 확인했다. 실행 조정기에서 준비·실행권·발신·판정·저장 순서를 검사했다. 개발 평가의 인증, 최신 보고서의 메타데이터 검증과 제품 앱 분리를 확인했다. | 별도 개발 콘솔과 Next 중계의 Chromium 4개를 통과했다. 전체 포트의 교체 표와 일부 전용 단계 HTTP가 남았다. [공용 계약](progress/261127_001_stage-ports-and-fixtures.md) · [개발 평가 백엔드](done/261127_014_eval-console-backend.md) |
| macOS·Windows | 프로덕션 프런트엔드와 macOS arm64 앱 번들 빌드. 데스크톱 런타임 17개 통과. | 서명·공증 자격증명과 Windows 실기기가 필요하다. Windows CIM 테스트는 macOS에서 건너뛰었다. [macOS](progress/261125_004_macos-desktop-release.md) · [Windows](pending/261126_005_windows-desktop-release.md) |

## 통합 검증 결과

- **백엔드** 전체 pytest 1,115개 통과, 28개 환경 조건으로 건너뜀. 실제 RapidOCR가 포함된 번들 런타임에서 단일 이미지의 지우기와 재검사도 확인했다.
- **번들 CPU NER** ONNX 합성 모형의 초기화·추론·만료 후 재로드를 실제 패키지 런타임으로 확인했다. 한국어 NER의 독립 표본 품질은 측정하지 않았다.
- **보호 문서 실바이너리** 고정 Claude Code 2.1.71을 사용한 macOS 보호 실행 5개 통과. 격리된 합성 모델로 원문 미발신, 지정한 경로·포트 이외 접근 거절, 취소, 오류 종료와 HWP → XLSX 승인을 확인했다.
- **프런트엔드** Vitest 144개 통과. 프로덕션 빌드 및 Chromium 데스크톱 14개 통과. Mobile Chrome 대상 시나리오 2개 통과.
- **서명 전 macOS 번들** 격리한 프로필에서 두 번 실행하는 패키지 스모크 1개 통과. 트레이 복귀, 이전 파일 재열기, 이전 이름의 데이터 이전, 놓친 예약 확인과 한 건 실행을 검증했다. 데스크톱 단위 테스트 17개 통과, Windows CIM 1개 건너뜀.
- **개발 평가 콘솔** Chromium 4개 통과. 60개 실행기의 일괄 결과, 106건 보고서 JSON, 오프라인 판정, 요약·재현 명령, 프록시 거절과 프로덕션 경로 제외를 확인했다. 동시에 요청한 평가도 독립 판정한다.
- **단계 평가** 106건 중 직접 통과 54건, pytest 담당 46건, 환경 건너뜀 6건. 건너뛴 6건은 별도 브라우저 캡처 하네스의 Playwright 조건이며 프로덕션 UI Chromium 검증과 구분한다.
- **원본과 증거** 실제 사용자 파일이나 포털 데이터를 쓰지 않았다. 합성 파일과 버전, 종료·권한 거절·중복 시나리오를 임시 SQLite 및 테스트 프로필로 독립 실행했다.

## 재현 명령

- 백엔드 전체는 `make test`로 실행한다. 문서, 채팅, 예약 및 보호 시간 경계는 `uv run --directory backend pytest tests/test_document_workflow.py tests/test_monitoring.py tests/test_eval_stage_app.py`로 다시 확인할 수 있다.
- 보호 실행은 macOS 26 arm64에서 Doctor가 확인한 Claude Code 2.1.71을 `PATH`에 둔 뒤 `POOKA_NATIVE_PRIVACY_TEST=1 uv run --directory backend pytest tests/test_protected_runtime_native.py tests/test_document_workflow.py::test_native_hwp_to_approved_excel_over_loopback -k 'not real_local_model'`로 확인할 수 있다.
- UI 단위는 `npm --prefix frontend run test:run -- --no-cache`로 실행한다. 제품 E2E는 임시 SQLite에 마이그레이션을 적용한 루프백 백엔드와 `npm --prefix frontend run build`로 만든 프런트엔드를 연결한다. `frontend`에서 `PLAYWRIGHT_BASE_URL`을 임시 프런트엔드 URL로 지정하고 `npx playwright test e2e/workbench.spec.ts e2e/design-system.spec.ts --project=chromium --no-deps --workers=1`을 실행한다.
- macOS 앱 번들에서는 `npm --prefix desktop run test:smoke`를 실행한다. 기본 번들 위치가 다르면 `POOKA_SMOKE_EXECUTABLE`에 실행 파일 경로를 준다. 앱을 임시 프로필로 두 번 실행하고 사용자 환경을 바꾸지 않는다.
- 코퍼스 평가는 `uv run --directory backend python -m evals.report`로 실행한다. 개발 평가 HTTP는 별도 프로세스 `python -m evals.serve`를 사용한다.

## E2E에서 고친 경계

- 시작 검사에서 놓친 회차가 나오면 전체 예약 화면을 연다. 채팅 작성란을 기다리게 하고 기존 방과 원래 예약 방으로 이동할 수 있다.
- 보호 문서의 실제 발신 직전에 기기 DB의 방·기준 버전, 실행권, 동의 기한, 방의 가림 어휘와 열 규칙, 탐지 프로필과 실행 목적지를 재확인한다. 같은 문서의 승인·취소가 발신이나 새 저장을 앞질렀는지 점검한다.
- 파일 업로드가 진행될 때 식별 열 입력을 기다리게 하고 자료 교체 시만 입력을 지운다.
- Claude 응답 선택에는 앱이 발급한 참조를 쓰고, 이미 가린 같은 값을 중간 자유 입력에서도 치환한다. 질문 취소가 다른 질문을 닫지 않도록 현재 실행·요청을 대조한다.
- 예약 화면에서 실행 중인 방을 떠날 때 확인을 받는다. 느리게 응답한 이전 방의 메시지를 새로 고른 방에 표시하지 않는다.
- 레거시 예약 API는 웹 예약 경계로 제한한다. 새 유형은 사용자 확인 뒤 중복 없이 확정하며 DB 커밋 뒤 성공을 응답한다.
- 이미 로그인까지 진행한 회차는 재시작 시 같은 Space의 로그인 대기로 돌려놓는다. 실행권이 끝난 로컬 작업은 메시지·초안을 게시하지 않는다.
- 보호 문서의 ZIP 항목 이름과 XML 이름에도 값 검사를 적용한다. 이미지 재검사에서 남겨둔 글줄을 확인하지 못하면 보호 결과로 내보내지 않는다.

## 독립 리뷰

독립 리뷰에서 지연된 발신의 동의 만료와 방 가림 규칙 변경, 평가 요청 간 공용 환경 충돌, 예약 화면의 실행 중 방 이동을 재현했다. 수정 뒤 같은 경로를 다시 확인했다. 문서 단계·코퍼스·평가 관련 독립 회귀는 146개 통과, 환경 조건으로 8개 건너뜀이다.

## 완료 기록

각 태스크의 **모듈 검증 체크포인트**에 검증 시각, 관찰한 상태, 열린 수용 기준을 기록했다. 수용 기준과 검증을 모두 마친 변경은 출고 커밋과 함께 `done`으로 이동하는 에픽 규칙을 따른다.
