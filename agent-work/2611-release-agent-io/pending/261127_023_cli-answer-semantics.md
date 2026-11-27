---
id: "261127_023_cli-answer-semantics"
date: "2026-11-27"
task: cli-answer-semantics
epic: 2611-release-agent-io
status: pending
related-code: [backend/app/services/protected_runtime/cli.py, frontend/e2e/cli-pii-roundtrip.spec.ts]
spec: [docs/specs/protected-runtime.md, plans/agent-chat/README.md]
adr: docs/adr/0002-subscription-cli-chat.md
review: pending
acceptance:
  - 공개할 CLI의 정상 표 변환에서 이름과 연락처를 같은 행의 올바른 열에 복원한다.
  - 변형·미등록 치환자는 차단하고 잘못된 답변을 성공 이력에 저장하지 않는다.
links: [261126_021_cli-pii-roundtrip-e2e, 261126_022_agent-chat-basics, 261127_024_cli-release-roundtrip]
---

# 가린 이름과 연락처를 답변 표의 올바른 열에 복원하기

## 목표와 선행 조건

[에픽](../README.md)의 023은 파일 보호 작업과 병렬로 시작한다. 11월 26일 Claude 표 변환과 두 모델의 전화번호·이름 혼동 사례를 재현해 정답을 고정한다. [11월 26일 일반 채팅 실측](../../2611-desktop-first/progress/261126_021_cli-pii-roundtrip-e2e.md)

## 완료 조건

- [ ] 구분 가능한 합성 담당자와 연락처를 여러 행에 배치하고 기대하는 행·열을 고정한다. 모델에 보낸 바이트에는 시험 원값이 없고 기대한 치환자만 있는지 확인한다.
- [ ] 녹화 응답의 표 변환과 일반 답변으로 사용자 화면·로컬 이력을 대조한다. 정상 표의 모든 행에서 이름 열에 해당 이름, 연락처 열에 해당 번호가 복원되고, 저장본을 다시 열어도 결과가 같다. 과거 사례에서 역할이 바뀌던 행을 따로 기록한다.
- [ ] 정상 치환자, 일부가 변형된 치환자, 다른 방 또는 미등록 치환자를 각각 검사한다. 잘못된 답을 완료로 저장한 건수 0건, 차단 뒤 자동 재발신 0건과 사용자가 확인할 오류를 기록한다.

- [ ] CSV 귀속 시험을 채택한 후보에서는 [022의 정상·토큰 교환 CSV](../../2611-release-file-protection/pending/261127_022_format-qualification.md) 생성 절차로 후보의 같은 방에서 두 반환물을 만들어 각각 복원하고 주문번호별 담당자·금액을 비교한다. 복원 건수가 같은 두 결과에서 사용자가 정상적인 행 재정렬과 잘못된 귀속을 구별하는지 [018 사용자 시험](../../2611-desktop-first/progress/261127_018_user-journey-verification.md#사용자-조사안을-채택할-때)와 함께 기록한다.

## 실행과 증거

처리 방식과 코드 수정은 [기존 실계정 회귀 작업](../../2611-desktop-first/progress/261126_021_cli-pii-roundtrip-e2e.md)과 [채팅 입력 구현](../../2611-desktop-first/progress/261126_022_agent-chat-basics.md)에 둔다. 이 작업에는 재현 시각(KST), 표본·빌드, 처리 전후의 기대 표와 실제 표, 입력 원값 잔여·발신·저장 건수와 미해결 사례를 남긴다. 배포 후보에서 같은 정답을 재현하는 일은 [024 실계정 왕복](261127_024_cli-release-roundtrip.md)이 맡는다.
