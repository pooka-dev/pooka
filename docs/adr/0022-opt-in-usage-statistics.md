# ADR 0022 · 선택형 사용 통계(GA4 Measurement Protocol)

2026-12-02 · 채택 · [ADR 0001](0001-local-only-runtime.md)에 예외 하나를 더한다

## 맥락

사용자가 쿠키 동의와 연결한 GA 트래킹을 원했고, 앱 안 사용도 고려하라고 했다. 지금 상태는 다음과 같다.

- 앱에는 분석 코드가 없다.
- Electron은 앱 주소 밖의 모든 요청을 취소하고, Next CSP도 외부 스크립트를 막는다.
- ONNX와 Next 원격 측정은 일부러 꺼 두었다.
- 쿠키 배너는 웹 화면에만 보이고, 분석 토글이 켜진 상태로 시작해 유효한 동의가 아니었다.

프로젝트가 직접 정한 제3자 자동 전송은 이번이 처음이다. [계획과 독립 검토](../plans/agent-browser-and-usage-analytics.md)

## 선택지

1. 앱 화면에 gtag 또는 GTM을 넣는다. 인증 토큰이 있는 화면에서 외부 스크립트가 실행되고 Electron·CSP 경계를 열어야 한다.
2. 사용 통계를 두지 않는다.
3. 앱 화면은 그대로 두고, 동의한 설치에서만 백엔드가 허용 목록의 이벤트를 GA4 Measurement Protocol로 보낸다.

## 결정

3번을 채택한다.

**동의와 식별자**

- 동의는 계정이 아니라 **설치** 단위다. 앱 데이터 폴더 `analytics.json`에 `consent`, 무작위 `client_id`, 결정 시각을 둔다.
- 기본은 미정이며, 미정이나 거부 상태에서는 아무것도 보내지 않는다.
- 철회하면 대기 중인 전송을 버리고 `client_id`를 지운다. 다시 켜면 새 ID로 시작한다.

**동의 위치와 안내**

- 설정 → **앱 정보와 저장 공간**의 **사용 통계** 스위치와 시작 가이드 마지막 단계의 선택 체크박스다(2026-12-11 위치 정정, 처음에는 설정 → 실행 환경에 있었다). 체크박스는 기본 해제다.
- 문구에 보내는 항목, 보내지 않는 항목, Google(미국)이 접속 IP를 볼 수 있다는 점, 철회 후에도 이미 보낸 데이터는 Google 정책을 따른다는 점을 적는다. 2026-12-11부터 보내는 항목에 확장 기능 종류별 연동·사용(실행기별), 결과물 내보내기 형식, 권한 단계, 워크스페이스 폴더 종류를, 보내지 않는 항목에 확장·연결·플러그인의 이름과 주소, 폴더 경로를 더했다.

**이벤트**

- 보내는 이벤트는 `app_open`, `page_view`, `runner_connected`, `api_runner_connected`(공급자 이름만, [ADR 0028](0028-api-key-chat-runners.md)), `attachment_added`, `agent_page_read`, `document_approved`, `schedule_created`뿐이다. 값은 각각 정해진 목록이나 짧은 버전 문자열만 받는다(2026-12-11에 아래 확장 기능 이벤트 5개를 더했다).
- 2026-12-11부터 확장 기능 이벤트 5개를 더했다. 값은 아래 목록뿐이고 확장·연결·플러그인·스킬의 이름, 명령, 주소, 호스트, 폴더 경로, 개수와 동기화 폴더 여부는 보내지 않는다.
  - `extension_added` `kind`(`skill`·`local_connector`·`remote_connector`·`plugin`), `via`(`discovered`·`single_box`·`plugin_import`). 플러그인은 안의 스킬·연결을 따로 세지 않고 한 건으로 센다
  - `extension_used` `kind`(`skill`·`bundled_tool`·`browser`·`local_connector`·`remote_connector`·`artifact`), `engine`(`claude`·`codex`·`agy`·`anthropic`·`openai`·`google`). 도구가 실제로 실행될 때 센다(거절·차단은 세지 않음)
  - `artifact_exported` `format`(`md`·`html`·`mmd`·`svg`·`docx`·`xlsx`·`pptx`·`txt`·`jsx`)
  - `permission_level_set` `level`(`1`~`5`), `scope`(`default`·`chat`). 이전과 다른 값으로 저장할 때마다
  - `workspace_folder_chosen` `target`(`chat_default`·`chat_custom`·`default_root`)
  - `extension_added`·`extension_used`·`artifact_exported`·`workspace_folder_chosen`은 앱 실행 한 번에 같은 값 조합을 처음 한 번만 보낸다. 전송 큐에 넣은 조합만 메모리에 기록하고 사용 통계를 끄면 비운다
  - 동의 기록(`analytics.json`)에 문구 버전 `scope`를 둔다. 2026-12-11 이후 동의는 `2`, 그 전 동의(값 없음)는 `1`이다. 확장 이벤트는 `2`에서만 보낸다. `1`인 설치는 앱 화면에 늘어난 항목 알림이 닫을 때까지 남고, 닫거나 **설정 열기**를 누르면 `2`가 된다(그 전의 확장 이벤트는 대기시키지 않고 버린다). 기존 이벤트 8개는 버전과 관계없이 보낸다
- `page_view`는 서버가 아는 경로 템플릿(`/chat`, `/chat/:room`, `/settings/runtime` 등)으로만 바꿔 보낸다. 원래 경로·쿼리·방 ID는 보내지 않는다. 2026-12-10부터 설정 경로 목록에 `/settings/browser`·`/settings/documents`·`/settings/masking`·`/settings/app`을, 2026-12-11부터 `/settings/extensions`를 더했다. 채팅 위에 여는 설정은 경로가 바뀌지 않아 `page_view`를 보내지 않고, `?settings=` 쿼리도 보내지 않는다. [경로 목록](../../backend/app/services/analytics.py)
- 메시지, 파일 이름, 주소, 방 제목, 계정 정보는 보낼 수 없다.
- 실행기·첨부·페이지 읽기·문서·예약 이벤트와 확장 기능 이벤트 5개는 백엔드에서 만든다. 모든 이벤트에 `session_id`와 `engagement_time_msec`를 넣는다.

**설정과 전송**

- 측정 ID와 Measurement Protocol API secret은 정식 패키지 빌드에서만 `POOKA_ANALYTICS_MEASUREMENT_ID`·`POOKA_ANALYTICS_API_SECRET`로 `runtime/analytics.json`에 넣는다.
- 앱이 이 파일을 백엔드 환경으로 넘긴다. 파일이 없는 빌드(개발, `-test` 설치 파일)는 전송도 동의 UI도 없다.
- 전송은 백그라운드 큐가 최대 20개씩 묶어서 하며, 실패해도 앱 동작에 영향을 주지 않는다.

## 영향

- 앱에 든 API secret은 추출될 수 있어 위조 이벤트를 막지 못한다. 통계는 참고용이다.
- 웹 쿠키 배너의 분석 토글은 꺼진 상태로 시작한다. 랜딩 저장소(`pooka-landing`)의 GTM 동의 배너는 별도 작업으로 남는다.
- 새 API는 `GET·PUT /analytics`와 `POST /analytics/page-views`다. 2026-12-11부터 `POST /analytics/scope-notice`(늘어난 항목 알림을 본 것으로 기록)를 더했고 `GET /analytics`가 `scope_notice`를 알려 준다.
