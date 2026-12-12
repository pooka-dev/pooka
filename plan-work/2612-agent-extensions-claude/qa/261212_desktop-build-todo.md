---
title: "DMG·EXE 빌드를 위해 할 일 (확장 기능 릴리스)"
date: "2026-12-12"
status: pending
owner: "Claude (claude-opus-5-5) 정리, 실행은 릴리스 담당"
links:
  - "plan-work/2612-agent-extensions-claude/qa/261212_extensions_QA.xlsx"
  - "docs/desktop-release.md"
  - "MANUAL_STEPS.md"
  - "docs/specs/desktop-runtime.md"
---

# DMG·EXE 빌드를 위해 할 일

> [!NOTE]
> 대상은 통합 PR #58(#53~#57)을 `develop`에 병합한 뒤의 릴리스다. 저장소의 확정 절차는 [docs/desktop-release.md](../../../docs/desktop-release.md)와 [MANUAL_STEPS.md](../../../MANUAL_STEPS.md)이고, 이 문서는 그 절차에 이번 변경으로 새로 생긴 확인 사항을 더해 순서대로 묶은 것이다.

## 1. 이번 변경으로 빌드에 생긴 영향 (꼭 확인)

| 항목 | 내용 | 확인 방법 |
| --- | --- | --- |
| 결과물 런타임 생성 | 프런트엔드 `npm run build`가 먼저 `scripts/build-artifact-runtime.mjs`를 실행해 `frontend/public/artifact-runtime/`(runtime.js 약 1.4 MB, licenses.txt, tailwind.json)을 만든다. git에는 넣지 않는다 | 빌드 로그에 `artifact runtime: 1427 KiB, 28 packages` 줄. `desktop/stage.cjs`가 세 파일이 없으면 멈춘다(2026-12-12 추가) |
| 새 의존성 | 프런트엔드 `sucrase`(MIT), 개발 의존성 `esbuild` 고정. `npm ci`로 설치된다 | `npm ci` 성공, 라이선스 검사 실패 시 빌드가 멈춘다(허용: MIT·ISC·Apache-2.0·BSD) |
| 설치본 포함 파일 | `desktop/package.json`의 `build.files`에 `artifact-frames.cjs`가 빠져 있어 설치본이 시작하지 못할 뻔했다. 2026-12-12 커밋 `dbabbd6`로 고쳤고 #55·#58에 들어 있다 | `cd desktop && npm test`의 `package-files.test.cjs`(앱이 불러오는 모듈이 모두 포함되는지) 통과 |
| 결과물 프로세스 분리 | `desktop/main.cjs`가 `enable-features=IsolateSandboxedIframes:grouping/per-document`를 켠다. 끝없는 반복 결과물이 앱을 멈추지 않게 하는 핵심 설정 | 설치본에서 QA 시트 AR-09(끝없는 반복 → 5초 뒤 멈춤, 입력 지연 없음) |
| 사용 통계 ID | 정식(서명) 빌드만 `POOKA_ANALYTICS_MEASUREMENT_ID`·`POOKA_ANALYTICS_API_SECRET`을 패키징 환경에 넣는다. `-test` 설치 파일은 넣지 않아 사용 통계 UI와 알림이 없다 | 서명 빌드에서 설정 → 앱 정보와 저장 공간에 사용 통계 스위치가 보이는지(US-01). 출시 전 GA4 맞춤 측정기준 등록(M01) |
| 제3자 고지 | `THIRD_PARTY_NOTICES.md`에 Artifact runtime 항목, 런타임의 `licenses.txt`, React 결과물 HTML 내보내기 파일 안의 고지 | 설치본 첨부에 고지 포함, AR-17 |
| 설치본 크기 | 런타임 약 1.4 MB + 앱 쪽 변환기 약 0.5 MB 증가(기준 10 MB 아래) | 이전 릴리스 DMG·EXE와 크기 비교(AR-25) |

## 2. 공통 준비 (macOS·Windows 둘 다)

