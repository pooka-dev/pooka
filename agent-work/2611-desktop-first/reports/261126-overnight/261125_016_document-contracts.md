# 261125_016_document-contracts 야간 진행 결과

2026-11-26 · 공용 Unified IR과 Excel JSON Patch 계약 · [작업 문서](../../progress/261125_016_document-contracts.md)

## 결과

- 코드 변경은 없다. 평가 API `/extract` 실행기가 `SourceIR`의 위치 문자열을 구조화 좌표(섹션·표·행·열)로 바꿔 v1 정답과 비교한다. 제품 위치 형식이 바뀌면 불일치로 드러난다.
- 68 거절·검토 분류: 백엔드 근거가 늘었다. 기존 타입·수식·중복 셀 테스트에 다른 실행의 근거(`doc.foreign_evidence`), 다른 실행 토큰(`core.foreign_token`), 확정본이 바뀐 승인(`doc.outdated_approval`)이 더해졌다. 기준 파일 SHA 변경 사례는 아직 없다.

## 결정 필요

- **근거·대상의 행 식별 필드(`row_key`).** [261126_001 결정 1](261126_001_agent-corpus-green.md)에 따라 이 계약에 필드를 추가할지 정해야 한다.
- **BE·FE가 같은 JSON Schema를 쓰는 방식(66·73).** 스키마 생성 위치와 FE 소비 방식은 [025 결정 1](261125_025_agent-stage-apis.md#결정-필요)과 함께 정한다.

## 건너뜀

- 66·68의 FE 표시 상태와 웹 스냅샷 근거 확인은 FE·브라우저 작업이다.
