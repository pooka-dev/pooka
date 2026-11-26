# 261125_013_agent-pipeline-frontend 야간 진행 결과

2026-11-26 · 프런트엔드 작업 상태·근거 검토·승인 · [작업 문서](../../progress/261125_013_agent-pipeline-frontend.md)

## 결과

- 변경 없음. 열린 항목 8건을 확인했다.

## 결정 필요

- **FE 표시 상태와 BE 사유 코드의 대응.** 평가 API가 돌려주는 `outcome`(`OK`·`REVIEW_REQUIRED`·`BLOCKED`·`FAILED`)과 사유 코드(`INVALID_EVIDENCE`, `TYPE_MISMATCH`, `INVALID_TOKEN`, `PREVIEW_EXPIRED` 등)를 화면 상태로 어떻게 보일지는 UI 결정이다. [평가 실행기](../../../../backend/evals/stages.py)

## 건너뜀

- 후보 확인, 셀 정정 표시, 원문 위치 열기, 이벤트 순서 재현, 초안 비교·복원, 키보드 조작은 화면 구현과 브라우저 확인이 필요한 FE 작업이라 제외했다.
