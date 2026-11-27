---
id: 261125_004_macos-desktop-release
date: 2026-11-25
task: macos-desktop-release
epic: 2611-desktop-first
status: progress
started-at: 2026-11-25
related-code:
  - Makefile
  - .github/workflows/desktop-package.yml
  - desktop/package.json
  - desktop/stage.cjs
  - desktop/smoke.cjs
  - backend/scripts/install-officecli.sh
  - backend/scripts/install-archify.sh
  - backend/kordoc
  - backend/app/services/file_upload.py
  - frontend/src/components/a2ui/office-catalog.tsx
  - frontend/src/components/chat/chat-input.tsx
spec: [docs/specs/desktop-runtime.md]
adr: docs/adr/0001-local-only-runtime.md
review: 2026-11-27 독립 검토에서 패키징 워크플로와 스모크 검증 범위 확인
acceptance:
  - macOS Apple Silicon 클린 환경에서 별도 개발 도구 없이 앱을 실행한다
  - HWP/HWPX 첨부와 Word 미리보기·다운로드 및 재시작 후 접근을 검증한다
  - 설치된 Codex의 채팅 실행과 CLI 미설치 상태의 문서 흐름을 검증한다
  - 서명과 공증, 업데이트 후 로컬 데이터 보존을 배포 산출물에서 확인한다
  - 저사양 Windows에서 같은 Electron 앱의 트레이 운영과 경량 경로를 실측한다
links: [261125_001_electron-local-runtime, 261125_002_sqlite-desktop-storage, 261125_003_local-pii-and-model-routing, 261125_007_cli-agent-runtime, 261125_008_bundled-skills-and-office-workflow, 261125_015_local-only-runtime]
---

# macOS 설치본과 첫 사용 검증

## 목표

macOS Apple Silicon용 설치본에서 문서 기능을 실행한다. 앱은 기기의 루프백과 SQLite, 번들된 Python·Node·문서 도구를 사용한다. [015 로컬 실행 기반](../progress/261125_015_local-only-runtime.md) · [문서 도구 연동](../../../docs/integration.md) · [파일 처리](../../../docs/file-processing.md)

## 0.1.0 릴리즈 후보 계획 · 2026-11-27

