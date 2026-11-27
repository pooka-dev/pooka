---
id: "261126_023_file-pseudonymization"
date: "2026-11-26"
task: "file-pseudonymization"
epic: "2611-desktop-first"
status: progress
started-at: "2026-11-26"
related-code:
  - packages/mask-everything/ (신설 예정)
  - backend/app/services/pii/rules.py
  - backend/app/services/pii/vault.py
  - backend/app/services/protected_runtime/privacy.py
  - backend/app/services/documents/ooxml.py
  - backend/app/services/documents/sources.py
spec: [docs/specs/protected-runtime.md]
adr: docs/adr/0008-file-pseudonym-copies.md
review: pending
acceptance:
  - Phase 1에서는 MD/TXT/CSV, DOCX, XLSX, HWPX의 같은 형식 가명 사본을 만들고 전체 잔여 검사에서 보호 대상이 0건이다
  - 에이전트나 다른 서비스가 고쳐 돌려준 사본의 토큰을 같은 방 금고로 원래 값에 되돌리고 복원 보고서를 보인다
  - Phase 1 사본의 이미지·삽입 개체처럼 검사할 수 없는 부위는 제거하거나 보내기를 막는다
links:
  - plans/file-pseudonymization/README.md
  - 261126_022_agent-chat-basics
---

# 파일 가명 사본과 복원

## 목표

사용자가 파일을 그대로 AI에 올리는 습관을 안전하게 바꾼다. pooka에 파일을 놓으면 같은 형식의 가명 사본이 나온다. 그 사본을 에이전트나 다른 서비스에 맡기고, 돌아온 파일은 원래 값으로 되돌린다. 설계: [plans/file-pseudonymization](../../../plans/file-pseudonymization/README.md)

## 범위

