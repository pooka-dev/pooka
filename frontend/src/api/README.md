# API 요청

`src/api`는 브라우저 측 엔드포인트 함수가 모이는 곳이다. 함수는 요청 경로와 메서드, 쿼리와 본문을 정하고 [공용 HTTP 전송](../lib/api-client.ts)을 사용한다. 성공하면 JSON을 파싱한 응답 전체를 기존 필드명과 중첩 구조로 반환한다. 실패 HTTP 응답은 `ApiError`로, 네트워크·JSON 파싱 오류는 원래 예외로 전파한다. 조회용 캐시나 화면에 필요한 값의 계산은 [도메인](../domain/README.md)에 있다.

| 함수 | 브라우저 요청 | 반환값 |
| --- | --- | --- |
| [`getHealth`](health.ts) | `GET /api/health` | `HealthResponse` |
| [`listConversations`](conversations.ts) | `GET /api/conversations?limit=<limit>` | `ConversationListResponse` 전체 (`items`, `total`) |
| [시작 가이드 완료](desktop-setup.ts) | `PATCH /api/users/me` | 완료 시각을 저장한 사용자 프로필 |
| [사용 통계](analytics.ts) | `GET`·`PUT /api/workbench/analytics`, `POST /api/workbench/analytics/scope-notice`, `POST /api/workbench/analytics/page-views` | 이 설치의 사용 가능 여부, 동의 상태, 늘어난 항목 알림을 볼 차례인지(`scope_notice`)와 그 기록 |
| [CLI 계정 연결](cli-accounts.ts) | `/api/workbench/runtime/cli-accounts/{codex\|claude}/login`의 `GET`·`POST`·`DELETE`, Claude 코드 `POST …/login/code`, 연결 해제 `DELETE …/{engine}` | 로그인 상태(`idle`·`waiting`·`connected`·`failed`), 로그인 페이지 주소와 실패 이유 |
| [실행 환경 점검](runtime-doctor.ts) | `GET /api/workbench/runtime/doctor` | `Doctor` 전체 (`runtimes`, `priorities`, `desktop`) |
| [실행기 기본 모델](default-models.ts) | `PUT /api/workbench/runtime/default-models/{engine}` (`{ model }`, `null`이면 자동) | 본문 없음(204) |
| [문서 도구 점검](document-tools.ts) | `GET /api/workbench/runtime/document-tools` | `DocumentToolList` 전체 (`items`: OfficeCLI·kordoc·Archify의 `state`·`enabled`·`installed`·`version`·`setting`·`install_target`, `total`) |
| [가명처리 확인](masking-preview.ts) | `POST /api/workbench/runtime/masking-preview` (`{ text }`, 4,000자까지) | 가명 문장 `masked`, `replacements`(가명·종류·원래 값·위치), `ner_enabled`, `limit` |
| [기본 브라우저](desktop-setup.ts) | `PATCH /api/users/me` (`{ monitor_browser }`) | 저장한 사용자 프로필 |
| [Chrome 업무 프로필 열기](browser-profiles.ts) | `POST /api/workbench/runtime/chrome-profile` | 열기 결과 |
| [API 키 실행기 토큰 사용량](token-usage.ts) | `GET /api/workbench/runtime/token-usage`, 방별 `GET …/runtime/rooms/{room}/token-usage` | `TokenUsageList` 전체 (`items`: 실행기별 응답 수·입력·출력·합계·캐시 토큰, `total`) |

| [장부 편집 요청](document-editor.ts) | 방의 XLSX 조회와 초안 생성 | 원문 셀·기준판·편집 리비전 또는 작업 응답 전체 |
| [문서 작업 발신](document-runs.ts) | `POST …/documents/runs/{run}/preview`·`/execute` (`allow_external`, `preview_id`, 남은 문장이 있으면 `review_confirmation`) | 미리보기 본문·해시·주소와 `confirmation`·`residual_text`, 또는 작업 응답 전체 |

상태·대화 수 조회는 대시보드에서 사용한다. `src/app/api`의 [Next.js Route Handler](../app/README.md)가 실제 브라우저 URL을 제공한다. 기존 파일 전송, 작업 공간과 일부 채팅 API의 현재 위치는 [공용 모듈](../lib/README.md)을 참조한다.