[에픽의 첫 릴리즈 작업 순서](../README.md#첫-macos-릴리즈-작업-순서)에 따라 로컬 검증 후보에서 시작한다. 배포 산출물에는 검증한 macOS arm64 DMG, SHA-256, 서드파티 고지와 릴리즈 노트를 둔다. 노트에는 데모, 합성 HWP/HWPX와 Excel 검토, 저장 위치, 모델·브라우저 준비 조건과 검증 범위를 제공한다. [문서 검토 예제](../../../docs/specs/document-review.md) · [알려진 제한](../../../docs/known-limitations.md)

1. 깨끗한 체크아웃의 npm·uv 잠금 파일로 런타임을 준비하고 후보 DMG를 빌드한다. `hdiutil verify` 후 읽기 전용 마운트에서 앱 실행과 로컬 프로필 생성을 확인한다.
2. 동일 설치본에서 데모 채팅의 DOCX 생성·미리보기·다운로드, HWP 근거와 Excel 승인, 트레이 해제·복귀, 이전 프로필 재시작을 검증한다. [기존 데모](../../../README.md#try-the-local-demo-no-api-key)를 재생해 문서 흐름과 안내를 확인한다.
3. 저장소의 보호 실행·평가·예약 회귀를 실행하고 사용한 실제 런타임과 합성 대역의 경계를 기록한다. 회귀가 발생하면 해당 작업에서 고친 뒤 관련 검증을 다시 실행한다.
4. 패키징한 툴·모델·폰트와 고지를 대조한다. 첫 공개 후보에서는 재배포 조건을 확인 중인 Archify 런타임을 제외한다. [002 번들 감사](../done/261127_002_release-bundle-audit.md) · [서드파티 고지](../../../THIRD_PARTY_NOTICES.md)
5. Developer ID와 공증 연결이 준비된 환경에서 공개 후보를 다시 빌드한다. 서명된 앱과 최종 DMG의 공증 티켓을 확인하고 별도 macOS Apple Silicon 환경에서 새 설치와 이전 데이터의 재열기를 검증한다. 최종 DMG의 해시와 고지는 이 검증 이후 확정한다. [서명 환경과 공증 수동 작업](../../manual-task/261127_001_macos-release-signing.md)

각 단계의 실제 명령, 호스트, 결과를 아래에 남긴다. 다른 버전에서 직접 업데이트한 결과와 합성 이전 프로필 호환 결과는 각각 기록한다.

## 범위

- Electron 설치본에 Next.js·FastAPI 실행 환경과 OfficeCLI·kordoc, 앱 기본 스킬을 포함한다. Archify 실행 환경은 배포 대상 자산과 라이선스가 확인된 번들을 사용한다. 실행 파일, 서드파티 구성요소와 고지를 실제 산출물에서 확인한다.
- 첫 실행 시 준비 상태, 설치된 CLI·ego-lite 상태, 모델 선택과 연결 실패를 표시한다. 키 없이 확인 가능한 데모, 실제 모델을 쓰는 문서 작업과 설치된 Codex 세션을 각각 검증한다. [007 로컬 CLI 실행](261125_007_cli-agent-runtime.md) · [008 기본 스킬](261125_008_bundled-skills-and-office-workflow.md)
- macOS 코드 서명·공증과 앱 업데이트 과정을 검증한다.

### Windows 경량 실행 검증

- 첫 배포는 macOS Apple Silicon에서 진행한다. Windows에서는 같은 Electron 앱으로 RAM 8 GB·외장 GPU 없는 PC의 로컬 실행과 트레이 동작을 검증한다. 사용자는 로그인할 때 앱을 자동으로 시작할지 정한다. 주 창을 닫아 트레이에서 실행 중일 때 예약 상태를 유지하고, 창을 다시 열면 같은 작업을 조회한다. 앱을 종료하면 루프백 서버와 앱이 시작한 워커가 정리된다. [로컬 실행](261125_001_electron-local-runtime.md) · [채팅방별 예약](261125_010_chat-room-web-monitoring.md)
- 트레이 유휴 상태에서 Electron·로컬 서버·앱이 관리하는 자식 프로세스의 같은 시점 메모리를 합쳐 **300 MB 이하**를 목표로 한다. 창을 연 유휴 상태, 문서 처리와 개인정보 검사 피크 **700 MB 이하**, 브라우저와 외부 CLI의 추가 사용량을 함께 기록한다. 로컬 LLM 없이 경량 게이트웨이와 승인된 외부 실행을 연결해 확인하고, 실측 결과로 Windows 설치본 범위를 결정한다. [자원 예산](../agent-pipeline.md#windows-자원-예산) · [경량 게이트웨이](../lightweight-pii-gateway.md)
- 브라우저 상태를 확인하고 설치되지 않았으면 다운로드 링크를 표시한다. 테스트 페이지에서 읽기와 로그인 인계, 재개를 확인한다. OCR 확장 기능을 포함하는 빌드에서는 픽셀 가림·전송 차단을 검증하고 단계별 메모리를 기록한다. [브라우저 검증](261125_005_desktop-browser.md)

## Acceptance

- [ ] 깨끗한 macOS Apple Silicon 환경에서 설치본을 열고 로컬 서버와 데모 채팅을 실행한다. 앱이 프로젝트 운영 서버 없이 시작하고 SQLite와 출력 파일을 기기에 저장하는 것을 확인한다.
- [x] 깨끗한 소스 체크아웃에서 버전 관리에 포함된 잠금 파일과 해당 패키지 매니저로 의존성을 고정 설치하고 Next.js `standalone` 빌드를 재현한다. 배포 빌드와 CI가 같은 잠금 파일을 사용한다.
- [ ] CLI·ego-lite가 없는 상태에서 설치 안내와 앱 내 문서 흐름을 확인한다. Codex가 설치된 상태에서는 앱에서 선택해 합성 작업을 스트리밍하고 후속 질문과 중단을 검증한다.
- [ ] 실제 HWP/HWPX의 본문과 표를 읽어 요약하고 Word로 생성한다. 결과물 미리보기와 원본·생성 파일 다운로드를 확인한다.
- [x] 같은 Excel 문서에서 초안 변경과 출처를 미리 보고 한 파일을 확정한다. 이전 버전을 열고 복원할 수 있다.
- [ ] 로컬 첨부에서 출처가 있는 수정안을 받고, 필요한 별칭 확인과 외부 전송 허용을 초안 확정과 별개로 처리한다. [BE 실행 계약](261125_012_agent-pipeline-backend.md) · [FE 검토 흐름](261125_013_agent-pipeline-frontend.md)
- [ ] 재시작과 업데이트 후 로컬 대화·첨부·결과물이 조회된다. 배포 산출물의 서명·공증과 앱 종료 후 프로세스 정리를 확인한다.

### Windows 설치본 검증

- [ ] Windows 실측에서 자동 시작 토글, 창 닫기·트레이 복귀·명시적 앱 종료, 합성 자료 검사와 로컬 문서 복원, 유휴·피크 메모리를 확인한다. 절전 중 놓친 예약은 복귀 후 사용자 확인을 거쳐 한 번만 실행된다.
- [ ] Windows 배포 시 단일 설치 파일과 `THIRD_PARTY_NOTICES.md`를 GitHub Releases에 제공하는 절차를 확인한다.

## 체크리스트

- [x] 런타임 버전과 설치본 재현 절차를 기록한다.
- [ ] 클린 설치, 오작동 진단과 업데이트 검증 결과를 기록한다.

## 2026-11-25 구현과 검증

**설치본과 배포 검증.** macOS arm64 DMG와 Windows NSIS 빌드를 정의했다. CPython, Node, Next.js standalone, FastAPI, 문서 도구, 고지와 폰트를 포함한다. 배포 워크플로는 수동으로 실행한다.

현재 기기는 macOS Apple Silicon이다. 공개 서명·공증·업로드, 다른 기기에서 업데이트, Windows 8 GB 메모리와 자동 시작은 확인이 남아 있다. [사용 사양](../../../docs/specs/desktop-runtime.md) · [검증 범위](../../../docs/known-limitations.md)

2026-11-25에 서명 전 arm64 설치 패키지를 임시 프로필로 실행했다. macOS 26.5.2, Apple M2 Pro(10코어)·32 GiB에서 채팅 화면과 계정 응답을 확인한 뒤 창을 트레이로 닫았다. 1초 간격 16회(15.06초) 측정한 앱 트리 RSS 중앙값은 **937.3 MiB**, 관측 피크는 **974.2 MiB**(6개 프로세스)였다. 유휴 300 MB 목표를 초과했다. Windows 8 GB 실측과 문서 처리 중 피크 검증은 남아 있다. [재현 명령과 측정 범위](../../../docs/testing.md#desktop-process-tree-memory)

DMG를 읽기 전용으로 마운트한 뒤 그 안의 실행 파일로 `desktop/smoke.cjs`를 실행했다. 새 프로필의 채팅에서 합성 HWP 5와 XLSX를 선택해 B4를 12,000에서 15,000으로 확정했다. 별도 파일 미리보기 창이 다른 앱 API를 읽을 수 없는지 검사했고, 화면 메모리 해제의 취소·허용과 Next.js 포트 종료, 같은 FastAPI로의 재연결을 검증했다. 앱 종료 후 같은 프로필에서 확정본과 텍스트 첨부를 다시 열었다. 두 차례 기동이 통과했다. `hdiutil verify` 통과. 이 로컬 DMG의 크기는 377,630,944바이트, SHA-256은 `cf7505b5682005fff2c1efd9f5be232b3ced092e1fe5733f2c5a6ff2a857c573`이다.

같은 Mac에서 정상 트레이 유휴 중앙값을 재측정한 결과는 933.0 MiB였다. 새 패키지의 **화면 메모리 해제** 메뉴를 확인하면 Node와 렌더러가 종료되고 Python이 남았다. 별도 임시 프로필 15.05초·16회에서 RSS 중앙값 **561.4 MiB**, 관측 피크 **577.3 MiB**(4개 프로세스), 마지막 값 476.0 MiB를 측정했다. 축소 모드도 300 MB 목표를 초과했다.

## 2026-11-27 릴리즈 후보 검증

### 최종 사양

- macOS 패키지 워크플로는 정확히 한 개의 DMG를 찾고 이미지 무결성, arm64 실행 파일, 번들 고지와 제외 대상 파일을 확인한다. 읽기 전용으로 마운트한 앱에서 스모크를 실행한 뒤 `SHA256SUMS`를 설치 후보와 함께 저장한다.
- 채팅 파일 선택기는 입력을 초기화하기 전에 선택한 파일 목록을 복사한다. 여러 파일을 한 번에 선택하고 같은 파일을 다시 선택할 수 있다. 설치본 스모크에서 합성 HWP를 실제 채팅으로 업로드하고 원본을 내려받는 경로를 포함했다.

### 예외 케이스

- 키 없는 채팅 데모는 미리 작성된 Word 예제를 생성한다. 합성 HWP는 업로드와 원본 다운로드를 확인하고, HWP 본문·표를 모델이 요약한 Word 문서는 별도로 검증한다.
- 임시 `Agent Kit` 데이터는 기존 이름과 파일 배치를 재현한다. 버전이 다른 앱으로 실제 업그레이드한 사례와 별도 장비의 클린 설치는 [서명과 공증 수동 작업](../../manual-task/261127_001_macos-release-signing.md)에 남긴다.
- macOS arm64에서 검증했다. Codex 계정으로 실제 스트리밍·후속 질문·취소, 외부 포털 로그인, Windows 8 GB의 자동 시작과 실측은 해당 작업에서 검증한다.

### 결정

- 첫 후보는 패키지 버전 `0.1.0`과 기존 macOS Apple Silicon 배포 범위를 따른다. 로컬과 브라우저 회귀에서 합성 자료를 사용한다. 운영 계정 검증과 공개 배포는 별도 진행한다.
- 설치 후보의 릴리즈 노트에는 키 없는 Word 데모, HWP/HWPX–Excel 근거 검토와 승인 이력, 앱 데이터 위치, 예약에 필요한 ego-lite와 로그인 조건, 현재 서드파티 범위를 싣는다. [문서 예제](../../../docs/specs/document-review.md) · [데스크톱 가이드](../../../docs/specs/desktop-runtime.md) · [현재 제한](../../../docs/known-limitations.md)

### 검증

| 단계 | 명령 또는 재현 방법 | 결과 |
| --- | --- | --- |
| 1. 환경 및 빌드 | Node 24.18.0, npm 11.16.0, uv 0.9.26, macOS 26.5.2 arm64. `uv sync --directory backend --locked --dev --extra image-ocr --extra korean-ner`, `make officecli archify kordoc`, 프런트·데스크톱 `npm ci` | 잠금 파일과 핀 버전으로 의존성을 설치했다. 최초 로컬 arm64 DMG를 생성했다. |
| 2. 문서와 화면 | `make lint`, `UV_NO_SYNC=1 make test`, `npm --prefix desktop test`, `npm --prefix frontend run lint`, `npm --prefix frontend run type-check`, `npm --prefix frontend run test:run`, 임시 SQLite와 Chromium의 `e2e/workbench.spec.ts` | 백엔드 495 통과·7 건너뜀, 데스크톱 12 통과·Windows 전용 1 건너뜀, 프런트 단위 68 통과와 작업대 4 통과. 린트에 기존 경고가 남았다. 첫 DMG의 채팅 업로드 실패를 재현해 파일 목록 초기화 순서를 수정했다. Chromium에서 HWP·HWPX 다중 선택 및 같은 파일 재선택을 확인했다. |
| 3. 보호 실행과 평가 | `POOKA_NATIVE_PRIVACY_TEST=1`로 `tests/test_protected_runtime_native.py tests/test_document_workflow.py`, `python -m evals.document_matrix`, `python -m evals.protected_documents` 및 `--with-ner` | 허용된 Claude Code 2.1.71을 임시 PATH에서 실행해 40 통과, 실제 생성 모델 연결 1 건너뜀. 문서 행렬 HWP/HWPX 10건과 Excel 5건 실패 0건. 정답 PII 12구간 중 기본 11개, 선택형 KoELECTRA 12개를 가렸고 공개 값 8개를 보존했다. |
| 4. 예약과 브라우저 | `UV_NO_SYNC=1 uv run --directory backend pytest -q tests/test_monitoring.py`, 설치한 ego-browser와 루프백 합성 페이지의 `capture_page` | 테스트 8개 통과. 테스트 대역으로 로그인 대기·같은 Space 재개·변경·Excel 초안과 승인을, 실제 브라우저로 선택한 공지 텍스트만 읽는 동작을 확인했다. README에 실린 GIF의 전체 15초 프레임을 오류 없이 디코딩했다. |
| 5. 최종 로컬 후보 | `make officecli kordoc`, `NEXT_TELEMETRY_DISABLED=1 CSC_IDENTITY_AUTO_DISCOVERY=false POOKA_DESKTOP_BUNDLE_ARCHIFY=0 make desktop-package`, macOS 패키지 워크플로의 검증 명령, `shasum -a 256 -c SHA256SUMS` | 잠금 재설치와 Next.js 빌드, arm64 DMG·고지·아키텍처·제외 항목 검증 통과. 읽기 전용 DMG로 2회 기동해 HWP 원본 다운로드, Word 생성·미리보기·다운로드, Excel 승인, 트레이 해제·복귀, 기존 이름의 프로필 재열기와 자식 프로세스 종료를 확인했다. 변경 후 단위 68개 및 작업대 E2E 4개도 재통과했다. |

서명 전 검증 후보 `desktop/dist/pooka-0.1.0-arm64.dmg`는 369,663,964바이트다. 로컬 SHA-256은 `668d757393b9b72bb1ed1eed1d1eba91812e513079d9d3621a320b2c38ab751f`다. 공개 산출물 해시는 서명과 스테이플링 이후 별도로 계산한다.

독립 검토에서 DMG 외에 Windows 산출물도 존재를 직접 검사하도록 반영했다. Windows 실행 검증과 GitHub Actions 실행 결과는 남아 있다.

## 비공개 테스트 배포 이후

Apple Silicon용 [RC 1](../done/261127_003_private-prerelease.md)과 [RC 2](../done/261127_009_private-rc2.md)를 기존 비공개 저장소에 게시했다. RC 2에는 [출고 후 피드백](../done/261127_004_prerelease-feedback.md)에서 선택한 문서 작업 진입과 확정본 일관성 수정을 반영했다. 테스트 경로의 Gatekeeper 평가에서 서명 전 RC 1이 거부된 결과를 기록했다.

macOS GitHub 패키징과 Windows의 별도 앱 스모크·NSIS 아티팩트 생성도 통과했다. Windows 실기기 메모리 검증은 저사양 장비에서 수행한다. [macOS CI](https://github.com/doooss/pooka/actions/runs/45952527232) · [Windows 검증](../done/261127_006_windows-package-regression.md)

1. [서명 작업](../../manual-task/261127_001_macos-release-signing.md)의 Developer ID와 공증 프로필을 사용할 수 있게 되면 [안정판 서명 스크립트](261127_005_macos-signing-pipeline.md)를 실제 서명 호스트에서 검증한다. 별도 Mac에서 설치와 이전 데이터 재열기를 재현한다.
2. 실행 가능한 테스터의 `다운로드 → 첫 실행 → 첫 승인 → 재열기` 결과를 릴리즈 안내의 이슈 양식으로 모은다. 시도 수, 단계와 첫 승인까지 걸린 시간으로 막힌 구간을 확인한다.
3. [웹 예약 작업](261125_010_chat-room-web-monitoring.md)에서 실제 ego-lite로 로그인 만료, 같은 세션 재개와 변경 근거를 한 방의 Excel 승인까지 연결한다. 현재 릴리즈는 검증한 시나리오의 범위를 기록한다.

## 공개 릴리즈 노트 초안

**pooka 0.1.0 · macOS Apple Silicon**

- 앱을 열면 로컬 채팅방에서 API 키 없이 Word 데모를 실행할 수 있습니다. 생성된 문서를 미리 보거나 기기에 내려받을 수 있습니다.
- HWP/HWPX 공지의 문단과 표에서 근거를 고르고 기존 Excel의 셀 변경을 검토할 수 있습니다. 승인하면 새 확정본이 생기고, 이전 버전은 방에서 다시 열거나 복원할 수 있습니다. [합성 자료로 따라 하기](../../../docs/specs/document-review.md)
- 설치된 ego-lite를 연결하면 앱이 실행 중일 때 지정한 웹 페이지를 읽고 변경을 원래 채팅방에 남깁니다. 로그인이나 추가 인증이 필요하면 브라우저에서 직접 완료하고 앱에서 재개합니다. [예약 설정과 로컬 데이터 위치](../../../docs/specs/desktop-runtime.md)
- 첫 릴리즈는 macOS Apple Silicon을 지원하고 OfficeCLI와 kordoc을 포함합니다. 다이어그램 도구는 Archify 번들의 배포 검토 이후 지원 범위를 확정합니다. [지원 조건과 검증 범위](../../../docs/known-limitations.md) · [서드파티 고지](../../../THIRD_PARTY_NOTICES.md)
