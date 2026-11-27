---
id: "261127_027_signed-candidate"
date: "2026-11-27"
task: "signed-candidate"
epic: "2611-release-macos"
status: "pending"
related-code: ["desktop/package.json", "desktop/stage.cjs", ".github/workflows/desktop-package.yml"]
spec: ["docs/specs/desktop-runtime.md"]
adr: "none — 기존 출고 조건 검증"
review: "pending"
acceptance: ["최소 macOS 버전, arm64 지원, 배포 채널과 CLI 버전을 기록한다. 첫 Mac 일반 공개의 업무표에 여섯 형식 보호·복원과 HWP와 HWPX 각각의 Word 생성, 단일 XLSX 사본 한 번 수락과 유효 공지 자동 준비를 포함한다.", "깨끗한 체크아웃과 잠금 파일로 빌드해 커밋·앱 버전·빌드 ID·도구/모델 버전·최종 DMG SHA-256을 남긴다. OfficeCLI·kordoc·Archify와 kordoc 고지에서 참조한 파일을 실제 번들에서 확인한다."]
links: ["261125_004_macos-desktop-release", "261126_003_bundled-skill-packaging"]
---

# Apple Silicon 서명·공증 후보와 시험 환경 고정하기

## 목표

공개 검증에 사용할 하나의 DMG를 식별하고, 다른 담당자가 같은 파일을 설치할 수 있게 한다. 11월 27일의 3bcbe781 미리보기는 비교용 기준선이다.

## 범위

021의 빈 프로필 TXT 작업과 함께 Developer ID 서명·공증 권한, 깨끗한 Mac, 기존 설치·업데이트 시험 환경, 실제 포털과 CLI 시험 계정 접근 담당을 확보한다. 최종 기능 수정이 담긴 커밋에서 후보를 만들고 그 후에 실기기 합격을 받는다.

## 완료 조건

- [ ] 최소 macOS 버전, arm64 지원, 배포 채널과 CLI 버전을 기록한다. 첫 Mac 일반 공개의 업무표에 TXT·Markdown·CSV·DOCX·XLSX·HWPX 보호·복원과 HWP와 HWPX 각각의 Word 생성, 단일 XLSX 사본 한 번 수락과 유효 공지 자동 준비를 포함한다. [022 형식별 인수](../../2611-release-file-protection/pending/261127_022_format-qualification.md)
- [ ] [PL-008 단일 XLSX 사본 수락](../../../plans/zero-ui/simplification/artifact.md#파일을-미리-고치고-한-번에-수락하기)의 후보 해시와 검증 경로를 028에 전달한다. 반복 업무에서는 앱이 출처의 거래처·항목·효력 적용 시각·개정을 확인해 업무 기준 시각에 유효한 공지를 골라 직전 확정본에서 사본을 준비한다. 근거가 불명확하면 사용자 선택으로 넘어가며 기존 고정값 예약은 기존 지시를 유지한다. 자동 선택·사용자 선택·기존 고정값 예약의 후보 인수 경로를 030에 전달한다. [자동 선택 사양](../../../plans/zero-ui/simplification/artifact.md#새-공지-자동-선택과-준비)
- [ ] 깨끗한 체크아웃과 잠금 파일로 빌드해 커밋·앱 버전·빌드 ID·도구/모델 버전·최종 DMG SHA-256을 남긴다. OfficeCLI·kordoc·Archify와 kordoc 고지에서 참조한 파일을 실제 번들에서 확인한다.
- [ ] Developer ID 서명, 공증과 공증 티켓 확인 결과를 기록하고, 배포 방식과 동일하게 받은 파일을 새 Mac의 기본 보안 설정으로 연다. 설치 후 첫 입력까지 걸린 시간을 기록한다.
- [ ] 이 후보의 전체 해시와 취득 위치를 021~026·028~030 담당에 공유한다. 재빌드하면 새 해시와 변경점을 기록하고 관련 검증을 다시 연결한다.

## 근거와 인계

[Mac 릴리스 작업](../../2611-desktop-first/progress/261125_004_macos-desktop-release.md) · [번들·고지 확인](../../2611-desktop-first/progress/261126_003_bundled-skill-packaging.md) · [3bcbe781 미리보기 실측](../../2611-desktop-first/progress/261125_024_design-system.md) · [실계정 수동 확인](../../manual-task/261126_012_native-cli-round-trip.md)

검증 대기. 실행 후 이 문서에 KST 일시, 담당자, macOS 버전과 기기, 후보 커밋·DMG SHA-256, 통과·실패·미실행 사유와 다음 자료를 남긴다. 공개 가능한 빌드 명세, 서명·공증 확인 결과, 다운로드한 DMG 해시와 첫 실행 환경을 남긴다. 자격 증명은 담당자와 보관 위치만 기록한다. [에픽](../README.md) · [001 출고 계획](../../../plans/001-macos-release/README.md)
