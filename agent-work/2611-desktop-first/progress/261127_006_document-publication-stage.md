---
id: "261127_006_document-publication-stage"
date: "2026-11-27"
task: "document-publication-stage"
epic: "2611-desktop-first"
status: progress
started-at: "2026-11-27"
related-code:
  - backend/app/services/documents/workflow.py
  - backend/app/services/documents/facade.py
  - backend/app/repositories/document.py
  - backend/app/services/file_storage.py
spec: [docs/specs/document-review.md, docs/specs/desktop-runtime.md]
adr: docs/adr/0001-local-only-runtime.md
review: pending
acceptance:
  - 고정 초안과 기존 상태를 받아 게시·승인·반려·복원 전이를 독립 판정한다
  - 사용자 승인 전 확정본은 불변이고 승인 경합이나 재시도에서도 확정본 갱신은 최대 한 번이다
  - 용량·파일·DB 오류나 재시작 후 직전 확정본을 보존하고 해당 작업의 미등록 사본만 정리한다
links: [261125_002_sqlite-desktop-storage, 261125_016_document-contracts, 261125_025_agent-stage-apis, 261127_001_stage-ports-and-fixtures, 261127_005_document-proposal-stage, 261127_007_protected-workflow-integration]
---

# L6 문서 게시·승인·복구 단계

## 목표

제품 문서 서비스는 사용자 승인 때 SQLite의 확정본 포인터를 조건부로 바꾼다. 고정 초안과 명령을 받아 전이를 판정하는 로직, 승인 조건을 확인해 SQLite·파일에 적용하는 부분을 독립 테스트할 수 있게 분리한다. [현재 상태 전이](../../../backend/app/services/documents/workflow.py) · [조건부 갱신](../../../backend/app/repositories/document.py)

## 범위

- 포함. `backend/pipeline/publication/`에 상태·명령·시도·기준 버전으로 전이를 판정하는 단계 구현을 둔다. 애플리케이션 어댑터는 사용자·방 권한, 기준·초안 해시, 트랜잭션과 파일 정리를 담당한다. 검토가 필요한 초안의 명시적 확인은 제품 요청 계약을 따른다.
- 001 계약과 005가 발급할 고정 초안으로 평가 `/publication/transition`을 먼저 실행한다. 임시 SQLite와 작업 폴더에서 같은 판정을 제품 조회와 승인 API로 검증한다. [공용 포트](261127_001_stage-ports-and-fixtures.md) · [초안 계약](261127_005_document-proposal-stage.md)
- 전체 스토리지 한도 UX·플랫폼 운영은 기존 002에서, 외부 발신·단계 재생은 007에서 추적한다. 웹 회차 결과 게시와 문서 확정본 포인터는 각자의 저장 경계를 사용한다. [로컬 저장](261125_002_sqlite-desktop-storage.md) · [제품 조립](261127_007_protected-workflow-integration.md)

## 완료 조건

- [x] 검증된 초안을 준비한 뒤 조회하면 확정본 `V0`가 그대로다. 유효한 사용자 승인에서만 확정본과 실행 상태를 함께 갱신하고, 다른 버전이 현재본인 경우 과거 승인본의 복원은 바이트가 같은 새 버전을 만든다.
- [ ] 동일 초안 재승인과 두 초안의 동시 승인, 오래된 기준·변조 해시, 다른 방 조회, 반려 뒤 승인을 각각 시험한다. 중복 갱신은 없고 기존 충돌·권한 응답을 유지한다.
- [ ] 저장 한도, 파일 쓰기와 행 삽입 실패, 세이브포인트·외부 롤백·재시작에서 커밋된 포인터와 원본을 보존한다. 실패한 작업의 미등록 사본 이외의 파일은 건드리지 않는다.

- [ ] [Mac 출고 후보의 단일 XLSX 수락](../../../plans/zero-ui/simplification/artifact.md)은 장부의 기준판과 같은 요청의 최신 검토판·사본 ID·해시를 수락 시점에 대조한다. 이번 공지로 만든 사본이라면 같은 거래처·항목에서 수락 시 확인 시각에 유효한 최신 개정과 회차의 읽기 권한을 다시 확인한다. 카드가 열린 뒤 효력이 있는 정정이 확인되면 이전 사본으로 확정한 결과는 0건이어야 한다. 다른 거래처 또는 미래 적용 공지는 유효한 카드의 수락을 막지 않는다. [새 공지 자동 선택과 준비](../../../plans/zero-ui/simplification/artifact.md#새-공지-자동-선택과-준비) 두 창에서 한쪽이 정정한 뒤 옛 사본 적용 0건, 새 사본 확정 1건이다. 확정 응답이 유실됐을 때 재조회·재시도는 당시 확정 파일을 반환하고 새 버전을 만들지 않는다. [후보 인수 028](../../2611-release-macos/pending/261127_028_document-acceptance.md)

후속 제안으로 남긴 여러 파일 수락과 최초 업로드판 복원도 이 작업에서 추적한다. 여러 파일 수락을 채택하면 세 사본 중 마지막 저장 실패·버전 충돌 때 일부만 확정된 경우가 0건인지 확인한다. 최초 업로드판 복원은 지원을 결정한 뒤 첫 수락 직후의 동작을 검증한다. [후속 범위와 검증 사례](../../../plans/zero-ui/simplification/artifact.md#여러-파일을-한꺼번에-바꿔-달라고-했을-때)

## 체크리스트

- [x] `uv run --directory backend pytest tests/test_document_workflow.py tests/test_corpus_document_runtime.py tests/test_sqlite_storage.py tests/test_eval_stage_app.py`
- [ ] [TDD 사례](../agent-pipeline-tdd.md#l6-게시승인복구)의 `PUB-01`~`PUB-14`와 독립 설치·교체 결과를 기록한다.

## 모듈 검증 체크포인트

2026-11-27 02:21 KST

- 확인한 경로. 문서 상태 판정과 DB 적용을 나눴다. 경합·낡은 기준·버전 복원에서 확정본 보존을 확인했다.
- 다음 수용 기준. 전용 단계 HTTP와 독립 설치 조건은 열린 상태다.
- [설치·브라우저·HTTP 검증 보고서](../phase-1-2-e2e-report.md)
