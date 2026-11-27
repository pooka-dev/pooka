---
id: "261127_022_format-qualification"
date: "2026-11-27"
task: format-qualification
epic: 2611-release-file-protection
status: pending
related-code: [backend/pipeline/file_pseudonyms/formats.py, backend/tests/test_file_pseudonyms.py]
spec: [docs/specs/protected-runtime.md, plans/file-pseudonymization/README.md]
adr: docs/adr/0008-file-pseudonym-copies.md
review: pending
acceptance:
  - 첫 Mac 일반 공개 대상인 TXT·Markdown·CSV·DOCX·XLSX·HWPX 여섯 형식에서 각각 대표 정상 파일을 같은 형식으로 저장·재검사·복원한다.
  - 독립 한국어 정답으로 누락·과탐·정상 차단을 측정하고 허용 사본과 승인 발신의 보호 대상 원값 잔여 0건을 확인한다.
links: [261127_021_first-file-protection, 261126_023_file-pseudonymization, 261127_008_privacy-stage-integration]
---

# 한국어 독립 표본으로 파일 형식별 지원 판정하기

## 목표와 선행 조건

첫 Mac 일반 공개는 TXT·Markdown·CSV·DOCX·XLSX·HWPX 여섯 형식 모두 통과해야 한다. [021 첫 사용](261127_021_first-file-protection.md)과 병행해 정답 표본을 만든다. 021이 통과하면 사용자 파일 경로와 실제 로컬 탐지기를 이용해 판정한다. [에픽](../README.md) · [설계의 형식별 기준](../../../plans/file-pseudonymization/README.md)

## 완료 조건

- [ ] 수정·튜닝에 사용한 자료와 분리해 독립 합성 표본을 고정한다. 출시 결과를 보기 전에 형식별 정상·검사 불가 사례, 개인정보 유형·값·위치, 유지해야 할 일반 텍스트와 구조, 표본 수와 누락·과탐·정상 차단 합격선을 기록한다.
- [ ] 같은 서명·공증 DMG에서 여섯 형식 각각의 대표 정상 파일로 **가림 → 같은 형식으로 저장 → 저장본 재검사 → 같은 방 복원 → 다시 열기**를 마친다. 일반 값과 편집 가능한 구조도 비교한다. DOCX의 여러 텍스트 조각, XLSX의 셀·수식, HWPX 본문·표, Markdown 강조 경계의 기존 차단 사례를 별도로 추적한다.
- [ ] 주문 A·B의 담당자가 서로 다른 CSV를 가린 뒤 두 반환물을 준비한다. 둘 다 행 순서를 바꾸고 운임을 수정하되, 한 파일에서만 두 담당자 토큰을 맞바꾼다. 같은 방에서 검사·복원해 토큰의 복원·미해결 건수와 주문번호별 담당자·운임 대조 결과를 각각 기록한다. 기존 합성 시험에서는 두 파일 모두 토큰 2개가 복원됐고, 담당자가 맞은 주문은 각각 2/2와 0/2였다. 편집한 사본의 검증 기록에는 토큰 복원으로 확인할 수 있는 범위와 주문별로 대조해야 할 항목을 명시한다. 각 시험 프로필에서 같은 방의 사본으로 두 반환물을 재생성할 수 있도록 합성 원본·편집 절차·주문별 정답표를 [018의 승인 전 사용자 시험안](../../2611-desktop-first/progress/261127_018_user-journey-verification.md#사용자-조사안을-채택할-때)에 전달한다. [CSV 재현과 정답](../../2611-desktop-first/evidence/261127-planning-depth/test_file_and_scope.py) · [파일 사본 복원 정책](../../../docs/adr/0008-file-pseudonym-copies.md)
- [ ] 형식·개인정보 유형마다 정답 수, 미탐 수, 과탐 수와 정상 파일 중 차단된 수·분모를 남긴다. 성공으로 허용한 사본과 승인 발신에서 가림 대상 원값 잔여 0건, 취소·검사 실패에서 파일 발신 0건, 실행기의 원본·다른 방 자료 접근 성공 0건을 확인한다.
- [ ] 여섯 형식 각각에 통과·보류 사유와 근거를 적는다. 대표 정상 파일이 모두 거절되는 형식은 보류한다. 한 형식이라도 기준 미달이거나 증거가 빠지면 030에 일반 공개 보류 사유와 재시험 대상을 전달한다.

## 실행과 증거

[여섯 형식의 이전 관찰](../../2611-desktop-first/evidence/261127-user-check/file-results.json)에는 응답과 건수만 있다. 재현 시험에 사용할 합성 입력 또는 결정적인 생성기, 입력 해시, 원본·복원본 비교값을 함께 보관한다. 이전 입력과 일치하는지 확인할 수 없으면 새 표본 ID로 기록한다. [변경 검토](../../2611-desktop-first/review-2026-11-27.md#출고-근거의-재현성) 결과표에 평가 일시(KST), 후보 식별값·OS·모델, 표본 버전, 형식별 수치, 기대값과 다른 파일의 사유 및 재시험 링크를 남긴다. 사본 처리와 접근 경계 수정은 [파일 처리](../../2611-desktop-first/progress/261126_023_file-pseudonymization.md)와 [보호 경계](../../2611-desktop-first/progress/261127_008_privacy-stage-integration.md)에서 진행하고, 통과 증거를 [최종 공개 판정](../../2611-release-macos/pending/261127_030_release-decision.md)에 연결한다.
