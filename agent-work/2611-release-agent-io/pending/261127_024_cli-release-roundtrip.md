---
id: "261127_024_cli-release-roundtrip"
date: "2026-11-27"
task: cli-release-roundtrip
epic: 2611-release-agent-io
status: pending
related-code: [backend/app/services/protected_runtime/cli.py, frontend/src/components/workbench/cli-input-plan.tsx, frontend/e2e/cli-pii-roundtrip.spec.ts]
spec: [docs/specs/protected-runtime.md, docs/specs/desktop-runtime.md]
adr: docs/adr/0002-subscription-cli-chat.md
review: pending
acceptance:
  - 각 공개 CLI 조합에서 승인한 부분만 발신하고 정상 완료 1턴을 한 번 저장한다.
  - 지원하는 중간 입력·질문 응답은 같은 실행에 도착하며 취소·늦은 응답은 추가 발신이나 완료 턴 저장이 없다.
links: [261127_023_cli-answer-semantics, 261127_027_signed-candidate, 261126_012_native-cli-round-trip, 261127_030_release-decision]
---

# 같은 서명 후보에서 실제 Claude·Codex 계정으로 입출력 검증하기

## 목표와 선행 조건

계정·합성 자료는 지금 준비한다. [023 답변 정답](261127_023_cli-answer-semantics.md)과 [027 서명·공증 후보](../../2611-release-macos/pending/261127_027_signed-candidate.md)가 준비되면 [수동 작업 012](../../manual-task/261126_012_native-cli-round-trip.md)에서 사용자가 확인한 계정·버전별로 합성 질문을 보낸다. 기존 macOS arm64 Claude Code 2.1.332의 같은 실행 추가 입력은 합성 모델에서 확인했다. Codex의 실행 중 추가 입력은 현재 미지원이다. [지원 범위와 기존 관찰](../../2611-desktop-first/phase-1-2-user-check-2026-11-27.md)

## 완료 조건

- [ ] 지원을 선언한 Claude·Codex 버전별로 023의 이름·연락처 표를 일반 채팅에 보낸다. CLI 입력에 가림 대상 원값이 남은 사례 0건, 정상 질문의 발신·완료 턴 저장 각 1건, 재열기 후 올바른 행·열을 확인한다.
- [ ] 최초 입력과 지원하는 실행 중 추가 입력에서 [013의 예약 분류 반례](../../2611-desktop-first/review-2026-11-27.md#예약-입력과-승인)를 확인한다. “내일 아침 9시에 회의 알림 좀 보내줘”는 원문·단발 미지원 안내가 남고 CLI 발신·예약 등록은 각각 0건이다. “내일 9시에 회의가 있는지 한 번만 확인해줘”는 일반 조회로 전송을 선택할 수 있다. “매일 오전 9시에 이 방에 마감 공지를 남겨줘”는 로컬 예약 확인을 열고, 사용자가 확정하기 전 CLI 발신·등록은 각각 0건이다. 세 문장별 화면과 실제 요청 건수를 남긴다.
- [ ] 긴 붙여넣기에서 승인한 구간과 실제 CLI 입력이 일치하고 미선택 부분은 작성란에 남는다. 검토 취소 후 발신 0건, 같은 승인을 다시 눌렀을 때 추가 발신 0건을 확인한다.
- [ ] 지원 조합에서는 실행 중 추가 입력·질문 답변이 가림을 거쳐 같은 실행으로 도착한다. 미지원 조합은 미지원 안내와 초안 보존을 확인해 지원표에 기재한다. 세션 보기 재개방에 추가 실행 0건, 늦거나 중복된 응답에 추가 발신·완료 저장 0건을 확인한다.
- [ ] 완료 전 중지하면 자식 프로세스가 종료되고 완료 턴 저장은 0건이다. 완료와 중지가 경쟁해 결과를 구분할 수 없었던 사례는 따로 적고 완료 전 중지를 다시 시험한다.

## 실행과 증거

기존 [런타임 작업](../../2611-desktop-first/progress/261127_009_local-runtime-stage-integration.md)에서 결함을 수정하고, 새 후보를 만들면 영향을 받는 왕복을 다시 확인한다. 이 문서에 시각(KST), 동일 DMG SHA-256, OS·CLI·모델, 조합별 지원 여부, 각 케이스의 발신·완료·저장·중단 결과와 수동 기록 링크를 남긴다. 확인할 수 없는 조합은 보류 사유와 UI·공개 안내에서 적용할 범위를 기록해 [최종 공개 판정](../../2611-release-macos/pending/261127_030_release-decision.md)에 넘긴다.