- [ ] 통합 PR #58을 **Create a merge commit**으로 `develop`에 병합한다(#53~#57이 병합됨으로 닫힌다)
- [ ] **Production Release**를 이번 변경이 든 canary에서 실행해 안정판 태그와 GitHub Release를 만든다(릴리스 워크플로는 바로 공개, 별도 게이트 없음)
- [ ] 각 OS에서 그 태그를 깨끗하게 체크아웃한다
- [ ] 도구: Node 24, `uv`(setup-uv), macOS는 Xcode 명령줄 도구, Windows는 PowerShell
- [ ] 고정한 문서 도구를 준비한다: `make officecli kordoc`
  - CI와 같게 하려면 `backend/scripts/install-officecli.sh` 후 `backend/kordoc`의 `extract.mjs`·`package.json`·`package-lock.json`을 `backend/.bin/kordoc/`에 복사하고 `npm ci --prefix backend/.bin/kordoc --omit=optional --ignore-scripts`
- [ ] 프런트엔드: `cd frontend && npm ci && npm run build` (결과물 런타임 생성 포함)
- [ ] 데스크톱: `cd desktop && npm ci && npm test` (54 pass 기준, `package-files.test.cjs` 포함)
- [ ] Archify는 릴리스에서 뺀다: `POOKA_DESKTOP_BUNDLE_ARCHIFY=0`
- [ ] 정식 빌드라면 사용 통계 ID 두 값을 환경 변수로 준비한다(값은 문서에 적지 않는다)

한 번에 하려면 `make desktop-package`(프런트엔드 빌드 → 데스크톱 `npm run package`). 결과는 `desktop/dist/`에 생긴다.

## 3. macOS DMG

- [ ] 패키징: `cd desktop && POOKA_DESKTOP_BUNDLE_ARCHIFY=0 npm run package` → `desktop/dist/*.dmg`(arm64)
- [ ] 기본 검증(CI `Local desktop installers`와 같은 항목)
  - DMG를 마운트해 `pooka.app`이 있는지
  - `lipo "pooka.app/Contents/MacOS/pooka" -verify_arch arm64`
  - `pooka.app/Contents/Resources/runtime/backend/.bin/archify`가 없는지
  - `pooka.app/Contents/Resources/runtime/web/public/artifact-runtime/runtime.js`가 있는지(이번 릴리스 추가 확인)
- [ ] 서명·공증(정식 배포)
  - Apple Developer ID Application 인증서와 `notarytool` 키체인 프로필 준비
  - Actions 변수 `POOKA_MACOS_TEAM_ID`(10자리 팀 ID)
  - Mac 서명 스크립트로 서명 → 공증 → staple. 스크립트 위치는 이 체크아웃에서 찾지 못했다 [미정: 담당자 확인]
  - `codesign --verify --strict`와 staple 확인(`Publish verified desktop stable`이 같은 검사를 한다)
- [ ] 서명 전 테스트 빌드라면 첫 실행 때 macOS가 막는다: 시스템 설정 → 개인정보 보호 및 보안 → **그래도 열기** 안내(README)

## 4. Windows EXE (NSIS)

- [ ] 패키징: Windows에서 `cd desktop && POOKA_DESKTOP_BUNDLE_ARCHIFY=0 npm run package` → `desktop/dist/*.exe`(x64)
  - CI는 먼저 `npm run package -- --dir`로 풀어 놓은 앱을 검증한 뒤 설치 파일을 만든다
- [ ] 기본 검증
  - 풀어 놓은 런타임에 `backend/.bin/archify`가 없는지
  - `runtime/web/public/artifact-runtime/runtime.js`가 있는지(이번 릴리스 추가 확인)
  - 설치 파일을 조용히 설치해 버전과 소스 커밋 확인(CI 단계와 같음), 설치본 SHA-256 기록
- [ ] 서명(정식 배포)
  - Authenticode 코드 서명 인증서 또는 서명 서비스
  - Actions 변수 `POOKA_WINDOWS_CERT_SHA256`(서명 인증서 지문)
