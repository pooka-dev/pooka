---
id: 261125_002_sqlite-desktop-storage
date: 2026-11-25
task: sqlite-desktop-storage
epic: 2611-desktop-first
status: progress
started-at: 2026-11-25
related-code:
  - backend/app/core/config.py
  - backend/app/db/session.py
  - backend/app/db/models
  - backend/alembic
  - backend/app/services/file_storage.py
  - backend/app/services/office/workspace.py
spec: [docs/specs/desktop-runtime.md]
adr: docs/adr/0001-local-only-runtime.md
review: 2026-11-25 독립 통합 검토와 회귀 검사, 외부 환경 검증 범위는 본문 참조
acceptance:
  - 대화, 도구 호출, 첨부 원본과 결과물이 재시작 후 유지된다
  - 사용자 저장 한도와 항목별 사용량을 설정에서 확인한다
  - 용량 부족과 동시 저장을 처리하고 기존 원본과 확정본을 보존한다
  - 로컬 접근 권한과 삭제 동작을 검증한다
links: [261125_001_electron-local-runtime, 261125_004_macos-desktop-release, 261125_015_local-only-runtime]
---

# 데스크톱 SQLite와 파일 저장

## 목표

단일 사용자 데스크톱 앱이 SQLite와 앱 데이터 폴더에 기록과 파일을 보관한다. 사용자는 앱에 허용할 로컬 저장 용량을 정하고 항목별 사용량을 본다. [DB 설정](../../../backend/app/core/config.py) · [비동기 DB 세션](../../../backend/app/db/session.py) · [파일 저장](../../../backend/app/services/file_storage.py)

## 범위

