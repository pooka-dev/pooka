# 261125_002_sqlite-desktop-storage 야간 진행 결과

2026-11-26 · 데스크톱 SQLite와 파일 저장 · [작업 문서](../../progress/261125_002_sqlite-desktop-storage.md)

## 결과

코드 변경은 없다. 열린 항목 10건을 기존 테스트와 대조했다(서브에이전트 조사 후 해당 테스트 실행, 모두 통과).

| 항목 | 기존 근거 | 빠진 부분 |
| --- | --- | --- |
| 46 초기화·업그레이드 | `test_migrations::test_upgrade_head`, `::test_existing_sqlite_conversation_survives_upgrade` | 설치본의 첫 실행·버전 업데이트 |
| 47 재시작 후 조회 | `test_sqlite_storage::test_restart_preserves_message_and_tool_result_and_foreign_keys_cascade` | 한글 파일명과 파일 바이트의 재시작 후 조회 |
| 48 사용량 반영 | `test_sqlite_growth_quota_*`(DB+파일 합계) | 종류별 사용량, 재시작 후 상한 유지 |
| 49 상한·디스크 부족·동시 저장 | 할당량 차단, `test_monitoring::test_concurrent_reservations_and_existing_files` | 실제 디스크 부족, 수동·예약 동시 저장 |
| 50 낮은 상한 적용 | 낮은 상한에서 조회·삭제 | 내보내기, 사용자 정리, 공간 확보 후 재개 |
| 51 대화 삭제 정리 | `test_document_workflow::test_delete_room_preserves_other_rooms_inputs_and_cleans_only_its_files` | 추출물·캐시 경로, 사용량 감소 |
| 52 삭제·외래키·동시 쓰기·접근 제한 | `test_simultaneous_writes_to_sqlite_file_complete`, 다른 사용자 404 | OS 파일 권한(데스크톱 런타임에서 설정) |

## 결정 필요

- 없음.

## 건너뜀

- 46·58의 설치본 신규 설치·업그레이드·삭제 검증은 설치본이 필요하다.
- 56·57의 복구 절차·여유 공간 기록은 문서 작업이다. 실제 복구 절차를 확인하지 않은 채 작성하면 근거 없는 절차가 되므로 쓰지 않았다.
- 47~51의 빠진 부분은 테스트 추가로 메울 수 있지만, 저장 정책(종류별 사용량 정의, 내보내기 형식)을 먼저 정해야 해서 이번 범위에서 제외했다.