- [ ] 서명 전 테스트 빌드라면 SmartScreen 경고가 뜬다(README 안내)
- [ ] Windows x64 실기기 첫 실행 확인(QA 시트 RG-07, 백로그 항목)

## 5. CI로 만들기

| 워크플로 | 언제 | 결과 |
| --- | --- | --- |
| **Local desktop installers** (`desktop-package.yml`) | Actions에서 수동 실행. `platform`(all/macos/windows), `source_tag`(태그를 빌드할 때), `harness`(workflow/tag) | macOS DMG와 Windows EXE를 만들고 위 기본 검증을 한 뒤 아티팩트로 올린다(서명 없음) |
| **Attach desktop installers** (`release-installers.yml`) | **Production Release**로 안정판을 공개하면 자동 시작 | 그 태그로 `pooka-VERSION-macos-arm64-test.dmg`, `pooka-VERSION-windows-x64-test.exe`, `SHA256SUMS-test`, `THIRD_PARTY_NOTICES.md`를 릴리스에 붙인다(서명 없음, 공개 실패해도 릴리스는 그대로). 실패하면 같은 태그로 다시 실행 |
| **Publish verified desktop stable** (`publish-desktop.yml`) | 서명한 DMG·EXE와 기록을 릴리스에 붙인 뒤 수동 실행 | 서명·식별·목록을 검증하고 `pooka-downloads`의 고정 링크로 공개 |

> [!WARNING]
> 저장소 규칙상 릴리스 워크플로에 게이트·필수 검사·후속 작업을 더하지 않는다. 설치본 워크플로는 따로, 수동으로 돈다.

## 6. 설치한 뒤 확인

- [ ] 각 OS에서 `npm --prefix desktop run test:smoke`
- [ ] QA 시트 [261212_extensions_QA.xlsx](261212_extensions_QA.xlsx)의 P0 10건, 특히 설치본에서만 볼 수 있는 항목
  - AR-07(결과물 이름 바꾸기 우회 차단), AR-09(끝없는 반복), AR-05(외부 요청 0건), US-03~US-04(늘어난 항목 알림, 정식 빌드), RG-06(설치·트레이·재시작)
- [ ] 네트워크를 끈 실행, 기존 프로필에서 업그레이드, 저장 문서 다시 열기([docs/desktop-release.md](../../../docs/desktop-release.md#check-public-installation-and-upgrade))
- [ ] 트레이 → **업데이트 확인…** 동작
- [ ] 설치본마다 앱 버전, 소스 커밋, OS 빌드, 설치 파일 SHA-256을 기록해 릴리스에 첨부

## 7. 아직 사람이 해야 할 준비 (첫 공개 릴리스 전)

[MANUAL_STEPS.md → First public desktop release](../../../MANUAL_STEPS.md)의 미완료 항목이다.

- [ ] 릴리스 GitHub App에 `pooka-downloads` 저장소 접근 권한(Contents 읽기·쓰기)
- [ ] Apple Developer Program 팀, Developer ID 인증서, notarytool 프로필, `POOKA_MACOS_TEAM_ID`
- [ ] Windows 코드 서명 인증서(또는 서비스), `POOKA_WINDOWS_CERT_SHA256`
- [ ] GA4 맞춤 측정기준 등록과 수신 확인([M01](../../manual-task/261211_M01_ga4-extension-dimensions.md), PD-79)

## 8. 열린 항목

- Mac 서명 스크립트의 위치·사용법을 이 체크아웃에서 찾지 못했다. 릴리스 담당이 확인해 이 문서와 `docs/desktop-release.md`에 경로를 적는다
- 결과물 격리(per-document 프로세스)는 Electron 하네스와 단위 테스트로 확인했고 설치본 전체 E2E는 아직이다(QA 시트 RG-06)
- 웹 브라우저 개발 실행은 결과물 별도 프로세스를 보장하지 않는다(사양 기록). 데스크톱 설치본에서 확인한다
