# POOKA 프로젝트 로드맵

2026-11-27 기준 · 앱 `feat/agent-corpus-green` · 기준 구현 커밋 `19b84a0`

POOKA v1의 대표 업무는 같은 채팅방에서 정기적으로 거래처 포털을 확인하고, 한글 공지와 Excel을 대조해 변경안을 승인하는 일이다. 예약·원본·근거·승인 기록은 사용자 기기에 둔다. 첫 설치 대상은 macOS Apple Silicon이다. [제품 기획](../docs/product-plan.md#대표-업무) · [데스크톱 에픽 완료 기준](2611-desktop-first/README.md#기능별-완료-기준)

이 로드맵은 큰 모듈의 책임, 다음 완료 조건과 모듈 간 의존성을 기록한다. 구체적인 구현 상태와 테스트는 해당 태스크와 [v1 체크포인트](2611-desktop-first/v1-checkpoints.md)에 남긴다. 동작이나 정책을 판단할 때는 [현재 사양](../docs/specs/README.md)과 [ADR](../docs/adr/README.md)을 확인한다.

[Archify 로드맵 HTML](../.archify/explainer-pooka-roadmap-20261127-023700/pooka-roadmap.html) · [Phase 1·2 착수 전 결정 검토](roadmap-decisions.md)에서 확정 범위, 제품 선택, 명세와 실측 기준을 확인한다.

[Phase 1·2 잔여 작업](2611-desktop-first/phase-1-2-remaining.md)에는 열린 수용 기준과 실환경 의존 조건을 정리했다. [라이브러리 후보와 벤치마크](../plans/module-benchmarks/README.md)에는 모듈별 비교 후보·실행법과 첫 측정을 기록했다.

[PL-001 Mac 일반 공개 역산 계획](../plans/001-macos-release/README.md)에서 네 출고 에픽과 오늘 시작할 작업을 확인한다. OS별 설치와 기능별 수용 기준은 [PL-002 데스크톱 실행·출고 계획](../plans/desktop-delivery/README.md)에서 관리한다.

## 단계별 범위

### Phase 1 · 로컬 예약과 문서·입력 보호

| 영역 | 완료 기준 |
| --- | --- |
| **예약 가로채기와 등록** | POOKA 채팅과 예약 화면에서 시간·대상·지시 제안을 확인한 뒤 로컬 SQLite에 한 번 등록한다. POOKA 워커가 실행한다. Claude 예약 형식 호환, 외부 예약 생성과 동기화는 제품 범위에서 제외한다. [예약 등록](2611-desktop-first/progress/261127_013_schedule-task-registration.md) |
| **예약 업무와 기존 문서 수정** | 웹 확인·변경 알림, 고정 알림·체크리스트, 방 자료의 반복 검토·요약과 기존 문서 수정을 Phase 1에 포함한다. 문서 수정 회차에서 기준 버전과 결과 참조를 남기고 문서 변경 내역(diff) 또는 변경 요약을 공유한다. Mac 후보는 유효 공지를 자동으로 골라 직전 승인본으로 단일 XLSX의 검토 사본을 준비한다. 공지가 불명확하면 사용자에게 이번 공지를 묻고, 사용자가 사본을 수락한 뒤 같은 방에 변경 요약과 차이를 남긴다. [채택 결정](roadmap-decisions.md#mac-첫-공개-결정) [회차 시나리오](../plans/schedule/runs.md#웹페이지가-없는-반복-업무) |
| **예약 실행과 재시작** | POOKA가 트레이에 있는 경우를 포함해 앱이 실행 중이고 기기가 깨어 있을 때 회차를 처리한다. 종료 중 놓친 회차가 있으면 앱 재시작 시 바로 **예약 화면**을 열어 시작 여부를 확인한다. 사용자 확인 전에는 놓친 회차를 자동 실행하지 않는다. [회차 워커](2611-desktop-first/progress/261127_012_schedule-worker-assembly.md) · [예약 화면](2611-desktop-first/progress/261125_023_zero-ui-workspace.md) |
| **예약 결과와 중단 지점** | 각 회차에 완료 결과 또는 마지막 체크포인트와 중단 사유를 표시한다. 사용자는 원래 방과 근거를 열 수 있고, 유효한 체크포인트가 있으면 그 지점에서 재개할 수 있다. 발신 여부가 불확실한 회차는 자동 재시도하지 않는다. [회차 기록 설계](../plans/schedule/runs.md) |
| **보호 문서** | 작성창의 텍스트·붙여넣기를 보호하고, MD·TXT·CSV 및 DOCX·XLSX·HWPX의 같은 형식 가명 사본과 복원·잔여 검사를 검증한다. 파일 안에서 검사하기 어려운 이미지·삽입 개체는 제거하거나 발신을 차단한다. [파일 가명 사본](2611-desktop-first/progress/261126_023_file-pseudonymization.md) · [보호 DOCX 생성](2611-desktop-first/pending/261126_002_protected-docx-output.md) |
| **최초·중간 입력 호환** | 최초 전송과 실행 중 추가 입력·요청 응답이 모두 발신 전에 로컬 보호 경계를 거치는지 확인한다. 중간 입력은 같은 실행의 금고를 쓴다. 실행 중 추가 입력·요청 응답은 Claude Code부터 지원하고 Codex는 실환경 검증 뒤 활성화한다. 붙여넣기 등 긴 입력은 보내기 전에 허용 크기에 맞춰 나누고, 길이·분할 구간·전송 범위를 UI에 보여준다. 원문은 로컬에 두고 사용자가 확인한 범위만 보낸다. [채팅 기본 경험](2611-desktop-first/progress/261126_022_agent-chat-basics.md) |

### Phase 2 · 이미지 호환

이미지·스크린샷과 문서에 포함된 이미지, 스캔 페이지의 감지와 픽셀 마스킹을 검증한다. 사본의 보호 영역은 영구 가림하고 원본은 기기에서 연다. AI가 가린 부분을 참조할 수 있게 그곳에서 확인된 값을 가명 치환자로 바꿔 프롬프트에 넣는다. 원래 값과 대응표는 기기에 둔다. 검사할 수 없는 자료는 제거 또는 발신 차단 경계를 유지한다. [이미지 보호 계획](../plans/file-pseudonymization/README.md)

### 이후 · 기타 형식 호환

형식을 보존하는 PPTX·PDF 텍스트 층·HWP 바이너리 등은 형식별로 안전한 읽기·쓰기와 잔여 검사·복원 가능성을 검증한 뒤 지원 범위를 정한다. 기존 HWP 근거 추출은 문서 검토 경로에서 유지한다. [형식별 계획](../plans/file-pseudonymization/README.md#형식별-방식과-난이도)

### OS 지원 순서

| OS | 출시 검증 |
| --- | --- |
| **macOS Apple Silicon** | 첫 설치 대상. 서명·공증 설치본에서 예약 가로채기·재시작 복구, 결과·중단 지점, 보호 문서와 최초·중간 입력 흐름을 확인한다. [macOS 설치본](2611-desktop-first/progress/261125_004_macos-desktop-release.md) |
| **Windows** | 다음 설치 대상. 같은 Phase 1 흐름을 Windows 설치본과 트레이에서 검증하고, 8 GB 실기기의 유휴·문서 처리 피크 자원을 측정한다. [Windows 설치본](2611-desktop-first/pending/261126_005_windows-desktop-release.md) |

## 모듈별 진행 상태

[백엔드 모듈별 실행 태스크](2611-desktop-first/progress/261125_025_agent-stage-apis.md#백엔드-모듈별-실행-태스크)에서 단계별 담당 문서, 병렬 착수 조건과 검증 경로를 찾는다.

| 모듈 | 책임 | 현재와 다음 완료 조건 |
| --- | --- | --- |
| **데스크톱 실행·설치** | Electron이 루프백 Next.js·FastAPI, 창·트레이·재실행과 설치 리소스를 관리한다. | **부분 검증.** 이번 arm64 앱 번들에서 트레이 복귀, 파일 재열기, 이전 프로필 이전과 놓친 예약의 한 건 실행을 확인했다. 서명·공증, kordoc 고지, 깨끗한 기기에서 설치와 업데이트가 남았다. Windows 설치와 실측은 별도 작업이다. [macOS](2611-desktop-first/progress/261125_004_macos-desktop-release.md) · [Windows](2611-desktop-first/pending/261126_005_windows-desktop-release.md) |
| **로컬 저장·접근 제어** | 방과 계정의 접근, SQLite 메타데이터와 앱 데이터 폴더의 파일, 용량 한도와 복구를 맡는다. | **부분 검증.** SQLite·파일과 용량 제한이 연결됐다. CLI 응답의 SQLite 저장과 웹 회차 게시 분리는 작업 트리에서 검증했다. 실제 디스크 부족, 수동·예약 쓰기 경합 및 복구 후 원본·확정본 조회와 내보내기를 확인한다. 템플릿의 관리·데모 경로는 별도 권한과 진입점을 유지한다. [저장](2611-desktop-first/progress/261125_002_sqlite-desktop-storage.md) · [템플릿 경로 결정](../docs/adr/0007-keep-template-surfaces.md) |
| **채팅방·작업 공간** | 채팅, 자료와 근거 패널, A2UI 결과 카드 및 검토 조작을 제공한다. 디자인 시스템과 키보드·보조기기 동작을 관리한다. | **부분 검증.** 예약 확인, 식별 열 승인, 긴 붙여넣기의 가명 미리보기와 선택 구간 전송을 제품 브라우저에서 검증했다. CLI 요청 카드의 실계정과 입력기·보조기기 검증이 남았다. [채팅](2611-desktop-first/progress/261126_022_agent-chat-basics.md) · [디자인 시스템](2611-desktop-first/progress/261125_024_design-system.md) · [Zero UI](2611-desktop-first/progress/261125_023_zero-ui-workspace.md) |
| **문서·근거·승인** | HWP/HWPX와 Excel을 읽고, 엔티티와 원문 근거를 연결해 변경안을 검증한다. 사본·초안·사용자 승인·버전 복원을 맡는다. | **부분 검증.** 합성 HWPX에서 Excel 승인·복원까지 확인했다. 화면의 `entity_binding`, 주입한 Excel 읽기 3종의 기본 파서 호출 0회와 독립 wheel을 확인했다. 실제 적격 실행의 외부 발신부터 승인까지 남았다. 보호 근거를 연결한 DOCX 생성은 별도 작업이다. [문서 계약](2611-desktop-first/progress/261125_016_document-contracts.md) · [리뷰 화면](2611-desktop-first/progress/261125_013_agent-pipeline-frontend.md) · [DOCX](2611-desktop-first/pending/261126_002_protected-docx-output.md) |
| **개인정보·외부 발신** | 탐지·마스킹·실행별 금고·로컬 복원과 보호 발신 동의를 맡는다. | **부분 검증.** 보호 경로에서 목적지·직렬화 본문에 동의를 묶는다. 독립 `pipeline.privacy`는 작업 트리에서 검증했다. 실제 발신 차단과 독립 표본의 누락·과탐, 종료·취소 후 금고 정리를 다시 확인한다. 텍스트·붙여넣기와 우선 문서 6종의 보호를 합성 자료로 검증했다. Phase 2는 단일 이미지의 영구 가림·가명 치환자를 확인했고 삽입 이미지·다중 페이지와 독립 탐지 표본이 남았다. [이미지](2611-desktop-first/progress/261127_015_image-prompt-masking.md) [발신 경계](../docs/adr/0004-outbound-privacy-boundary.md) · [로컬 PII](2611-desktop-first/progress/261125_003_local-pii-and-model-routing.md) · [파일 사본](2611-desktop-first/progress/261126_023_file-pseudonymization.md) |
| **에이전트 실행기·스킬** | Claude Code·Codex와 모델 어댑터의 호환 계약, 준비 상태·실행 이벤트·취소 및 스킬 권한을 관리한다. | **부분 검증.** 실제 Claude Code 바이너리의 같은 실행 질문·추가 입력을 격리된 합성 모델로 확인했다. 독립 `pipeline.runtime`의 실행·저장 경계를 확인했다. 실계정 왕복·Windows·Codex의 실행 중 입력 및 허용 스킬 연결이 남았다. [실행기 계약](2611-desktop-first/progress/261125_022_agent-runtime-contract.md) · [실계정 기록](2611-desktop-first/progress/261126_021_cli-pii-roundtrip-e2e.md) · [스킬](2611-desktop-first/progress/261126_003_bundled-skill-packaging.md) |
| **웹 읽기·예약** | 공개 검색, ego-lite 읽기·로그인 재개, 스냅샷 비교, 로컬 예약 등록과 회차 처리를 맡는다. | **부분 검증.** 채팅 예약안·한 건 등록, 놓친 회차 복구와 원래 방 결과를 확인했다. 알림, [회차별 체크리스트](2611-desktop-first/desktop-checklist-cycle-2026-11-27.md), 방 자료 발췌, XLSX 수정 초안을 로컬 워커에 연결했고 웹 변경분의 당일 동의·범위를 검증했다. 실제 포털의 같은 Space 복귀와 가린 방문 화면의 보관이 남았다. [웹 모니터링](2611-desktop-first/progress/261125_010_chat-room-web-monitoring.md) · [예약 설계](../plans/schedule/create.md) · [동의·증거](2611-desktop-first/progress/261126_020_daily-summary-consent.md) |
| **공용 계약·평가** | 제품 단계의 계약과 합성 픽스처, 독립 평가 앱·보고, 단계별 설치·교체 검증을 관리한다. | **부분 검증.** 공용 계약과 별도 평가 앱, 106개 사례, 보고 CLI와 개발 콘솔을 확인했다. 독립 wheel과 보호 문서 조정기, 평가와 제품 앱의 분리를 검증했다. 단계별 전체 교체 표와 전용 평가 HTTP 일부가 남았다. [평가 기반](2611-desktop-first/done/261126_011_stage-eval-contracts.md) · [025 단계 작업](2611-desktop-first/progress/261125_025_agent-stage-apis.md) · [콘솔 설계](../plans/eval-console/README.md) |
| **공개 소개·온보딩** | 제품의 약속, 데모, 설치·제한 안내와 공개 랜딩을 관리한다. | **부분 검증.** 앱 저장소의 제품 소개는 출고 기록이 있다. 별도 `pooka/landing`의 정적 홈은 로컬 커밋 `6a475fc`까지 확인했다. 공개 배포는 확인이 남았다. 영문 랜딩은 별도 저장소의 `agent-work/misc/pending/261127_001_pooka-english-landing.md`에 아직 범위를 채우지 않은 로컬 태스크 초안이 있다. 설치 링크와 데모는 실제로 검증한 설치본·지원 조건에 맞춘다. [앱 랜딩 작업](2611-desktop-first/done/261125_026_product-landing.md) · [제품화 기준](../docs/product-plan.md#기능-검증과-제품화) |

## 마일스톤

날짜 대신 아래 완료 조건으로 진행을 판단한다. 포털·CLI 실제 환경 준비, 저장 복구, 서명·설치 준비는 문서와 예약 구현을 기다리지 않고 진행할 수 있다.

| 마일스톤 | 실행 순서와 완료 조건 |
| --- | --- |
| **보호 문서 대표 흐름** | 식별 열 승인·전달과 Excel 읽기 교체를 합성 HWPX → Excel 제품 경로에서 검증했다. 근거가 모호하거나 행이 다를 때의 검토 경로를 확인했다. 적격 실행기의 실제 발신에서 보호 원문 누출 0건, 수식·병합 보존, 승인 전 확정본 유지와 복원을 확인한다. [문서 태스크](2611-desktop-first/progress/261125_016_document-contracts.md) · [025 교체 기준](2611-desktop-first/progress/261125_025_agent-stage-apis.md#병합과-교체-기준) |
| **로컬 반복 업무** | 기존 웹 예약으로 실제 ego-lite 로그인 인계·재개 후 변경분이 같은 방에서 `DRAFT_READY`까지 이어지는지 확인한다. 무변경·중복·절전 복구 회차도 검증한다. 채팅 예약은 POOKA에서 가로채 한 번 등록한다. 알림·방 자료 검토/요약·기존 문서 수정도 회차로 실행하며, 문서 수정은 변경 내역 또는 요약과 기준·결과 버전을 남긴다. 앱 재시작 시 놓친 예약을 바로 보여주고 시작 여부를 확인한다. 원래 방이나 예약 화면에서 결과 또는 중단 지점·사유를 열 수 있게 한다. 웹 변경분의 외부 요약 당일 동의와 방문 증거는 해당 정책·저장 검증과 함께 진행한다. [브라우저](2611-desktop-first/progress/261125_005_desktop-browser.md) · [예약 만들기](../plans/schedule/create.md) · [동의·증거](2611-desktop-first/progress/261126_020_daily-summary-consent.md) |
| **macOS 출시 검증** | 서명·공증한 새 설치본을 깨끗한 arm64 환경에 설치한다. 한 시나리오에서 정기 포털 회차의 로그인 인계·같은 Space 재개, 원래 방의 신규 공지, 웹과 HWP 근거를 담은 Excel 초안, 사용자 승인과 다음 회차의 기준 파일 재사용까지 확인한다. CLI·저장도 검증하고 업데이트 뒤 기록을 열며, 용량 부족에도 기존 원본·확정본을 읽을 수 있는지 확인한다. 배포 고지와 재현용 데모를 설치본에 맞춰 기록한다. [macOS 배포](2611-desktop-first/progress/261125_004_macos-desktop-release.md) · [에픽 완료 기준](2611-desktop-first/README.md#기능별-완료-기준) |
| **개발 평가 콘솔** | 개발용 루프백 서버와 `/dev/eval` Next 중계에서 106개 사례 및 실행기 60개 일괄 평가를 검증했다. 불일치 경로와 재현 명령, 최근 보고서 복귀, 프로덕션 경로 제외를 확인했다. [평가 콘솔](../plans/eval-console/README.md#수용-기준) |
| **Windows 지원** | 다음 설치 대상으로 8 GB Windows에서 트레이·자동 시작·저장과 유휴 300 MB 및 문서 처리 피크 700 MB 목표를 실측한다. [Windows](2611-desktop-first/pending/261126_005_windows-desktop-release.md) · [경량 PII](2611-desktop-first/pending/261126_004_windows-light-pii-gateway.md) |
| **별도 확장 검증** | Phase 2 단일 이미지 가림·치환자를 검증했다. 삽입 이미지·스캔 페이지와 대량 처리 성능이 남았다. 이후 PPTX·PDF·HWP 바이너리 등 기타 형식의 가명 사본을 검증한다. 사용자 계약 원격 실행기는 지원 범위·권한·전송 경계를 검증한 뒤 연결 여부를 정한다. [파일 사본](2611-desktop-first/progress/261126_023_file-pseudonymization.md) · [실행기 계약](../docs/adr/0003-agent-runtime-contract.md) |

## API 지도와 평가 기록 읽는 법

- 첨부 「pooka API 지도」는 라우트·서비스·저장소와 문서 실행 관문을 보는 참고 자료다. 제품의 엔드포인트는 등록 코드, 백엔드 작업량과 모듈 분리는 025에서 확인한다. 컨트롤러가 바뀌어도 위 모듈의 책임과 대표 업무로 진행을 추적한다. [제품 라우트 등록](../backend/app/api/routes/v1/__init__.py) · [025 단계별 API 작업](2611-desktop-first/progress/261125_025_agent-stage-apis.md) · [기존 아키텍처 그림](../.archify/architecture-pooka-system-20261125-214636/pooka-system.html)
- 보호 문서·구독 CLI 문맥·보호된 웹 요약의 발신 경계와 공개 검색·ego-lite 페이지 읽기의 경계를 각각 확인한다. [외부 발신 정책](../docs/adr/0004-outbound-privacy-boundary.md) · [브라우저·검색 사양](../docs/specs/desktop-runtime.md#웹-읽기와-로그인)
- 평가 앱과 106개 코퍼스는 구현돼 있다. 60개는 실행기 배정, 46개는 pytest 담당이다. 개발 콘솔은 별도 루프백 평가 앱에 연결한다. 회귀 통과 수·건너뛴 이유는 그날의 테스트 환경과 함께 체크포인트에서 읽는다. [평가 앱](../backend/evals/eval_app.py) · [v1 백엔드 체크포인트](2611-desktop-first/v1-checkpoints.md#백엔드) · [콘솔 설계](../plans/eval-console/README.md)

## 진행 기록

- 이번 구현의 [Phase 1·2 모듈 E2E 보고서](2611-desktop-first/phase-1-2-e2e-report.md)에서 예약, 문서, 실행기, 입력, 파일·이미지와 앱 설치 결과를 확인한다. 각 태스크의 검증 체크포인트는 해당 수용 기준을 추적한다.

### 2026-11-27

- Phase 1 예약 S18에서 항목 미리보기·로컬 게시·회차별 확인을 구현했다. [데스크톱 기획 대조와 검증](../plans/reports/desktop-checklist-cycle-2026-11-27.html) · [작업 019](2611-desktop-first/progress/261127_019_desktop-checklist-cycle.md)

- 예약, 입력, 문서, 마스킹, 이미지, 데스크톱을 병렬로 구현했다. pytest 1,115개, Vitest 144개, Chromium 데스크톱 14개, Mobile Chrome 대상 2개와 서명 전 arm64 앱 재실행을 확인했다. 19개 모듈 태스크에 검증 시각과 열린 기준을 남겼다. [모듈 E2E 보고서](2611-desktop-first/phase-1-2-e2e-report.md)
- 사용자 요구를 [단계별 범위](#단계별-범위)에 반영했다. Phase 1은 POOKA 로컬 예약과 재시작 확인, 텍스트·우선 문서·입력 보호다. 이미지 호환은 Phase 2, 기타 형식은 이후로 두고 macOS와 Windows의 설치본 검증 순서를 연결했다.
- `d2b57e1`에 데스크톱·워크북 변경을, `a3dafad`에 POOKA 디자인 시스템 제품 적용을 기록했다. Chromium 12개와 Vitest 144개, 서명 전 arm64 앱 스모크를 통과했다. Chromium의 CLI 발신·포털 로그인 상태는 합성했다. [디자인 시스템 검증](2611-desktop-first/progress/261125_024_design-system.md#검증)
- 기준 커밋 위의 **미커밋 작업 트리**에서 마스킹·로컬 실행기·예약 인식·회차 계산의 독립 wheel 네 개와 로컬 저장 분리를 확인했다. 백엔드 1,037개 통과, 48개 건너뜀. 단계 평가 53개 직접 통과, 7개 환경 건너뜀, 46개 pytest 담당이다. [025 단계별 API 작업](2611-desktop-first/progress/261125_025_agent-stage-apis.md) · [v1 백엔드 체크포인트](2611-desktop-first/v1-checkpoints.md#백엔드)
- 이 로드맵에 전체 모듈과 마일스톤을 정리했다. 식별 열 승인 화면, 공용 포트·테스트 대역, Excel 읽기 교체부터 착수할 수 있다. 실제 CLI·포털·설치본 확인은 해당 환경이 준비되는 대로 병행한다. [현재 체크포인트](2611-desktop-first/v1-checkpoints.md)

## 갱신 방법

1. 세션을 시작할 때 해당 모듈의 다음 완료 조건을 읽고 기존 태스크에서 이어간다. 여러 모듈에 걸친 일은 실제 검증을 책임질 태스크와 연결한다.
2. 구현·검증·차단 사유가 달라지면 해당 태스크와 v1 체크포인트에 환경과 근거를 적는다. 모듈의 상태·다음 완료 조건·의존성이 바뀐 경우 로드맵의 해당 행과 마일스톤도 같은 변경에서 갱신한다.
3. 서로 다른 세션에서 이어야 할 변화는 진행 기록 상단에 날짜를 붙여 추가한다. 커밋, 작업 트리, 합성 검증, 실환경 검증, 공개 배포의 근거를 구분해 적는다. 태스크 상태는 [공용 진행 규칙](README.md#진행과-출고)을 따른다.

- Phase 1 예약·문서와 Phase 2 이미지 보호는 [페이즈별 목업](../plans/reports/phase-mocks-2026-11-27.html)에서 독립 실행한다. 공통 가림 근거와 실제 API 응답 형식은 [작업 020](2611-desktop-first/done/261127_020_phase-mocks.md)에서 검증한다.
