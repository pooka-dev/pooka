---
id: "261127_030_release-decision"
date: "2026-11-27"
task: "release-decision"
epic: "2611-release-macos"
status: "pending"
related-code: []
spec: ["docs/specs/desktop-runtime.md", "docs/specs/document-review.md", "docs/specs/protected-runtime.md"]
adr: "none — 기존 출고 조건 검증"
review: "pending"
acceptance: ["빈 Mac 프로필로 파일 보호를 시작한 뒤 시험 포털의 반복 예약을 만든다. 놓친 회차 확인 → 로그인 만료·같은 회차 재개 → 한글 공지 변경 근거 → 같은 방에서 Excel 차이 확인·승인 → 앱 재기동·확정본 재열기까지 한 번에 마친다.", "공개할 각 형식·CLI 조합·지원 OS에 통과 증거와 동일 DMG SHA-256이 있다. 021~029의 누락·실패·지원 범위 변경은 공개 보류 사유로 기록하고 원인 작업에 반환한다. 파일·발신 범위 및 실제 지원 안내가 앱·다운로드 화면과 일치한다."]
links: ["261127_021_first-file-protection", "261127_022_format-qualification", "261127_023_cli-answer-semantics", "261127_024_cli-release-roundtrip", "261127_025_sleep-recovery", "261127_026_portal-resume", "261127_027_signed-candidate", "261127_028_document-acceptance", "261127_029_update-recovery"]
---

# 동일한 서명 후보에서 대표 업무를 끝내고 공개 판정하기

## 목표

Apple Silicon 일반 사용자에게 안내할 기능, 설치 파일과 검증된 동작을 대조해 공개 또는 보류를 결정한다. 기준일 2026-11-27의 판정은 보류다.

## 범위

021~029의 결과와 후보 해시가 필요하다. [021 첫 파일](../../2611-release-file-protection/pending/261127_021_first-file-protection.md) · [022 형식 적격성](../../2611-release-file-protection/pending/261127_022_format-qualification.md) · [023 답변 의미](../../2611-release-agent-io/pending/261127_023_cli-answer-semantics.md) · [024 실계정 왕복](../../2611-release-agent-io/pending/261127_024_cli-release-roundtrip.md) · [025 절전](../../2611-release-schedule-recovery/pending/261127_025_sleep-recovery.md) · [026 로그인 재개](../../2611-release-schedule-recovery/pending/261127_026_portal-resume.md) · [027 서명 후보](../../2611-release-macos/pending/261127_027_signed-candidate.md) · [028 문서](../../2611-release-macos/pending/261127_028_document-acceptance.md) · [029 복구](../../2611-release-macos/pending/261127_029_update-recovery.md)를 대조한다. 검증에 사용한 조합·자료와 변경된 구현을 확인해 후보별 최종 결과를 남긴다.

## 완료 조건

- [ ] 빈 Mac 프로필로 파일 보호를 시작한 뒤 시험 포털의 반복 예약을 만든다. 놓친 회차 확인 → 로그인 만료·같은 회차 재개 → 한글 공지 변경 근거 → 같은 방에서 Excel 차이 확인·승인 → 앱 재기동·확정본 재열기까지 한 번에 마친다.
- [ ] 같은 시나리오에서 [026 포털 동의와 재개](../../2611-release-schedule-recovery/pending/261127_026_portal-resume.md)와 [028 문서 발신·확정](261127_028_document-acceptance.md)의 후보 해시를 대조한다. 원래 방의 요약에서 근거·상세 변경을 열고, 다음 예약 회차가 직전 승인본을 기준으로 삼는지 버전과 해시를 비교한다. 그 뒤 이전 판을 복원해 다시 연다.
- [ ] 공개할 각 형식·CLI 조합·지원 OS에 통과 증거와 동일 DMG SHA-256이 있다. 021~029의 누락·실패·지원 범위 변경은 공개 보류 사유로 기록하고 원인 작업에 반환한다. 파일·발신 범위 및 실제 지원 안내가 앱·다운로드 화면과 일치한다.
- [ ] 통과 시 판정자·일시·지원표·배포 파일 해시·링크를 남긴다. 보류 시 실패 증거, 담당 태스크와 재검증 조건을 남긴다. 설치본 변경 시 새 SHA로 해당 검증과 대표 업무를 다시 실행한다.

## 근거와 인계

[기존 공개 판단과 출고 조건](../../../plans/desktop-delivery/README.md) · [v1 체크포인트](../../2611-desktop-first/v1-checkpoints.md) · [이미지와 Windows 후속 기준](../../2611-desktop-first/phase-1-2-remaining.md)

검증 대기. 실행 후 이 문서에 KST 일시, 담당자, macOS 버전과 기기, 후보 커밋·DMG SHA-256, 통과·실패·미실행 사유와 다음 자료를 남긴다. 각 에픽의 최종 증거표(029의 제거·재설치 포함), 전체 업무의 방·회차·파일 버전 참조와 변경 전후 대조표, 공개 또는 보류 결정 및 잔여 작업을 연결한다. 공개 결정의 실행은 배포 절차에서 별도로 수행한다. [에픽](../README.md) · [001 출고 계획](../../../plans/001-macos-release/README.md)

## 판정 이력

| 기준일(KST) | 배포 후보 | 판정 | 근거와 다음 작업 |
| --- | --- | --- | --- |
| 2026-11-27 | 서명·공증 후보 미지정 | 일반 공개 보류 | 새 프로필의 첫 TXT 보호가 탐지기 안내에서 멈췄다. [021 첫 사용](../../2611-release-file-protection/pending/261127_021_first-file-protection.md)을 시작하고 [027 후보 준비](261127_027_signed-candidate.md)를 병행한다. [당시 공개 판단](../../../plans/desktop-delivery/README.md#11월-27일-공개-판단) |
