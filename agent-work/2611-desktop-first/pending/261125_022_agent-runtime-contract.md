---
id: 261125_022_agent-runtime-contract
date: 2026-11-25
task: agent-runtime-contract
epic: 2611-desktop-first
status: pending
review: 2026-11-25 기획 독립 검토 완료. 현재 CLI·문서 실행과 공통 계약 제안의 경계 및 로컬 문서 링크 확인
adr: docs/adr/0003-agent-runtime-contract.md
related-code: [backend/app/services/protected_runtime/cli.py, backend/app/services/protected_runtime/doctor.py]
---

# 교체 가능한 에이전트 런타임 계약

Claude Code와 Codex 일반 채팅부터 공통 실행 계약을 검증한다. 방·작업·회차 식별자는 pooka가 유지하고 실행기 세션은 각 어댑터가 관리한다. 같은 합성 입력에 대해 다음 항목을 비교한다.

- 요청 전에 지원 모델·도구·전송 범위·세션 보관 조건을 대조한다. 필수 조건이 미확인이면 보호 작업은 발신 전에 중단된다.
- 기기 내 처리로 지정한 합성 문서에 로컬 CLI 프로세스와 외부 모델 조합을 제시해도 발신은 0건이어야 한다. 적격 실행기가 없을 때 같은 초안에서 직접 검토할 수 있는지 확인한다. 다른 실행기를 선택하면 새 목적지와 허용 범위를 다시 확인한다.
- 두 CLI의 텍스트 스트리밍, 완료, 오류, 사용자 취소를 같은 이벤트로 읽는다. 실행기가 재개를 지원하지 않을 때 재실행 여부는 앱이 명시적으로 처리한다.
- 시간 초과 뒤 늦게 온 결과, 재전송된 완료 이벤트, 중복 승인이 대표 파일을 두 번 바꾸지 않는다. 보호 문서 검사는 적격 실행기 또는 합성 어댑터로 따로 수행한다.
- 비교 결과에 탐지 누락, 발신 본문, 원문 근거, 산출물 무결성, 지연을 기록한다. 자체 경량 실행기와 원격 관리형 실행기는 후속 검증 후보다.

[제품 목표](../../../docs/product-plan.md#제품-목표) · [설계 근거와 계약](../../../docs/adr/0003-agent-runtime-contract.md) · [기존 CLI 작업](../progress/261125_007_cli-agent-runtime.md) · [평가 하네스](../progress/261125_011_agent-pipeline-eval.md)
