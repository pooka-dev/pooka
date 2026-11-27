# POOKA 데스크톱 실행·출고 계획

2026-11-27 KST · **일반 공개 보류** · 기준 커밋 `19b84a0`과 이후 작업 트리의 검증 기록

**첫 출고 대상은 macOS Apple Silicon이다.** 같은 방에서 포털을 예약하고, 놓치거나 로그인이 풀린 회차를 이어서, 한글 근거가 붙은 Excel 변경을 승인하는 흐름을 설치본에서 검증한다. Windows 8 GB 실기기 검증과 Phase 2 한국어 OCR 평가는 macOS 작업과 병행해 준비한다. [프로젝트 로드맵](../../agent-work/roadmap.md) · [Phase 1·2 잔여 작업](../../agent-work/2611-desktop-first/phase-1-2-remaining.md) · [채택한 결정](../../agent-work/roadmap-decisions.md)

## 11월 27일 공개 판단

**PL-002**는 기능별 수용 기준과 그 근거를 담는다. 공개까지의 작업 순서와 에픽별 담당 태스크는 [PL-001 Mac 일반 공개 역산 계획](../001-macos-release/README.md)에 있다.

**합성 자료를 준비한 Mac에서는 지금 시연할 수 있다. 일반 사용자가 직접 설치해 업무 파일을 맡기는 공개는 보류한다.** 개발용 DMG에서 반복 예약의 실제 만기와 재시작 후 실행, HWPX 공지에 근거한 Excel 한 셀의 승인·복원을 확인했다. 같은 날 기록된 Phase 1 목업 검사는 31개, Phase 2는 11개가 통과했다. 공개 판단에는 아래 사용자 결과를 적용한다. 이번 점검에서는 기존 실행 기록과 현재 소스를 대조했다. [설치본 사용자 검증](../reports/phase-1-2-user-check-2026-11-27.html) · [체크리스트 설치본 검증](../reports/desktop-checklist-cycle-2026-11-27.html) · [페이즈별 목업](../reports/phase-mocks-2026-11-27.html)