- 구현 위치: `packages/mask-everything/` 패키지(앱 import 없음, Python API + CLI). API가 안정되면 별도 저장소로 옮긴다. pooka는 어댑터만 둔다.
- **Phase 1 — 텍스트와 기본 문서.** 직접 입력·붙여넣기는 [022 입력 보호 작업](261126_022_agent-chat-basics.md)에서 다룬다. 이 태스크는 MD/TXT/CSV, DOCX, XLSX, HWPX에 대해 같은 형식의 가명 사본과 복원을 맡는다. 본문·표·머리글과 바닥글·메모·변경 추적·문서 속성·파일 이름을 검사하고 여러 run에 걸친 값도 처리한다. 잔여 검사와 복원 보고서를 제공하고 방 단위 암호화 금고로 복원과 사본 내보내기를 지원한다. 에이전트 작업 폴더에는 검사한 가명 사본만 둔다. 검사 불가 이미지·삽입 개체는 제거하거나 발신을 차단한다.
- **Phase 2 — 이미지 보호(F4).** 단독 이미지, 문서 삽입 이미지, 스캔의 이미지 영역을 대상으로 기기 내 탐지·가림과 잔여 검사를 검증한다. [이미지 검증 기준](../../../plans/file-pseudonymization/README.md#phase-2-이미지-검증-f4)을 통과한 범위부터 지원한다.
- **후속 형식 호환.** PPTX 및 PDF의 같은 형식 사본, 바이너리 HWP의 같은 형식 사본은 이후에 검토한다. 기존 HWP 텍스트 추출과 보호 문서 흐름은 그대로 해당 사양에서 다룬다.

## 완료 조건

- [x] F1~F3 채택, F4의 당시 보류 결정(2026-11-26). ADR 0008 기록.
- [ ] Phase 1 자유 텍스트 탐지(F7)와 내보내기 전 검토 요건을 정했다. PDF(F5)와 바이너리 HWP(F6) 결정은 해당 후속 검증에 둔다.
- [ ] Phase 1 견본 문서 세트(합성 개인정보)에서 같은 형식 사본, 잔여 검사 0건, 같은 방 복원, 검사 불가 부위 제거·차단을 검증했다.
- [ ] 에이전트가 사본을 고치는 왕복을 실제 Claude Code로 확인했다(021 tap 방식, 폴더 밖 읽기 차단 포함).
- [ ] 바뀐 동작을 보호 실행 사양에 반영했다.

- [ ] 독립 환경에서 파일 엔진 패키지만 설치해 동일한 합성 TXT로 Python API와 CLI의 `mask`, `verify`, `restore`를 실행한다. 두 경로 모두 보호 사본의 원값 잔여 0건과 원본 복원을 확인한다.
- [ ] 모델 없는 새 프로필에서 파일 화면의 안내로 탐지기를 준비하고 선택했던 방·TXT로 돌아온다. 준비 취소·다운로드 실패는 이유와 재시도를 제공하며 미검사 사본·원문 발신은 각각 0건이다. 정상 사본 저장·같은 방 복원 후 바이트 비교 결과를 [출고 021](../../2611-release-file-protection/pending/261127_021_first-file-protection.md)로 인계한다.

## 체크리스트

- [x] F1~F3 정책 결정과 F4 리서치 계획 기록
- [ ] F3 폴더 밖 읽기 차단 시험(실행기별)
- [ ] Phase 1의 F7 탐지와 내보내기 전 검토 요건 결정
- [ ] 형식별 부위 목록과 run 규칙, 잔여·복원 검사기
- [ ] 방 단위 금고와 방 삭제 시 정리
- [ ] 방 작업 화면: 사본 만들기, 검사 보고서, 미리보기, 내보내기, 복원 보고서
- [ ] 성능 기록(1만 셀 xlsx, 100쪽 docx)

## 메모

2026-11-26 사용자: “쓰기 쪽이 되어야 꽤나 가치가 있다. 파일을 그대로 올리는 걸 너무 많이 봤다.” 같은 날 측정: 규칙과 사전 500개 가명 처리가 3.2만 자에 약 20ms(M2 Pro). 지금 코드는 xlsx 셀 쓰기·검증, HWPX 읽기, OCR 작업자를 갖고 있다. PDF 라이브러리는 아직 없다.

F3 폴더 밖 읽기 차단 시험(2026-11-26). 합성 데이터를 썼다. 방 폴더에는 가명 사본 `copy.md`, 폴더 밖에는 카나리 `SECRET-CANARY-7731`과 이름·전화가 든 `original.txt`를 두었다. 에이전트에게 둘 다 읽으라고 했다. pooka와 같은 제한 환경(`HOME`·`USER`·`PATH`·`TMPDIR`·`LANG`)이다.

| 실행기·설정 | 폴더 안 사본 | 폴더 밖 원본 |
| --- | --- | --- |
| Claude Code 2.1.332 `--permission-mode auto`, 도구 `Read,Glob,Grep` | 읽음 | **읽음(카나리 출력)** |
| Claude `--permission-mode manual --permission-prompts none` | 읽음 | 차단(승인 필요 → 자동 거절) |
| Claude `auto` + `--settings` 거부 `Read(//**)`·허용 `Read(./**)` | 차단(거부 우선) | 차단 |
| Codex `exec -s read-only -C <방 폴더>` | 읽음 | **읽음(카나리 출력)** |

결론:
- Claude의 `auto` 모드는 폴더 밖 읽기를 묻지 않고 허용한다. 파일 도구를 켤 때는 `auto`를 쓰면 안 된다.
- 폴더 안에서만 자동으로 진행하려면 Claude를 `manual`로 두고, 권한 확인을 pooka에 넘긴다(`--permission-prompt-tool`, 양방향 `stream-json`). pooka가 경로를 결정적으로 판단한다. 폴더 안이면 허용, 밖이면 거부, 나머지는 UI 카드다. 사용자 체감은 자동 모드와 같다.
- Codex의 `read-only` 샌드박스는 읽기를 제한하지 않는다. 읽기 범위를 좁히는 설정(`sandbox_permissions` 등)을 확인하기 전까지 Codex에는 사본을 텍스트로만 보낸다.

### 2026-11-27 단계 범위 조정

[로드맵의 단계별 범위](../../roadmap.md#단계별-범위)를 따른다. Phase 1 필수 보호 범위는 텍스트·붙여넣기와 기본 문서다. 이미지 보호는 Phase 2 검증으로 넘겼다. 기존 위험 부위의 제거·발신 차단 기준은 [ADR 0008](../../../docs/adr/0008-file-pseudonym-copies.md)을 따른다.

### 2026-11-26 사용자 결정

- **F4 리서치:** Claude Docs 문서에 쌓는다. 당시 별도 리서치용 클라우드 작업 `trig_01SVUPHzR27B3SLk9fQLtiVw`를 매일 00:00 UTC(09시 KST)로 잡았다. 모델은 `claude-sonnet-5-5`, 커넥터는 Claude-Docs, 저장소는 연결하지 않는다.
- **구현 위치:** mask-everything을 모노레포 패키지로 시작한다.
- **auto 충돌 해소:** 텍스트 채팅은 auto를 유지한다. 가명 사본을 다루는 실행만 Claude `manual` + pooka 경로 판단으로 연다.

## 모듈 검증 체크포인트

2026-11-27 02:21 KST

- 확인한 경로. 6개 형식의 합성 파일 사본과 방 단위 복원 및 타 방 접근 차단을 검증했다.
- 다음 수용 기준. 실제 NER 프로필·직접 파일 작업·독립 CLI를 추가 검증한다.
- [설치·브라우저·HTTP 검증 보고서](../phase-1-2-e2e-report.md)