- 대화·설정·페이지 목록·예약과 실행 이력, 파일의 위치·크기·버전 관계와 현재 확정 버전은 SQLite에 둔다. 원본 첨부·추출물·초안·확정본·웹 스냅샷·미리보기는 앱 데이터 폴더의 파일이다. 실행 중 치환에 쓰는 금고는 RAM에 두고, 파일 사본을 복원하는 대응표는 방 단위로 기기에 암호화해 보관한다. [실행 금고](../../../docs/adr/0004-outbound-privacy-boundary.md) · [파일 사본 금고](../../../docs/adr/0008-file-pseudonym-copies.md)
- 방별 보호 열 정책은 시트·열 식별자와 헤더 판별 기준으로 저장한다. 사용자가 재사용을 승인한 별칭은 방·대상 유형·기준표 범위와 로컬 대상 ID에 연결한다. 기준표가 바뀌어 연결이 불분명하면 재확인하고, 사용자가 별칭과 보호 규칙을 수정·삭제할 수 있다. [L2와 L6 계획](../agent-pipeline.md#여섯-계층의-책임과-평가-목표)
- 앱이 직접 관리하는 데이터 파일을 공통 한도에 포함한다. 내보낸 파일과 브라우저·CLI·모델 실행기가 자체 관리하는 폴더는 해당 프로그램의 범위다.
- 한도를 넘기거나 디스크가 부족하면 용량을 늘리는 새 저장을 멈추고 원인과 정리 방법을 표시한다. 한도를 현재 사용량보다 낮춰도 기존 원본·확정본·이력을 보존하고 조회·내보내기·사용자 정리를 제공한다.
- 설치본의 신규 설치·업그레이드·삭제 검증은 [004](261125_004_macos-desktop-release.md)에서 한다.

## 완료 조건

- [ ] 대화·도구 결과·한글 파일명·원본·생성 파일을 저장하고 앱 재시작 후 동일하게 조회한다.
- [ ] 원본, 여러 버전의 결과물, 웹 스냅샷과 미리보기를 사용량에 반영한다. 상한 변경은 재시작 후에도 적용된다.
- [ ] 상한 도달과 실제 디스크 부족, 수동·예약 작업의 동시 저장을 검증한다. 일부만 저장되거나 실패해도 이전 확정본과 마지막 성공한 웹 스냅샷을 조회할 수 있다.
- [ ] 현재 사용량보다 낮은 상한을 적용한 뒤 조회·내보내기와 사용자 선택 정리를 검증한다. 공간을 확보하면 새 저장을 재개한다.
- [ ] 대화 삭제 시 앱이 보관한 원본 첨부, 추출물, 버전 파일과 캐시를 저장 경로별로 정리하고 사용량에 반영한다.
- [ ] 삭제, 외래키, 날짜 값과 동시 쓰기 결과를 확인한다. 로컬 대화와 파일의 접근 제한을 검증한다.
- [ ] SQLite와 앱 데이터 폴더의 초기화·업데이트·복구 절차, 사용량 계산 범위와 임시 저장·DB 작업에 필요한 여유 공간을 기록한다.
- [ ] 시험 방에 장부와 합성값 하나를 가린 TXT 사본을 마련해 방 ID·장부 해시를 기록한다. 앱을 종료하고 전체 데이터 폴더를 백업한다. 같은 방에서 기존 값과 새 값을 함께 가린 두 번째 사본을 내보낸다. 두 사본을 따로 보관해 백업 시점과 최신 시점의 대응표로 각각 복원한다. 첫 사본은 양쪽에서 원본과 일치하고, 두 번째 사본은 옛 대응표에서 1개 복원·1개 미해결, 최신 대응표에서 2개 복원·미해결 0개여야 한다. [합성 견본](../evidence/261127-planning-depth/test_file_and_scope.py) · [Mac 설치본 복구 시험 029](../../2611-release-macos/pending/261127_029_update-recovery.md#완료-조건)

## 최종 사양

- SQLite·WAL·SHM과 관리 파일 크기, 남은 디스크, 사용자 한도를 방 작업에서 확인한다. 업로드와 초안·근거 파일은 같은 저장 경로를 쓴다. [사용 사양](../../../docs/specs/desktop-runtime.md#저장과-통신)
- 파일 쓰기 공간을 예약한다. DB 롤백이나 방 삭제 때 아직 필요한 파일은 보존한다.
- SQLite 쓰기 트랜잭션의 첫 변경에서 남은 기기 저장량으로 페이지 할당을 제한한다. 조회는 용량 스캔을 하지 않는다.
- 수동 작업과 예약 실행은 같은 저장 검사를 쓴다.

## 예외 케이스

- 한도를 넘는 큰 채팅 삽입을 거절한 뒤에도 원래 기록을 읽고 지울 수 있다.
- 체크포인트의 물리 저널에는 일시적 여유 공간이 필요하다.
- 임시 파일 저장과 SQLite 기록 사이에 실패하거나 앱이 끝나면 이전 결과를 보존하고 불완전한 기록과 파일을 정리한다.

## 결정

- 종류별 사용량의 정의와 내보내기 형식은 아직 정하지 않았다. 이 둘을 정해야 재시작 후 한글 파일명 조회, 종류별 사용량, 낮은 상한의 내보내기 테스트를 추가할 수 있다.
- 복구 절차와 여유 공간 기준은 실제 복구를 확인한 뒤 기록한다.

## 검증

- 실제 SQLite에서 재시작, 외래키와 동시 쓰기, 용량을 현재 사용량 아래로 줄인 뒤 원본 보존, 트랜잭션·세이브포인트 롤백을 회귀 검사했다. [검증 범위](../../../docs/known-limitations.md)
- 열린 항목과 기존 테스트의 대응(2026-11-26 대조, 해당 테스트 통과):

  | 항목 | 기존 근거 | 빠진 부분 |
  | --- | --- | --- |
  | 초기화·업그레이드 | `test_migrations::test_upgrade_head`, `::test_existing_sqlite_conversation_survives_upgrade` | 설치본의 첫 실행·버전 업데이트(004) |
  | 재시작 후 조회 | `test_sqlite_storage::test_restart_preserves_message_and_tool_result_and_foreign_keys_cascade` | 한글 파일명과 파일 바이트 |
  | 사용량 반영 | `test_sqlite_growth_quota_*`(DB+파일 합계) | 종류별 사용량, 재시작 후 상한 유지 |
  | 상한·디스크 부족·동시 저장 | 할당량 차단, `test_monitoring::test_concurrent_reservations_and_existing_files` | 실제 디스크 부족, 수동·예약 동시 저장 |
  | 낮은 상한 | 낮은 상한에서 조회·삭제 | 내보내기, 사용자 정리, 공간 확보 후 재개 |
  | 대화 삭제 정리 | `test_document_workflow::test_delete_room_preserves_other_rooms_inputs_and_cleans_only_its_files` | 추출물·캐시 경로, 사용량 감소 |
  | 삭제·외래키·동시 쓰기·접근 제한 | `test_simultaneous_writes_to_sqlite_file_complete`, 다른 사용자 404 | OS 파일 권한 |
