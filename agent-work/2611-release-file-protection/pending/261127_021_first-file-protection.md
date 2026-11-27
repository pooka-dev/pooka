---
id: "261127_021_first-file-protection"
date: "2026-11-27"
task: first-file-protection
epic: 2611-release-file-protection
status: pending
related-code: [frontend/src/components/workbench/file-pseudonym-panel.tsx, backend/app/commands/install_korean_ner.py]
spec: [docs/specs/protected-runtime.md]
adr: docs/adr/0008-file-pseudonym-copies.md
review: pending
acceptance:
  - 모델 없는 새 프로필에서 파일 화면의 안내를 따라 TXT 가명 사본을 저장하고 같은 방에서 복원한다.
  - 모델 준비 실패와 취소를 설명하고 발신 없이 같은 파일 작업으로 복귀할 수 있다.
links: [261126_023_file-pseudonymization, 261127_022_format-qualification]
---

# 새 프로필에서 TXT 한 장 보호하고 복원하기

## 목표와 선행 조건

공개 준비의 첫 작업이다. 개발 도구나 사전 설치한 모델이 없는 Apple Silicon Mac에서 합성 TXT와 앱만으로 시작한다. 모델이 필요한 사용자가 파일을 고른 자리에서 설치·활성화 여부를 결정하고 같은 방으로 돌아올 수 있어야 한다. [에픽](../README.md) · [기존 첫 사용 관찰](../../2611-desktop-first/phase-1-2-user-check-2026-11-27.md)

## 완료 조건

- [ ] 새 프로필로 방과 파일을 선택한 뒤 현재 준비 상태를 확인하고, 화면의 안내만 따라 검증된 로컬 탐지기를 준비한다. 모델을 받는 단계와 사용자 파일을 외부로 보내는 단계가 구별되며 모델 준비에 원문 전송이 발생하지 않는다.
- [ ] 정답 이름·연락처가 있는 TXT로 사본을 저장해 다시 열고 검사한다. 보호 대상 원값 잔여 0건, 예상 치환자 존재, 원본 보존을 확인한다. 같은 방에서 복원해 저장한 TXT는 기준 원본과 바이트가 일치한다.
- [ ] 모델 준비를 취소하거나 내려받기에 실패했을 때 이유와 재시도 경로가 보인다. 미검사 사본 저장·파일 발신은 0건이다. 다시 열어 준비를 마치면 같은 방에서 작업을 완료할 수 있다.

## 실행과 증거

설치·활성화 구현은 [기존 파일 보호 작업](../../2611-desktop-first/progress/261126_023_file-pseudonymization.md)에 연결한다. 이 문서에 실행일시(KST), Mac·앱 빌드와 모델 버전, 새 프로필 여부, 사용자 조작 순서, 사본·복원본 검사와 실패·재시도 결과를 기록한다. 개발 빌드에서 먼저 재현하고 일반 공개 판정에는 동일 배포 후보의 실행 기록을 첨부한다. 다음 작업은 [022 형식별 판정](261127_022_format-qualification.md)이다.

2026-11-27 통합 검증에서 Chromium 작업방 테스트는 탐지기 미준비 시 가명 사본을 차단하는 경로를 확인했다. 현재 파일 패널은 파일 선택과 가명화·검사·복원을 제공하며, 탐지기 설치·활성화 UI는 이 작업의 첫 변경이다. 파일 선택을 보존한 상태에서 모델 준비·실패·취소 후 성공한 TXT 다운로드와 복원까지 확인한다. [통합 검증 기록](../../misc/261127_031_develop-integration.md)