| 첫 Mac 공개 전 확인할 일 | 현재 사용자가 겪는 일 | 공개를 허용할 결과 |
| --- | --- | --- |
| 1. 새 설치에서 파일 보호 | 기본 프로필에서는 TXT도 한국어 개인정보 탐지기 활성화 안내에서 멈춘다. 파일 화면에는 활성화 조작이 없다. 별도 준비한 실제 탐지기로 형식당 견본 하나를 검사했을 때 TXT·CSV는 복원까지 됐다. Markdown은 가리지 못한 값이 남아, DOCX·XLSX·HWPX는 안전하게 바꿀 수 없는 위치가 있어 사본 생성을 멈췄다. | 새 Mac에서 사용자가 안내만 따라 탐지기를 준비하고 보호·복원을 마친다. 공개할 형식마다 대표 정상 파일을 같은 형식의 보호 사본으로 저장하고 같은 방에서 구조와 값을 복원해야 한다. 독립 한국어 표본과 합격선을 미리 정해 개인정보 유형별 누락·과탐·정상 문서 차단도 함께 판정한다. 허용한 사본과 외부 발신에서 가리기로 한 개인정보 원값이 남은 사례 0건, 차단·취소한 파일의 발신 0건을 확인한다. 원본·다른 방 자료도 실행기의 파일 접근 범위에서 제외한다. [형식별 실측](../../agent-work/2611-desktop-first/evidence/261127-user-check/file-results.json) |
| 2. 내 계정으로 자료 보내기 | 11월 26일 실제 Claude·Codex 계정의 일반 채팅 각 6턴에서 CLI 입력에 시험 원값 4종이 남은 사례는 0건이었다. 11턴을 복원·저장했고 Claude의 표 변환 1턴은 치환자가 변형돼 저장을 차단했다. 두 모델 모두 전화번호를 사람 이름처럼 쓴 사례가 있다. [실계정 결과](../../agent-work/2611-desktop-first/progress/261126_021_cli-pii-roundtrip-e2e.md) | 배포 후보와 실계정에서 최초 입력, 긴 붙여넣기, 지원하는 후속 입력·질문 답변과 중지를 재현한다. 승인한 구간만 한 번 보내고 한 번 저장한다. 이름·전화번호의 의미와 표 변환 결과를 확인하고, 세션 재열기에 추가 실행 0건, 완료 전 중지에 완료 턴 0건을 확인한다. 같은 실행의 후속 입력은 현재 Mac용 Claude Code 2.1.332에서 합성 모델로 확인했고 Codex에는 열려 있지 않다. [실계정 검증표](../../agent-work/manual-task/261126_012_native-cli-round-trip.md) |
| 3. 자리를 비운 뒤 같은 업무 이어가기 | 앱을 끈 뒤 실제 1분 만기를 놓친 경우와 트레이 실행은 확인했다. 세 주를 놓친 실험은 임시 프로필의 예정 시각을 조정했다. 실제 Mac의 물리 절전과 실제 포털의 로그인 만료 후 재개 기록은 아직 없다. | 물리 절전 중 놓친 회차는 복귀 후 선택 전 실행 0건, 한 번 승인하면 원래 방에 결과 1건이어야 한다. 보류·건너뛰기·실패는 재시작 후에도 상태나 중단 이유를 보여 준다. 첫 출고 계획의 포털에서는 같은 브라우저 공간에서 로그인 후 같은 회차를 이어가고, 무변경이면 외부 요약 0건, 변경이면 한 번 게시한다. [예약 실측](../../agent-work/2611-desktop-first/desktop-checklist-cycle-2026-11-27.md) · [포털 잔여 작업](../../agent-work/2611-desktop-first/phase-1-2-remaining.md) |
| 4. 배포 후보를 설치하고 결과 보존하기 | 개발용 arm64 DMG에서 사용자가 HWPX를 보고 Excel 시트·셀과 새 금액을 직접 입력했다. B4의 12,000 → 15,000 변경을 승인하고 승인본 다운로드와 이전 판 복원을 확인했다. 공개 서명·공증과 기존 프로필 업데이트는 검증 대기다. | 커밋·해시·최소 macOS 버전을 고정한 동일 후보로 서명·공증, 새 Mac의 기본 보안 설정에서 설치·첫 입력, 한국어 입력기·키보드·VoiceOver로 승인과 복구를 확인한다. 업데이트 및 중단 후 대화·예약·문서·가명 복원 정보를 보존한다. 첫 입력 시간·트레이 유휴·문서 처리 피크를 측정하고, kordoc 고지에서 참조한 누락 파일의 동봉 방식을 확정한다. [Mac 출고 작업](../../agent-work/2611-desktop-first/progress/261125_004_macos-desktop-release.md) · [번들 고지](../../agent-work/2611-desktop-first/progress/261126_003_bundled-skill-packaging.md) |

