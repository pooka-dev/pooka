# ADR

장기간 유지되는 구조, 데이터·권한 경계, 배포 방식의 결정과 근거를 남깁니다.

| 번호 | 결정 | 상태 |
| --- | --- | --- |
| 0001 | [로컬 전용 데스크톱 실행과 저장](0001-local-only-runtime.md) | 채택 |
| 0002 | [개인 CLI 계정을 쓰는 기본 채팅](0002-subscription-cli-chat.md) | 채택 |
| 0003 | [로컬 업무 제어와 교체 가능한 에이전트 런타임](0003-agent-runtime-contract.md) | 제안 · 일부 구현 |
| 0004 | [기기 밖으로 나가는 자료의 가명처리와 전송 동의](0004-outbound-privacy-boundary.md) | 채택 |
| 0005 | [모델 없이 시작하는 기본 경로와 선택 연결하는 기기 내 모델](0005-model-free-defaults.md) | 채택 |
| 0006 | [앱이 켜져 있을 때만 도는 예약과 하루 단위 전송 동의](0006-schedule-run-boundary.md) | 채택 · 구현 |
| 0007 | [다중 사용자 화면과 데모 에이전트 경로 유지](0007-keep-template-surfaces.md) | 채택 |
| 0008 | [파일 가명 사본과 방 단위 대응표 저장](0008-file-pseudonym-copies.md) | 채택 · 구현 |
| 0009 | [반복 체크리스트의 항목과 회차별 완료 상태](0009-scheduled-checklists.md) | 채택 |
| 0010 | [macOS 시스템 WebKit 데스크톱 후보](0010-macos-system-webkit.md) | 종료 · Electron 통일 |
| 0011 | [Mac 첫 공개 범위와 한 장부의 승인](0011-mac-release-scope.md) | 채택 · 공개 검증 대기 |
| 0012 | [공식 빌드의 이미지 최적화와 다이어그램 런타임](0012-release-runtime-dependencies.md) | 채택 |
| 0013 | [개인 기기의 XLSX 편집과 Mac·Windows 안정판 동시 공개](0013-local-xlsx-and-stable-release.md) | 채택 · 다음 버전 구현 예정 |
| 0014 | [GitHub Releases를 쓰는 데스크톱 설치와 업데이트](0014-public-desktop-downloads.md) | 채택 · 첫 공개 안정판 인수 대기 |
| 0015 | [채팅 작업공간 탐색](0015-chat-workspace-navigation.md) | 채택 · 글자 기본값은 0017 |
| 0016 | [문서와 예약의 채팅 내 진입점](0016-contextual-right-panel.md) | 채택 · 좁은 창 규칙은 0017 |
| 0017 | [작업 그리드 쌓기 기준과 영역별 글자 크기](0017-workspace-stacking-and-text-sizes.md) | 채택 · 글자 크기는 0031 |
| 0018 | [채팅 첨부와 웹 페이지 읽기](0018-chat-attachments-and-page-reads.md) | 채택 |
| 0019 | [앱 안에서 Claude Code·Codex 계정 연결](0019-in-app-cli-account-connection.md) | 채택 |
| 0020 | [정식 릴리스에 서명 없는 설치 파일 첨부](0020-unsigned-installers-on-releases.md) | 채택 |
| 0021 | [Claude Code의 승인형 페이지 읽기 도구](0021-agent-page-tool.md) | 채택 · 0002에 예외 추가 · 읽기만 제한은 0033 |
| 0022 | [선택형 사용 통계(GA4 Measurement Protocol)](0022-opt-in-usage-statistics.md) | 채택 · 0001에 예외 추가 |
| 0023 | [Antigravity CLI(`agy`) 일반 채팅 실행기](0023-antigravity-cli-runner.md) | 채택 · 0002에 실행기 추가 |
| 0024 | [Codex 페이지 읽기 도구와 읽을 브라우저 선택](0024-codex-page-tool-and-browser-choice.md) | 채택 · 0021 범위 확장 · 읽기만 제한은 0033 |
| 0025 | [사용자의 브라우저 세션으로 읽기: 프로필 선택·가져오기와 읽는 중 로그인](0025-user-browser-session.md) | 채택 · 0021 로그인 처리 변경 |
| 0026 | [Chrome 읽기는 창 없이, 로그인 때만 창을 띄운다](0026-headless-chrome-reads.md) | 채택 · 0025 Chrome 경로 변경 |
| 0027 | [앱에서 채팅 실행기 설치 시작](0027-runner-install-from-the-app.md) | 채택 · 0019 설치 범위 개정 |
| 0028 | [사용자 API 키로 채팅하는 실행기](0028-api-key-chat-runners.md) | 채택 · 0002·0005 개정, 0019 예외 |
| 0029 | [실행기 계정 추가와 전환](0029-added-runner-accounts.md) | 채택 · 0019 확장 |
| 0030 | [Antigravity CLI 앱 안 로그인과 로그인 방식 선택](0030-antigravity-in-app-login.md) | 채택 · 0023 연결 개정 |
| 0031 | [단일 기준 글자 크기와 단일 앱 글꼴](0031-single-base-typography-scale.md) | 채택 · 0017 글자 크기 대체 |
| 0032 | [채팅 자유 프롬프트 반복 예약 실행 경계](0032-scheduled-prompt-runs.md) | 채택 · 구현 |
| 0033 | [실행기의 브라우저 조작](0033-runner-browser-actions.md) | 채택 · 0021·0024의 읽기만 제한 대체 |
| 0034 | [Antigravity CLI 페이지 읽기 도구(`agy acp`)](0034-antigravity-page-tool.md) | 채택 · 0023 개정, 0021 범위 확장 |
| 0035 | [가명 경계 도구 게이트웨이, 확장, 대화 워크스페이스와 결과물](0035-privacy-aware-tool-gateway-and-extensions.md) | 채택 · 구현 (0002·0004·0016·0021·0024·0028·0033·0034 확장) |

새 결정은 다음 번호의 `NNNN-<slug>.md`에 날짜, 상태, 맥락, 선택지, 결정과 영향을 기록합니다. 이전 결정을 대체하면 두 ADR을 서로 연결합니다. 결정의 이력은 이곳에 모읍니다. 현재 동작과 검증 기준은 [사양](../specs/README.md)과 [검증 가이드](../testing.md), 진행 상태는 [현재 사양](../specs/README.md)에 둡니다.
