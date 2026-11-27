---
id: 261125_012_agent-pipeline-backend
date: 2026-11-25
task: agent-pipeline-backend
epic: 2611-desktop-first
status: drop
started-at: 2026-11-25
drop-reason: 025에 통합
related-code:
  - backend/app/services/agent_session.py
  - backend/app/services/file_upload.py
  - backend/app/services/kordoc.py
  - backend/app/services/pii
  - backend/app/agents/pii_capability.py
  - backend/app/services/office
  - backend/app/services/conversation.py
  - backend/kordoc/extract.mjs
spec: [docs/specs/document-review.md, docs/specs/protected-runtime.md]
adr: docs/adr/0004-outbound-privacy-boundary.md
review: 폐기. 구현 기록과 완료 조건은 025로 이관
acceptance:
  - 출처와 기준 버전이 고정된 입력에서 추출·확인·보호·추론·초안·확정으로 이어지는 데스크톱 실행을 검증한다
  - 보호 작업에서 허용된 가명처리 문맥만 외부로 보내고 필수 검사가 실패하면 전송을 차단한다
  - 근거와 적용 범위가 검증된 Office 초안을 만들고 사용자 승인 시 확정본을 교체한다
  - 취소·중복 실행·재연결·저장 실패에도 방별 상태와 직전 확정본·비교 기준을 보존한다
links: [261125_025_agent-stage-apis, 261125_011_agent-pipeline-eval, 261125_013_agent-pipeline-frontend, 261125_016_document-contracts, 261125_022_agent-runtime-contract]
---

# 데스크톱 에이전트 파이프라인 백엔드

## 폐기 기록

2026-11-26에 [025 단계 API 작업](../progress/261125_025_agent-stage-apis.md)에 통합했다. 012는 범위를 025에 위임했고 L1~L6 범위가 012·[agent-pipeline.md](../agent-pipeline.md)·025·[TDD 설계](../agent-pipeline-tdd.md)에 중복돼 있었다. 계층별 책임은 agent-pipeline.md, 작업 단위는 025, 테스트 ID는 TDD 설계에 둔다. 아래 완료 조건은 025의 제품 통합 관문으로 쓴다.

## 최종 사양

- 소유자·채팅방·작업에 묶인 근거, 선택한 셀 최대 32개, 사용자별 추론 경로, 작업용 별칭과 방별 사전을 연결했다. 외부 실행은 가명처리된 실제 HTTP 요청 본문 전체를 미리 보고 승인한다. 한 번 쓸 수 있는 미리보기는 90초 후 만료된다. [실행 경계](../../../docs/specs/protected-runtime.md)
- SQLite가 실행권과 확정본을 조건부 갱신한다. 근거가 불충분하면 추가 확인 상태로 남기고, 다른 실행의 참조나 잘못된 타입은 거절한다. 사용자 정정은 이전 초안을 보존하고 새 참조와 작성자를 가진 초안으로 기록한다.
- 초기 업로드·모니터 스냅샷·OCR 산출물·Excel 사본을 같은 파일 저장 경로로 기록한다.

## 예외 케이스

- 변경·만료된 미리보기로는 송신하지 않는다.
- 저장 실패, 세이브포인트·외부 트랜잭션 롤백, 미커밋 세션 종료에서 실제 파일을 정리한다.

## 결정

- 엔티티 연결은 검증된 식별자 일치만 자동 연결한다. 근거 대응은 승인된 식별 열의 `row_key`로 비교한다. [261126_001](../done/261126_001_agent-corpus-green.md)
- 발신 동의는 보낼 바이트와 주소의 SHA-256에 묶는다. [ADR 0004](../../../docs/adr/0004-outbound-privacy-boundary.md)

## 검증

- 문서·보호 실행기 시험 53개와 Hancom 업로드 API 시험 11개가 통과했다. 일반 실행에서 생략한 네이티브 Claude Code 시험은 지원 호스트에서 따로 통과했다. HTTP 본문 비교에는 모의 외부 전송기를, 네이티브 시험에는 기기 내 응답 서버를 썼다. [실행 명령·제약](../../../docs/specs/document-review.md)
- 제품 HTTP 재생 3건: 다른 실행에서 발급된 근거 참조 거절(`INVALID_EVIDENCE`), 문자열 값 거절(`TYPE_MISMATCH`), 다른 실행 승인으로 확정본이 바뀐 뒤 오래된 승인 409.
- 동시 승인·늦은 결과는 `test_concurrent_model_dispatch_claims_once`, 오래된 승인 테스트, 실행권 테스트가 고정한다. 재연결·취소·`EXECUTING` 상태의 재시작은 빠졌다.

## 025로 옮기는 012 수용 기준

다른 작업이 이 블록을 그대로 참조한다. 체크 상태는 2026-11-26 폐기 시점 기준이다.

frontmatter acceptance:

- 출처와 기준 버전이 고정된 입력에서 추출·확인·보호·추론·초안·확정으로 이어지는 데스크톱 실행을 검증한다
- 보호 작업에서 허용된 가명처리 문맥만 외부로 보내고 필수 검사가 실패하면 전송을 차단한다
- 근거와 적용 범위가 검증된 Office 초안을 만들고 사용자 승인 시 확정본을 교체한다
- 취소·중복 실행·재연결·저장 실패에도 방별 상태와 직전 확정본·비교 기준을 보존한다

완료 조건:

- [ ] [011 평가 자료](../progress/261125_011_agent-pipeline-eval.md)로 HWP/HWPX의 문단·표와 Excel 셀의 출처를 검증한다. 형식이 다른 같은 항목과 모호한 별칭, 상충하는 식별자, 다른 방의 결정에서 연결 동작을 확인한다.
- [ ] 로컬 모델과 승인된 외부 실행 경로에서 수정안 생성 흐름을 확인한다. 누락된 검사·시간 초과·잘못된 응답과 미검증 CLI에서는 외부 송신 또는 실행이 차단된다. 합성 PII로 실제 송신 본문과 파일·도구 경계를 검증하고 완료·실패·취소·만료 후 금고를 재사용할 수 없는지 확인한다.
- [x] 다른 실행의 출처, 바뀐 기준 버전, 이전 값 불일치, 허용 범위 밖 셀과 변경된 토큰을 검증한다. 정상 패치는 원본을 보존한 채 초안을 생성하고, 수식·병합·서식을 보존한다. 사용자가 승인해야 확정본이 바뀐다.
- [ ] 동시 승인, 중복 요청, 재연결, 늦은 결과, 취소, 앱 종료와 재시작, 용량 초과를 재현한다. 기존 확정본과 마지막 성공 스냅샷은 조회 가능하고, 다른 방의 식별자로 조회하거나 승인할 수 없는지 확인한다.
- [ ] 로컬 Next.js·FastAPI의 대화·첨부·A2UI 흐름을 회귀 검증한다. 브라우저를 연결한 단계에서는 로그인 대기·부분 수집·정상 변경을 구분하고 수동 및 예약 결과가 원래 방에 한 번씩 표시되는지 확인한다.
- [ ] 013과 요청·상태·사유 코드, 접근 권한, 재연결 조회, 출처·초안·버전 참조 계약을 맞춘다.
- [ ] 011의 평가 방식으로 추출과 엔티티 연결, 송신 안전성, 초안 적용·저장 경로를 검증하고 결과를 기록한다.