**첫 공개 범위.** TXT·Markdown·CSV·DOCX·XLSX·HWPX 여섯 형식의 보호·복원을 Mac 일반 공개 조건으로 확정했다. 단일 XLSX의 검토 사본 한 번 수락과 예약 회차의 유효 공지 자동 준비도 같은 후보에서 검증한다. 앱은 공지가 불명확할 때 사용자에게 이번 공지를 묻는다. [채택 결정](../../agent-work/roadmap-decisions.md#mac-첫-공개-결정) 놓친 예약은 앱 재실행 시 **예약** 화면에서 시작 여부를 고르고 결과는 원래 방에서 본다. 랜딩 저장소의 FAQ에는 채팅방에서 실행한다고 적혀 있어 공개 전 맞춰야 한다. 현재 Mac 출고 태스크에는 실제 HWP/HWPX의 본문·표로 Word를 생성해 미리보고 내려받기, CLI·ego-lite가 없어도 로컬 문서 작업하기, 설치된 Codex로 채팅하기도 포함된다. 일반 공개 전에 같은 설치본에서 이 기준을 통과해야 한다. 단발 알림과 모든 방의 하루 일정표는 제공 범위를 명시한다. [현재 기획과 앱 대조](../../agent-work/2611-desktop-first/desktop-checklist-cycle-2026-11-27.md)

**다음 공개 대상.** 한국어 이미지 보호를 내걸려면 별도 한국어 공지에서 금액을 잘못 읽고 이름을 놓쳐 차단한 사례부터 다시 확인한다. 독립 표본의 민감 글자 재현율 99% 이상, 가린 값의 픽셀·메타데이터 잔여 0건을 검증하고 CPU 한 장 2초 목표를 실측한다. Windows는 8 GB 실기기에서 NSIS 설치·업데이트, 절전·복구, 트레이 유휴 300 MB 이하와 문서·보호 처리 피크 700 MB 이하 목표를 별도 평가한다. [이미지 출고 기준](../file-pseudonymization/README.md#phase-2-이미지-검증-f4) · [Windows 출고 작업](../../agent-work/2611-desktop-first/pending/261126_005_windows-desktop-release.md)

**작업 순서.** 첫 조치는 새 Mac에서 TXT 한 건을 보호하고 복원할 때까지의 막힘을 없애는 것이다. 그동안 서명 준비와 계정·포털 시험 환경을 마련한다. 이어서 공개할 형식의 독립 표본을 통과시킨 뒤, 같은 배포 후보와 시험 계정으로 포털 예약부터 한글 근거 확인, Excel 변경 전후 비교, 승인·재열기까지 한 번에 마친다. 설치·업데이트·복구 결과와 함께 판정을 갱신한다. [v1 체크포인트](../../agent-work/2611-desktop-first/v1-checkpoints.md)

## 출발점

- **제품 검증.** 서명 전 arm64 번들의 임시 프로필에서 두 번 기동해 트레이 복귀, 파일과 승인본 재열기, 놓친 예약 확인 후 한 건 실행을 검증했다. 실제 포털 로그인 인계, 배포 후보에서의 구독 계정 왕복, 서명·공증 설치본과 Windows 실기기 결과는 각 출고 태스크에서 추가한다. [모듈 E2E 보고서](../../agent-work/2611-desktop-first/phase-1-2-e2e-report.md)
- **성능 검증.** Apple M2 Pro에서 합성 워크로드 10종의 구현·후보 16개가 정답을 통과했다. 그 결과는 모듈 단위 시간 기준으로 쓴다. 앱 첫 입력까지의 시간, 트레이 유휴, 문서 처리 피크와 설치 용량은 같은 시나리오의 설치본에서 측정한다. [모듈 실측](../module-benchmarks/results/2026-11-27-macos-arm64.md) · [앱 프로세스 측정법](../../docs/testing.md#desktop-process-tree-memory)

## Phase 1 실행 순서

1. **검증 준비.** 동일한 합성 HWP/HWPX·XLSX 파일, 포털 테스트 방, 빈 앱 프로필과 이전 버전 프로필을 준비한다. 포털·CLI 테스트 계정과 macOS 서명·공증 환경, Windows 실기기 준비는 기능 개발과 병행한다. 케이스마다 OS·아키텍처·앱 빌드와 실행기 버전을 고정한다. 설치본 회귀에는 기존 notice.hwp·notice.hwpx·master.xlsx 합성 견본을 재사용한다. 실계정 로그인은 수동 태스크로 기록한다. [합성 견본](../../backend/tests/fixtures/documents/) · [실계정 준비](../../agent-work/manual-task/261126_012_native-cli-round-trip.md)
2. **기능별 병렬 작업.** 아래 작업을 기존 태스크에서 이어간다. 화면과 백엔드가 함께 바뀌는 경우 상태·결과 참조·오류를 먼저 맞추고, 같은 입력으로 API와 화면을 대조한다.
3. **macOS 통합과 출고 검증.** 서명 전 번들의 회귀를 재현한 뒤 서명·공증한 동일 배포 후보에서 클린 설치, 이전 버전 업데이트, 대표 업무와 장애 복구를 확인한다.
4. **Windows 실측과 공개 범위 확정.** 같은 지원 흐름을 NSIS 설치본에서 확인하고 자원 사용과 지원 제약을 기록한다. Windows의 패키지·경량 경로 준비는 2번과 병행하고 공개 순서는 macOS 다음으로 둔다.

| 병렬 작업 | 데스크톱에서 연결할 것 | 모듈 확인 기준 |
| --- | --- | --- |
| 예약 등록·복구 | 채팅의 예약 제안과 방 작업의 예약을 같은 규칙으로 연결한다. 대화형 체크리스트와 지시가 있는 방 자료 검토·요약, XLSX 초안의 상태와 결과를 원래 방에 표시한다. | 중복 확인에도 등록 한 건. 재시작·절전 복귀 시 확인 전 실행 0회, 확인한 묶음은 한 번 실행. 결과·마지막 단계·중단 사유를 재기동 후에도 연다. [등록](../../agent-work/2611-desktop-first/progress/261127_013_schedule-task-registration.md) · [회차](../../agent-work/2611-desktop-first/progress/261127_012_schedule-worker-assembly.md) · [예약 화면](../../agent-work/2611-desktop-first/progress/261125_023_zero-ui-workspace.md) |
| 웹 수집·로그인 | 로그인 대기에서 사용자에게 같은 ego-lite Space를 열고, 로그인 뒤 기존 회차를 재개한다. 원래 방에서 변경 근거와 조회 가능한 방문 화면을 연다. | 첫 기준·무변경·읽기 범위 불일치의 외부 요약 0회. 정상 변경은 한 건 게시. 출처·계정 변경 시 새 기준을 요구하고 이전 기준의 요약 발신은 0회다. 당일 동의는 웹 변경 요약의 목적지·범위에 적용한다. 인증 화면·범위 이탈·가림 실패를 제외하고, 허용한 가림 화면은 원래 회차의 로컬 근거에서만 연다. 7일 보관·만료·삭제를 확인한다. [브라우저](../../agent-work/2611-desktop-first/progress/261125_005_desktop-browser.md) · [웹 모니터링](../../agent-work/2611-desktop-first/progress/261125_010_chat-room-web-monitoring.md) · [동의와 증거](../../agent-work/2611-desktop-first/progress/261126_020_daily-summary-consent.md) |
| 문서·파일 보호 | 근거와 보호 범위 확인, 가명 사본·복원, 변경 전후 검토·확정·이전 판 열기를 같은 방에서 연결한다. 파일 작업은 해당 방의 가명 작업 폴더에 둔다. | MD·TXT·CSV·DOCX·XLSX·HWPX에서 가림·재검사·복원을 확인한다. 독립 견본에서 형식·PII 유형별 누락과 과탐을 기록한다. 승인 전 확정본과 원본·수식·병합을 보존한다. 원본·타 방·링크 우회 접근과 만료·범위 변경·파일 손상에서 발신과 확정 효과를 대조한다. [파일 사본](../../agent-work/2611-desktop-first/progress/261126_023_file-pseudonymization.md) · [보호 문서 조립](../../agent-work/2611-desktop-first/progress/261127_007_protected-workflow-integration.md) · [확정](../../agent-work/2611-desktop-first/progress/261127_006_document-publication-stage.md) |
| CLI 입력·작업 공간 | Claude Code 최초·중간 입력과 질문 카드, 자유 답변 미리보기, 긴 입력의 확인 구간 한 개 전송, 중단과 현재 방 저장을 연결한다. Codex의 실행 중 입력은 검증한 조합부터 연다. | 초기·중간 발신의 원문 노출 0건과 취소·늦은 응답의 중복 저장 0건을 확인한다. CLI 미설치·로그인 필요 상태에 준비 안내와 로컬 문서 검토를 제공한다. 키보드·한국어 입력기·보조기기로 복구 화면과 답변 카드를 확인한다. [채팅 입력](../../agent-work/2611-desktop-first/progress/261126_022_agent-chat-basics.md) · [실행기](../../agent-work/2611-desktop-first/progress/261127_009_local-runtime-stage-integration.md) · [실계정 재현](../../agent-work/manual-task/261126_012_native-cli-round-trip.md) · [디자인 시스템](../design-system/README.md) |
| 앱 실행·저장·설치 | Electron에서 창 닫기·트레이·화면 메모리 해제·재열기·명시적 종료를 묶어 검증한다. 잠금 파일 기반 빌드, SQLite 이관·용량 한도·재열기, 번들 도구와 고지를 함께 확인한다. | 화면 메모리 해제 뒤 예약 워커와 같은 프로필이 유지된다. 명시적 종료 후 앱이 시작한 자식 프로세스와 루프백 서버가 정리된다. 디스크 부족·저장 경합에서도 기존 원본과 확정본을 열 수 있다. [macOS 설치](../../agent-work/2611-desktop-first/progress/261125_004_macos-desktop-release.md) · [저장](../../agent-work/2611-desktop-first/progress/261125_002_sqlite-desktop-storage.md) · [번들 스킬과 도구](../../agent-work/2611-desktop-first/progress/261126_003_bundled-skill-packaging.md) |

백엔드 단계 교체 검증도 병행한다. 깨끗한 환경에 wheel을 설치해 제품 경로의 단계 하나씩을 바꿔 결과와 부작용을 대조한다. 문서 확정·개인정보의 전용 평가 HTTP는 해당 모듈 태스크에서 검증하고, 데스크톱 통합에서는 제품 경로를 재현한다. [단계별 작업표](../../agent-work/2611-desktop-first/progress/261125_025_agent-stage-apis.md#백엔드-모듈별-실행-태스크)

## 설치본에서 끝까지 확인할 업무

1. 빈 프로필로 앱을 열고 같은 방에 합성 HWP/HWPX와 기준 XLSX를 붙인다. 채팅의 주기 요청을 POOKA 예약으로 확정한다. 후속 테스트에서는 트레이로 숨긴 상태, 화면 메모리를 해제한 상태, 명시적으로 종료한 상태를 각각 재현한다.
2. 트레이에서 앱이 실행 중이고 기기가 깨어 있을 때는 예정된 회차가 한 번 처리되는지 확인한다. 종료·실제 절전 중 예정 시각을 넘기면 다시 열거나 복귀해 **예약**에서 시작 여부를 확인한다. 종료 후 놓친 회차의 첫 작업 화면은 예약이다. 보류·건너뛰기와 실행 확인을 나눠 검증하고, 선택한 회차만 한 번 처리되는지 원래 방에서 확인한다.
3. 포털이 로그인 대기에서 멈추면 같은 Space로 복귀한다. 첫 수집은 기준을 저장하고, 같은 범위에서 새 공지가 생겼을 때 원래 방에서 변경 근거를 연다. 중단되면 마지막 단계·사유와 재개 가능 여부를 확인한다.
4. 웹과 한글 근거를 기준으로 XLSX 변경을 검토한다. 보호된 미리보기와 실전송 본문을 합성 자료로 대조한다. 각 회차의 사용자 승인까지 기존 확정본을 유지하고, 승인 뒤 새 버전과 상세 변경 내역을 확인한다. 원래 방에서 요약과 상세 변경 내역 링크를 연다. 다음 회차에서 현재 확정본을 기준으로 사용하고 이전 판도 복원한다.
5. 별도 방에서 긴 붙여넣기, 같은 실행의 추가 입력·질문 응답, 중단과 로컬 저장을 확인한다. 앱 업데이트·재기동 뒤 권한 있는 방에서 원본·결과를 다시 연다. 키보드, 최소 창 크기, 한국어 입력기와 VoiceOver 또는 NVDA로 주요 결정을 재현한다.

제품 기본 회귀는 E2E-01~08로 추적한다. 실제 네이티브 CLI의 보호 문서와 일반 채팅을 구분해 기록한다. 이전 증거의 보호 문서용 Claude Code 2.1.71과 같은 실행 입력을 확인한 2.1.332는 각각 격리한 합성 루프백 결과다. 출시 조합의 테스트 계정에서 시작·첫 응답·추가 입력·중단·저장을 다시 확인한다. [제품 E2E 기준](../../agent-work/2611-desktop-first/agent-pipeline-tdd.md#제품-e2e와-설치본-검증) · [보호 실행 사양](../../docs/specs/protected-runtime.md) · [E2E 증거](../../agent-work/2611-desktop-first/phase-1-2-e2e-report.md)

## 설치와 성능 기준

| 대상 | 설치 검증 | 자원과 재현 증거 |
| --- | --- | --- |
| **macOS arm64** | 잠금 파일로 DMG를 빌드한다. Developer ID 서명·공증한 설치본을 클린 환경에서 열고, 샘플 데이터가 있는 이전 설치에서 업데이트한다. 업데이트 중단·실패 때 직전 파일과 프로필이 보존되는지 확인한다. 실제 산출물에서 OfficeCLI·kordoc·Archify 실행과 서드파티 고지를 확인한다. kordoc의 NOTICE에 연결된 누락 라이선스 파일도 [번들 태스크](../../agent-work/2611-desktop-first/progress/261126_003_bundled-skill-packaging.md)에서 확인한다. | 첫 입력 준비, 트레이 유휴, 화면 메모리 해제, 재열기와 문서 승인까지 측정한다. 기존 M2 Pro 32 GiB에서 트레이 RSS 중앙값은 933.0~937.3 MiB, 화면 해제 후 561.4 MiB였다. 새 배포 후보에서 동일 시나리오를 재측정한다. [macOS 태스크](../../agent-work/2611-desktop-first/progress/261125_004_macos-desktop-release.md) · [기존 실측](../../docs/known-limitations.md) |
| **Windows 8 GB·외장 GPU 없음** | NSIS 설치·업데이트 후 설치된 실행 파일에서 대표 업무를 재현한다. 자동 시작, 절전·트레이·워크벤치 복귀, 명시적 종료와 CIM 프로세스 트리를 확인한다. 경량 PII 경로로 로컬 검사 후 사용자가 승인한 앱 관리 또는 사내 실행 경로에서 보호 문서를 검증한다. 같은 실행에 입력을 추가하는 CLI 조합은 Windows에서 별도로 적격 검증하고, 미지원 상태에서도 초안을 유지하고 지원 안내를 표시하는지 확인한다. 단일 설치 파일과 THIRD_PARTY_NOTICES.md를 GitHub Releases에 올릴 수 있는 산출물로 검증한다. | 전체 앱 트레이 유휴 **300 MB 이하**, 문서·PII 처리 피크 **700 MB 이하**를 목표로 측정한다. FastAPI+NER 동시 피크 350 MB 이하, 추출물 CPU 150 ms 미만, 추가 설치 약 50 MB는 하위 경로 목표다. 목표 미달 시 관측값과 운영 제약을 남겨 공개 범위를 정한다. [Windows 설치](../../agent-work/2611-desktop-first/pending/261126_005_windows-desktop-release.md) · [경량 PII](../../agent-work/2611-desktop-first/pending/261126_004_windows-light-pii-gateway.md) |

- 고정된 네이티브 도구를 준비한 뒤 `make desktop-package`, `npm --prefix desktop test`, `npm --prefix desktop run test:smoke`를 실행한다. CI에서는 수동 패키지 워크플로를 실행한다. 현재 워크플로는 서명 전 패키지와 자동 스모크를 기준으로 쓴다. 공개 배포 후보의 OS별 서명 정책과 설치 검증은 별도로 추적한다. 실제 DMG·NSIS 검증에서는 `POOKA_SMOKE_EXECUTABLE`을 그 설치본의 실행 파일로 지정한다. 빈 프로필과 업데이트, 계정 왕복, 물리 절전 결과를 각각 기록한다. [패키지 워크플로](../../.github/workflows/desktop-package.yml) · [스모크 설정](../../desktop/smoke.cjs)
- 앱 전체 프로세스 트리를 같은 시각에 표본화한다. 첫 기동 15초·1초 간격, 트레이 유휴 60초·1초 간격, 업무 60초·0.5초 간격은 기존 재현 명령의 출발점이다. 업무 표본은 실행 시작 전부터 승인까지 수집한다. 앱이 시작한 외부 도구와 별도로 열린 브라우저·모델 서버의 사용량을 구분하고, macOS RSS와 Windows Working Set은 각각의 OS 내 기준으로 비교한다. [메모리 재현 명령](../../docs/testing.md#desktop-process-tree-memory)
- 모듈 후보는 같은 정답과 측정 범위에서 p50·p95를 먼저 비교한다. 후보 채택 여부는 대표 업무의 지연, 가림 정확도, 형식 보존, 설치 용량과 재시작 동작으로 결정한다. 현재 Electron 구조에서 먼저 설치본 기준을 얻고, Tauri·Wails는 같은 사이드카와 업무로 별도 검증할 후보로 둔다. [모듈 비교 방법](../module-benchmarks/README.md)

## Phase 2 데스크톱 계획

| 순서 | 작업 | 확인할 결과 |
| --- | --- | --- |
| 1 | 한국어 인식 모델과 독립 견본을 고정한다. 현재 RapidOCR 번들의 기본 인식 설정 `ch`를 기준으로, 고정 한국어 RapidOCR와 Tesseract `kor`를 비교한다. | 인쇄체·스크린샷·표·작은 글씨의 민감 글자 재현율과 유형별 누락·과탐을 남긴다. F4의 민감 글자 재현율 99% 목표와 값 단위 완전 가림을 각각 확인한다. [OCR 후보](../module-benchmarks/document-candidates.md#phase-2-ocr비문자-영역) |
| 2 | 단일 이미지에서 확인한 영구 가림을 지원할 삽입 이미지·스캔 묶음으로 확장한다. 원본 보기, 보호 사본 미리보기, 추가 가림, 결과 상태·취소를 POOKA 디자인 시스템에 맞춰 연결한다. | 픽셀·문서 관계·썸네일·메타데이터의 원래 값 잔여 0건과 재검사를 확인한다. AI에는 확인된 가림값의 치환자를 보낸다. 불확실하거나 검사에 실패한 결과는 발신을 보류한다. |
| 3 | 설치본에서 CPU로 화면 캡처 한 장과 100쪽 묶음을 측정한다. 쪽 단위 진행·취소, 재기동 후 임시 자료 정리와 오프라인 모델 가용성도 검증한다. | 한 장 2초 목표와 100쪽 진행·취소, 피크 메모리, 패키지 증가량을 기록한다. 실패·취소·크래시에서 검사 전 파일과 부분 결과의 외부 발신 0건을 확인한다. OCR 모델·코덱·도구의 고지와 플랫폼별 배포 범위를 확인한다. [이미지 작업](../../agent-work/2611-desktop-first/progress/261127_015_image-prompt-masking.md) · [F4 수용 기준](../file-pseudonymization/README.md#phase-2-이미지-검증-f4) |

Phase 2의 후보 평가와 합성 견본 제작은 Phase 1과 병행한다. 제품 발신은 해당 형식·OS 조합의 F4 검증과 Phase 1의 권한·로컬 보호·승인 경계를 함께 통과한 뒤 연다. [Phase 2 결정](../../agent-work/roadmap-decisions.md#phase-2--이미지-보호-결정)

## 출고 전에 확정할 범위

- **OS와 배포.** 최소 OS 버전·아키텍처·배포 채널, Windows 서명 시점, 같은 실행의 CLI 입력 지원 범위, 300/700 MB 목표 미달 시 첫 공개 범위를 정한다. 업데이트 실패 시 복구 절차와 제거 후 프로필 보존·삭제 동작을 정하고 OS별로 시험한다. 기존 Windows 태스크는 서명을 후속으로 두고 있다. [OS-01~05](../../agent-work/roadmap-decisions.md#macoswindows와-설치본)
- **첫 업무 범위.** 가린 방문 화면을 첫 설치본의 필수 기능으로 둘지 정한다. 실제 HWP/HWPX에서 Word 생성·미리보기·다운로드와 단일 XLSX 수락, 새 공지 자동 준비는 Mac 출고 범위에 채택했다. 보호 근거를 인용하는 별도 보고서의 DOCX 생성은 별도 작업에서 추적한다. 독립 한국어 품질 표본의 구성과 합격선은 해당 작업에서 결정한다. [결정 검토](../../agent-work/roadmap-decisions.md) · [보호 DOCX 작업](../../agent-work/2611-desktop-first/pending/261126_002_protected-docx-output.md)
- **이미지 공개 범위.** 첫 지원 컨테이너, 손글씨·도장·얼굴·서명의 처리와, 독립 품질을 충족하지 못한 영역의 기본 행동을 정한다. [Phase 2 결정](../../agent-work/roadmap-decisions.md#phase-2--이미지-보호-결정)

## 진행 기록

2026-11-27 [데스크톱 기획 점검과 반복 체크리스트](../reports/desktop-checklist-cycle-2026-11-27.html)에서 S18의 등록·게시·회차별 확인과 다음 구현이 필요한 화면을 추적한다.

| 체크포인트 | 초기 상태 | 결과를 기록할 곳 |
| --- | --- | --- |
| arm64 번들 기준선 | 서명 전 스모크 확인 | [모듈 E2E](../../agent-work/2611-desktop-first/phase-1-2-e2e-report.md) |
| Phase 1 기능과 macOS 배포 후보 | 일반 채팅 실계정 검증 기록 있음. 배포 후보의 계정·서명·공증·업데이트 검증 대기 | [v1 체크포인트](../../agent-work/2611-desktop-first/v1-checkpoints.md) · [macOS](../../agent-work/2611-desktop-first/progress/261125_004_macos-desktop-release.md) |
| Windows 동일 업무와 자원 실측 | 계획, Windows 8 GB 실기기 검증 대기 | [Windows](../../agent-work/2611-desktop-first/pending/261126_005_windows-desktop-release.md) |
| Phase 2 한국어·삽입 이미지·다중 페이지 | 단일 합성 이미지 확인, 확장 검증 대기 | [이미지 연구 기록](../file-pseudonymization/f4-image-research.md) · [이미지 작업](../../agent-work/2611-desktop-first/progress/261127_015_image-prompt-masking.md) |

각 작업을 마칠 때 기존 태스크에 검증 날짜(KST), 빌드·OS·실행기/모델, 명령과 판정, 산출물 경로, 남은 조건을 기록한다. 마일스톤의 수용 기준이 바뀌면 [v1 체크포인트](../../agent-work/2611-desktop-first/v1-checkpoints.md)와 [로드맵](../../agent-work/roadmap.md)을 함께 갱신한다.
