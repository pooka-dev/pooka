# POOKA Electron 안정화와 VeilKit 파일 복원 계획

- 기준일 2026-11-30
- 기준 코드 POOKA `develop`의 `fb8121c`
- 상태 구현 완료. macOS 로컬 설치본 검증을 마쳤으며 Windows 실기기 검증이 남아 있다.

사용자는 Electron 앱에서 응답을 받는 동안 하단 채팅 입력창에 내용을 덧붙인다. 긴 대화에서도 메시지 목록 안에서 스크롤하고, 같은 방의 문서 작업대에서 가명 사본을 만들어 저장한 뒤 앱을 다시 열어 원래 값을 복원한다.

## 1. 실행 중 추가 입력을 채팅 입력창에 통합

현재 `CliFollowup`이 별도 **Add input to execution** 입력란과 초안을 갖고 있고, 주 입력창은 실행 중 비활성화된다. `CliFollowup`의 실행별 발신과 초안 처리 상태를 주 입력창으로 옮긴다. [현재 입력 코드](../../frontend/src/components/workbench/cli-followup.tsx) · [채팅 스레드](../../frontend/src/components/workbench/cli-thread.tsx) · [CLI 계약](../specs/protected-runtime.md#채팅방의-실행기)

| 상태 | 하단 입력창에서 할 수 있는 일 |
| --- | --- |
| 진행 중인 실행 없음 | 기존 방식으로 새 메시지를 작성하고 보낸다. |
| 현재 실행이 추가 입력을 지원하고 수신 가능한 상태 | 같은 입력창에서 작성한다. **추가 입력 보내기**가 현재 실행 ID의 `/input`으로 보낸다. **실행 중지**도 같은 자리에서 계속 사용할 수 있다. |
| 추가 입력 미지원, 질문 응답 대기, 중지 또는 답변 저장 중 | 작성한 내용을 보존하고 발신 버튼을 잠근다. 질문은 기존 카드에서 답한다. 실행이 끝나면 다음 메시지로 보낼 수 있다. |
| 전송 거절, 연결 오류 또는 작성 중 실행 종료 | 초안과 오류 상태를 입력창에서 확인한다. 전달 여부가 불명확하면 다시 보내기 전에 이전 실행의 전달 상태를 확인할 수 있게 한다. |

- Doctor가 보고한 지원 여부와 현재 실행 상태로 발신 대상을 정한다. 클릭과 키보드에서 같은 규칙을 쓰고, 한국어 IME 조합 중 Enter와 줄바꿈을 확인한다. 실행이 끝나도 같은 입력 요소와 포커스를 유지한다.
- 현재 마스킹, 실행별 재시도 ID, 가명 수신 확인, 길이 제한과 **보낼 범위 확인**을 유지한다. 검토한 초안이나 대상 실행이 바뀌면 다시 확인한다. 수신 확인 전에는 초안을 유지하고, 확인 뒤에는 보낸 구간만 정리해 미전송 구간과 요청 도중 새로 쓴 내용을 보존한다. 예약으로 인식한 입력은 기존 앱 내 제안으로 연결한다.
- **수용 기준**은 실행 전후에 채팅 입력창이 하나이며, 지원 실행에서 추가 입력이 같은 실행의 대기열에 한 번 들어가 합성 CLI에서 한 번 소비되는 것이다. 질문 대기, 실행 종료와 발신 경합, 중복 클릭, 긴 입력의 부분 전송, 예약 제안 취소를 확인한다. 미지원 실행 중에 쓴 초안은 사용자가 발신을 선택할 때 전송된다. [채팅 테스트](../../frontend/src/components/workbench/cli-thread.test.tsx) · [예약 제안 테스트](../../frontend/src/components/workbench/schedule-proposal.test.tsx)

## 2. 앱 바깥 스크롤 제거

설치본에서 재현할 때 창 크기, UI 배율, 스크롤바 표시 설정, 열린 패널과 모달을 기록한다. `document.scrollingElement`의 높이·폭과 `scrollTop`·`scrollLeft`를 보면서 `DashboardFrame`, 채팅 열, 입력창 래퍼, 포털의 크기 제약을 확인한다. 어느 요소가 화면 밖으로 커지는지부터 확정한다. [대시보드 프레임](../../frontend/src/components/layout/dashboard-frame.tsx) · [채팅 레이아웃](../../frontend/src/components/chat/conversation-layout.module.css)

- `DashboardFrame` 안에서 화면 높이와 폭을 제한한다. 방 목록, 대화 본문, 문서 패널과 모달은 각각 내용이 넘칠 때 내부에서 스크롤한다. 하단 입력창을 화면 안에 두고, 긴 입력은 입력란 자체에서 스크롤한다. 공용 HTML 스크롤 설정의 영향은 웹 페이지까지 확인한다.
- **수용 기준**은 작은 창과 최대 배율에서도 앱 루트에 가로·세로 스크롤 범위가 생기지 않고, 휠·트랙패드·PageDown으로 해당 영역의 내용 끝에 도달하는 것이다. 긴 파일명, 긴 대화, 여러 줄 입력, 패널 열기와 닫기, 창 크기 변경을 확인한다. **최신 메시지로 이동**과 모달을 닫은 뒤의 포커스 복귀도 확인한다. [스크롤 회귀 테스트](../../frontend/e2e/design-system.spec.ts) · [화면 사양](../specs/desktop-runtime.md#화면-구성과-키보드)

## 3. 데스크톱 셸을 Electron으로 통일

macOS의 병행 경로는 Swift AppKit과 시스템 `WKWebView` 후보로 구현돼 있다. 앱 실행·패키징·인수 경로를 기존 Electron으로 통일한다. Electron 창·트레이·서버·예약의 동작을 확인하고, WebKit 후보의 전용 빌드 타깃, 소스, 검증과 후보 전용 세션·스테이징 분기를 제거한다. 공용 루프백 인증, 서버·예약, 사용자 설정과 브라우저 호환성 테스트는 각 호출처로 확인한다. [후보 ADR](../adr/0010-macos-system-webkit.md) · [스테이징](../../desktop/stage.cjs) · [웹 서버](../../desktop/web.cjs) · [Python 사이드카](../../desktop/sidecar.py)

- WebKit 후보는 별도 프로필을 사용한다. 정리 전에 이전이 필요한 후보 데이터가 있는지 확인한다. 필요한 경우 원래 프로필의 백업과 내보내기 범위를 먼저 정한다. Electron에서 이미 작성한 채팅·첨부·설정·복원 금고는 기존 앱 프로필로 다시 열어 확인한다. [후보 프로필 안내](../adr/0010-macos-system-webkit.md#2026-11-30-후보-종료)
- **수용 기준**은 macOS arm64 DMG와 Windows x64 NSIS가 각각 Electron 경로로 빌드되고, 첫 실행·기존 프로필 재열기·창 닫기·트레이 복귀·화면 메모리 해제·예약 처리·종료가 동작하는 것이다. 같은 장비와 합성 업무로 Electron 변경 전후의 콜드 스타트, 유휴, 화면 해제, 문서 처리 피크를 기록한다. 후보 종료 결정과 측정 범위를 ADR에 남긴다. [설치·업데이트 절차](../desktop-release.md) · [메모리 측정](../testing.md#desktop-process-tree-memory)

## 4. VeilKit OSS 0.1.1로 파일 가명 처리와 복원 연결

도입 기준은 VeilKit OSS 안정판 `v0.1.1`의 커밋 `806320c66a3bb8ad29d1ec5d0e52d99fc180e1fe`다. 작업 전 POOKA 설치본은 `0.1.0`의 정형 탐지와 키셋 암호화를 사용하며, 파일의 `mask`·`verify`·`restore`는 POOKA 파이프라인이 수행한다. `0.1.1`에는 텍스트와 형식별 공개 `veil`·`unveil` API가 있다. 확인 시점에 GitHub 릴리스 첨부 wheel이 없어 태그 소스로 빌드하는 경로를 기준으로 잡는다. [VeilKit v0.1.1 릴리스](https://github.com/pooka-dev/veilkit-oss/releases/tag/v0.1.1) · [upstream API](https://github.com/pooka-dev/veilkit-oss/blob/806320c66a3bb8ad29d1ec5d0e52d99fc180e1fe/README.md) · [현재 번들 잠금](../../desktop/veilkit-lock.json)

1. Electron 설치본과 소스 실행에서 같은 합성 TXT·DOCX·XLSX·HWPX로 실패를 재현한다. 파일 선택 → 가명 사본 생성 → 저장 → 사본 검사 → 앱 재시작 → 같은 방에서 복원 → 복원본 다운로드 순서로 확인한다. `FILE_NER_REQUIRED`와 형식 차단, 키셋 조회, 응답·다운로드 오류를 구분해 실패 지점을 기록한다. 현재 E2E는 탐지기 미설치 거절과 생성 성공을 모두 허용하므로 설치본에서 전체 성공 경로를 따로 검증한다. 일반 채팅의 발신 마스킹·응답 복원도 합성 CLI로 확인해 어느 경로에서 실패하는지 구분한다. [현재 E2E](../../frontend/e2e/workbench.spec.ts) · [재인수 절차](../desktop-office-reacceptance.md) · [채팅 마스킹 사양](../specs/protected-runtime.md#마스킹과-전송-전-확인)
2. 태그에 고정한 VeilKit 소스에서 필요한 wheel을 빌드한다. MD·TXT·CSV·DOCX·XLSX·HWPX 각각에 필요한 공개 API와 Python 의존성, macOS arm64·Windows x64 네이티브 wheel 필요 여부를 확인한다. 플랫폼별 해시와 라이선스를 번들에 기록하고, 실제 설치본이 고정한 패키지를 가져오는지 확인한다. 형식과 앱 기능은 현재 지원 목록을 기준으로 검증한다. [현재 스테이징](../../desktop/stage-veilkit.cjs) · [번들 검사](../../desktop/verify_bundle.py)
3. POOKA 파일 서비스에서 검증한 형식별 `veil`·`unveil`을 호출하도록 연결한다. 편집한 사본을 되돌릴 수 있는 `token_mode="key"`를 기준으로 한다. `unveil`에는 `keyset_id`를 따로 넘겨야 하므로 편집·재저장한 사본을 다시 선택했을 때 방과 사본에 맞는 키셋을 식별하는 규칙을 형식별로 검증한다. VeilKit의 `keyset_id`와 값을 POOKA의 방별 암호화 SQLite 트랜잭션에 연결하고, 기존 POOKA 토큰과 새 VeilKit 토큰을 구분해 예전 Fernet·VeilKit AES 금고도 계속 읽는다. 방 사전·탐지 프로필·파일 구조 및 크기 검사·잔여 원문 검증을 형식별로 대조하고, 기존 보호 조건을 충족한 형식부터 전환한다. 대응표 저장에 실패하면 해당 사본도 반환하지 않는다. [파일 서비스](../../backend/app/services/pii/file_pseudonyms.py) · [기존 금고 계약](../adr/0008-file-pseudonym-copies.md)
4. **수용 기준**은 현재 지원하는 여섯 형식에서 원문 보호값이 사본에 남지 않고, 재시작 후 같은 방에서 정확히 복원되는 것이다. 외부에서 사본을 편집한 경우 지원 범위의 수정은 유지하고 유효한 토큰을 복원한다. Office 표본은 텍스트·셀 값과 수식·서식·관계를 형식별 허용 변경 범위와 비교한다. 기존 사본도 복원하며, 다른 방·손상된 토큰·금고 저장 실패에서 원문이나 다운로드가 잘못 반환되지 않는지 확인한다. [현재 보호 사양](../specs/protected-runtime.md#파일-가명-사본과-복원) · [파일 회귀 테스트](../../backend/tests/test_file_pseudonyms.py)

## 채팅 우측 상단에서 가명 전송값 확인

사용자가 민감한 표현이 들어 있는 메시지를 보낸 뒤 방 상단 **전송 내용 확인**을 열면 실행기에 전달하는 가명 본문을 읽는다. 같은 자리에서 **원문**을 눌러 이번에 작성한 입력을 비교한다. 원문을 본 뒤 패널을 닫거나 새 입력이 접수되면 다음 표시는 가명 전송값에서 시작한다. 긴 입력은 전송 범위를 선택하는 시점에 비교할 수 있다. [보호 실행 사양](../specs/protected-runtime.md#채팅방의-실행기)

수용 기준은 원문에서 확인한 보호값이 가명 화면에 노출되지 않고, 가명 화면의 전체 텍스트가 실행기에 넘긴 값과 일치하는 것이다. 전환을 반복해도 요청은 추가되지 않는다. 실행 중 추가 입력은 대기열 수신 확인 뒤 표시하고, 방 전환 뒤 이전 방의 비교 내용이 나타나지 않는다. 좁은 채팅 열에서는 이름을 붙인 아이콘으로 열며 Escape로 닫고 다시 상단 버튼에서 이어간다.

## 실행 순서와 검증 기록

후속 패널 설계는 [채팅 패널 너비 조절 계획](resizable-chat-panels.md)에 기록했다.

1. 기존 Electron 설치본에서 스크롤과 파일 처리 기준선을 기록한다. 파일 실패 재현과 `0.1.1` 호환성 확인을 우선한다.
2. 파일 왕복 복구, 입력창 통합, 앱 외곽 스크롤 수정, WebKit 경로 정리를 각각 검토 가능한 변경으로 진행한다. 앱 루트 스크롤은 입력창 통합 뒤 다시 검사한다.
3. 로컬에서 `make lint`, `make test`, 프런트엔드 `lint`·`type-check`·`test:run`과 Chromium 회귀, `npm --prefix desktop test`를 실행한다. 최종 Electron 설치본에서는 `npm --prefix desktop run test:smoke`와 VeilKit 파일 왕복을 실행한다. 증거에 앱 커밋, OS·아키텍처, 설치 파일과 wheel 해시, 형식별 결과를 남긴다. [검증 가이드](../testing.md)
4. 검증된 동작을 데스크톱·보호 실행 사양에 반영하고, WebKit 후보 종료와 VeilKit 전환 결정을 ADR에 연결한다. 구현 PR에 로컬 검증 결과를 기록하고 독립 리뷰를 받는다. [ADR 목록](../adr/README.md) · [PR 양식](../../.github/pull_request_template.md)

## 2026-12-01 검증 기록

- macOS arm64의 Electron DMG를 읽기 전용으로 열고 임시 프로필에서 설치본 스모크를 두 번 기동했다. 생성한 Word 보고서를 채팅 카드와 **작업 파일**에서 각각 열었다. 트레이의 화면 메모리 해제·재열기, 예약, 기존 프로필, TXT 가명 사본 검사와 재시작 후 복원을 확인했다.
- 번들 Python에서 합성 MD·TXT·CSV·DOCX·XLSX·HWPX를 각각 가명 처리하고 검사했다. 보호값의 잔류를 확인한 뒤 방 금고를 암호화하고 다시 읽어 복원했다. TXT는 VeilKit의 공개 토큰 API로 처리하고, Office는 고정 VeilKit 매처와 POOKA 구조 검사를 함께 사용했다.
- 실제 설치된 CLI의 모델 목록으로 GPT-6.2-Sol, 제공 설명, 여섯 노력 수준과 Fast를 화면에서 확인했다. Codex App Server는 GPT-6.2-Sol의 `priority` 티어를 반환했다. 합성 CLI는 같은 작성란의 추가 입력 중복 방지, 한국어 조합 중 발신 방지, 분할 전송의 성공·실패 후 초안을 검증했다.
- 브라우저 720×520 창에서 문서 시트를 열고 닫았다. 긴 메시지를 PageDown으로 이동했을 때 메시지 영역만 움직였고 앱 루트의 가로·세로 스크롤 범위는 0이었다.
- 백엔드 전체 테스트, 고정 한국어 NER 파일 테스트, 프런트엔드 단위 테스트와 Chromium 회귀 2건, 데스크톱 단위·설치본 스모크를 통과했다. 플랫폼과 옵션에 따라 건너뛴 테스트는 각 러너가 보고한다.
- 남은 인수는 Windows x64 NSIS 실기기, Office·한컴 편집기의 가명 사본 재저장, 같은 장비의 변경 전후 메모리 비교다. Office 재저장 시 ZIP 주석이 제거되면 사본 전용 검사와 링크·ID 복원 범위가 줄어든다. [파일 복원 사양](../specs/protected-runtime.md#파일-가명-사본과-복원)
