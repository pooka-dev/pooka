# 1. 새 Mac에서 파일 보호와 복원

- 상태 · 계획
- 작성일 · 2026-11-27 KST

## 목표

처음 설치한 사용자가 파일 화면에서 보호를 시작하고, 공개 지원 대상인 각 형식에서 같은 형식의 가명 사본을 저장한 뒤 같은 방에서 원래 값으로 복원한다. [001 macOS 공개 계획](../../plans/001-macos-release/README.md)

## 배경과 범위

새 프로필에서는 TXT도 탐지기 활성화 안내에서 멈췄다. 모델을 따로 준비한 환경에서 형식별 합성 견본 하나씩 시험한 결과, TXT·CSV는 복원까지 끝났고 Markdown·DOCX·XLSX·HWPX는 사본 생성이 차단됐다. 이 에픽은 첫 사용과 지원 형식별 합격 근거를 맡는다. 탐지기와 사본 처리의 구현 변경은 기존 [파일 가명 사본 작업](../2611-desktop-first/progress/261126_023_file-pseudonymization.md)과 [발신 경계 작업](../2611-desktop-first/progress/261127_008_privacy-stage-integration.md)에 기록한다. [현재 견본 결과](../2611-desktop-first/evidence/261127-user-check/file-results.json)

## 작업

| 순서 | 작업 | 시작 조건과 결과 | 상태 |
| --- | --- | --- | --- |
| 1 | [021 첫 설치에서 TXT 보호·복원](pending/261127_021_first-file-protection.md) | 바로 착수. 새 프로필에서 사용자 안내만으로 TXT 왕복과 재시도를 재현한다. | 대기 |
| 2 | [022 여섯 형식의 지원 판정](pending/261127_022_format-qualification.md) | 독립 표본과 합격선은 지금 준비한다. 021 통과 후 실제 탐지기로 형식별 지원표를 완성한다. | 대기 |

두 작업의 검증 시각과 근거 링크를 해당 작업에 남기고, 최종 배포 후보에서 확인한 결과를 [공개 판정](../2611-release-macos/pending/261127_030_release-decision.md)에 연결한다. 한국어 이미지 보호는 [Phase 2 평가](../2611-desktop-first/phase-1-2-remaining.md#phase-2--이미지와-스캔)에서 이어간다.
