# 예약 하루 보기와 회차 데이터 계약

**설계 상태** 초안 · BE 협의 전 · 2026-11-26 · [예약 설계 목록](README.md)

예약을 여러 개 운영하는 사용자가 오늘 또는 고른 날의 회차를 시간 순서로 보고, 확인이 필요한 회차를 같은 자리에서 연다. 하루 타임라인, 회차 이력 막대, 회차 과정, 날짜 선택, 상대 시각과 상태 칩이 같은 BE 응답을 쓰도록 필드와 상태 값을 정한다. 이 문서는 FE와 BE가 계약을 맞추는 기준이다. [만들기](create.md) · [실행 기록과 회차](runs.md) · [디자인 기준서 8절](../design-system/README.md#8-예약-회차와-복귀)

## 사용자와 성공 조건

거래처 포털 가격표, 입찰 공고, 공급사 공지를 각각 다른 방에서 예약해 둔 사용자다. 아침에 모든 방을 열지 않고 오늘 회차 중 로그인 대기·실패·놓침을 찾는다. 회차를 열면 멈춘 단계, 그 순간의 스크린샷, 추정 원인과 다음 행동이 한 패널에 있다. 같은 회차를 재개해도 새 회차는 생기지 않는다.

## 화면 부품과 필요한 데이터

부품은 [디자인 기준서](../design-system/README.md)의 v2 크기와 4절 처리를 따른다. 외부 레지스트리에서 가져온 부품은 pooka 토큰과 한국어 문구로 고쳐서 쓴다.

| 부품 (참고) | 사용자가 보는 것 | 필요한 필드 | 현재 BE로 가능한가 |
| --- | --- | --- | --- |
| 하루 타임라인 ([abui Timeline](https://www.abui.io/blocks/timeline)) | 예약 규칙을 행으로, 그날의 회차를 시간 격자의 칸으로 놓는다. 현재 시각 선, 칸 안의 상태 칩과 이름. | 모든 방의 규칙과 방 이름, 기간 안의 예정·실제 회차, 회차의 예정 시각·시작·종료·상태 | 아니다. 방별 목록과 다음 예정 시각 하나만 있다. G1–G3 |
| 날짜 선택 ([Kibo Mini Calendar](https://www.kibo-ui.com/components/mini-calendar)) | 5일 묶음에서 날을 고른다. 날짜마다 확인 필요 회차 수를 표시한다. | 날짜별 회차 수와 확인 필요 수 | 아니다. G2 |
| 회차 이력 막대 ([8starlabs Status Monitor](https://ui.8starlabs.com/docs/components/status-monitor)) | 최근 30–90회의 결과를 짧은 막대로 나열하고 성공 비율을 함께 쓴다. | 회차별 상태와 예정 시각 | 부분 가능. 최근 100건과 `created_at`이 있다. 상태 값 고정이 필요하다. G6 |
| 회차 과정 ([8starlabs Timeline](https://ui.8starlabs.com/docs/components/timeline)) | 포털 열기 → 읽기 → 비교 → 요약 → 저장 단계별 결과물, 처리 위치, 시각, 걸린 시간 | 회차의 단계 목록과 결과물 참조 | 아니다. G4 |
| 실패 근거 ([Kibo Image Zoom](https://www.kibo-ui.com/components/image-zoom)) | 멈춘 단계, 그 순간의 스크린샷 확대, VLM 추정 원인 | 멈춘 단계, 스크린샷 파일, 추정 문구와 근거 | 아니다. G5 |
| 상대 시각 ([8starlabs Relative Time](https://ui.8starlabs.com/docs/components/relative-time)) | `12분 전`, `내일 09:00`. 마우스를 올리면 규칙 시간대의 절대 시각 | ISO 시각과 규칙 시간대 | 가능. `next_due`, `created_at`, `timezone` |
| 상태 칩 ([Kibo Status](https://www.kibo-ui.com/components/status)) | 상태 문구와 아이콘, 상태색 10% 면 | 고정된 상태 코드 | 부분 가능. 코드가 `str`이라 목록이 흔들린다. G6 |

## 현재 BE 계약

경로 앞부분은 `/api/v1/conversations/{room}/monitors`다. 방 하나의 예약만 다룬다. [라우트](../../backend/app/api/routes/v1/monitors.py) · [스키마](../../backend/app/schemas/monitor.py) · [모델](../../backend/app/db/models/monitor.py) · [일정 계산](../../backend/pipeline/schedule/)

| 호출 | 응답과 의미 |
| --- | --- |
| `GET ""` | `MonitorView[]`. 규칙 정의(`name`, `url`, `selector`, `at_time` `HH:MM`, `weekday` 0=월요일, `interval_minutes`, `timezone` IANA 기본 `UTC`, `summary_engine`, `allow_external`, `response_scope`, `account`)와 `enabled`, `next_due`(UTC), `missed_count`, `last_status` |
| `POST "/schedule-intent"` | 방 소유자가 `text`와 선택적인 IANA `timezone`(기본 `UTC`)을 보낸다. 분 간격·매일·매주 한 요일을 인식해 `interval_minutes`, `timezone`, `at_time`, `weekday`를 반환한다. 모호하거나 지원하지 않는 주기는 `200`과 `null`, 잘못된 시간대는 `422`다. |
| `POST "/schedule-detection"` | `status`로 일반 대화, 주기 확인, 해석한 주기, 단발 알림(`unsupported_once`)을 구분한다. 단발 알림은 `recurrence: null`이다. |
| `POST "/proposals"` | 예약안과 만료 시각, 서버가 계산한 다음 실행 예상(`next_due`)을 반환한다. 체크리스트는 `task.kind = checklist`와 순서가 있는 `items`를 저장한다. 확인 전에는 실행되지 않는다. |
| `POST "/proposals/{proposal_id}/confirm"` | 미리 본 첫 실행 시각을 그대로 등록한다. 그 시각이 이미 지나면 규칙을 생성하지 않고 409와 `SCHEDULE_REVIEW_REQUIRED`를 반환한다. 이미 확정한 요청을 재전송하면 같은 규칙을 돌려준다. |
| `GET "/posts"` | 방 소유자에게 최근 로컬 예약 게시물 최대 30개를 시간순으로 돌려준다. 방 대화는 같은 메시지 ID를 한 번만 표시한다. |
| `PATCH "/{rule_id}/runs/{run_id}/checklist/{index}"` | `{"checked": true}` 또는 `false`로 해당 회차의 0부터 시작하는 항목 하나만 갱신한다. 성공은 204다. |
| `POST ""` | URL·읽을 범위·주기가 포함된 `MonitorInput`으로 규칙을 등록한다. 미리보기 요청은 규칙이나 회차를 저장하지 않는다. |
| `GET "/{rule_id}/history"` | `RunView[]` 최근 100건, 최신순. `id`, `status`, `created_at`, `summary`, `source_url`, `source_file_id`. `CHECKLIST_POSTED` 회차에는 확인 상태 `checklist: [{label, checked}]`가 들어가고 기존 회차는 빈 배열을 받는다. |
| `POST "/{rule_id}/{action}"` | `action`은 `run`, `resume`, `confirm`, `skip`, `cancel`. 갱신된 `MonitorView` |
| `PATCH "/{rule_id}"`, `DELETE "/{rule_id}"` | 규칙 수정·삭제. 시간 변경은 이후 모든 회차에 적용된다 |

회차 키 `occurrence`는 모델에만 있고 응답에는 없다. 정시 회차는 예정 시각 ISO, 놓친 회차는 `missed:<ISO>`, 수동 실행은 `manual:<uuid>`다. 매일·매주 예약은 규칙 시간대에서 계산하고 서머타임 전환을 처리한다. FE가 이 계산을 다시 구현하지 않도록 기간 조회를 BE가 맡는다.

### 상태 값

BE 예약 서비스가 실제로 쓰는 값과 FE 라벨을 맞춘 표다. FE의 기존 라벨은 [예약 패널](../../frontend/src/components/workbench/monitor-panel.tsx)에 있다. 묶음은 하루 타임라인과 예약 목록의 정렬·필터 기준이다.

| 코드 | 묶음 | 칩 | 문구 |
| --- | --- | --- | --- |
| `CHECKLIST_POSTED` | 완료 | 성공 | 체크리스트 게시 |
| `WAITING_AUTH` | 확인 필요 | 주의 | 로그인 대기 |
| `SKIPPED_MISSED` | 확인 필요 | 주의 | 놓친 예약 건너뜀 |
| `EXPIRED` | 확인 필요 | 주의 | 확인 시간 만료 |
| `INCOMPLETE`, `SCOPE_MISMATCH` | 확인 필요 | 주의 | 읽기 범위 확인 필요 |
| `BROWSER_MISSING` | 확인 필요 | 오류 | ego-lite 설치 필요 |
| `BROWSER_ERROR` | 확인 필요 | 오류 | 브라우저 연결 오류 |
| `STORAGE_FULL` | 확인 필요 | 오류 | 저장 한도 도달 |
| `SUMMARY_FAILED` | 확인 필요 | 오류 | 변경분 요약 실패 |
| `EXTERNAL_CONSENT_REQUIRED` | 확인 필요 | 주의 | 전송 확인 필요 |
| `RULES_ONLY_FREE_TEXT` | 확인 필요 | 주의 | 기기 내 요약 필요 |
| `SUMMARY_LEASE_SHORT`, `SUMMARY_REVOKED` | 확인 필요 | 주의 | 요약 시간 부족 · 요약 설정 변경으로 중단 |
| `OCR_MISSING`, `PROTECTION_BLOCKED` | 확인 필요 | 오류 | 로컬 OCR 설치 필요 · 개인정보 검사로 중단 |
| `OCR_UNCERTAIN` | 확인 필요 | 주의 | 이미지 판독 결과 확인 필요 |
| `QUEUED`, `RUNNING`, `SUMMARIZING` | 진행 중 | 중립 | 실행 대기 · 페이지 확인 중 · 변경분 요약 중 |
| `CHANGED`, `BASELINE_SAVED`, `COLLECTED` | 완료 | 성공 | 변경 감지 · 기준 페이지 저장 · 수집 완료 |
| `SKIPPED_NO_CHANGE` | 완료 | 중립 | 변경 없음 |
| `READY`, `CANCELLED` | 예정 | 중립 | 예약 대기 · 취소 |

마지막 다섯 줄은 캔버스 판독과 변경분 요약에서 난 예외 코드가 그대로 회차 상태가 된 값이다. 그래서 상태 목록이 예외 코드에 따라 늘어난다. BE에 확인할 차이가 있다. `SCOPE_MISMATCH`와 위 예외 코드 중 `EXTERNAL_CONSENT_REQUIRED`, `RULES_ONLY_FREE_TEXT`, `SUMMARY_LEASE_SHORT`, `SUMMARY_REVOKED`는 기존 예약 패널에 라벨이 없어 코드가 그대로 보인다. `CANVAS_READY`는 캡처 중간값으로 보이며 응답에 나오는지 확인한다. 기존 패널의 `DRAFT_READY`, `FAILED`, `PAUSED`, `CANCELED`는 예약 서비스에서 찾지 못했다. 다른 경로의 값인지, 지울 값인지 정한다.

`EXTERNAL_CONSENT_REQUIRED`는 외부 요약 엔진을 고른 규칙에 전송 동의가 없을 때 아무것도 보내지 않고 멈춘 회차다. 하루 타임라인과 목록에서 `전송 확인 필요`로 보이고, 회차 패널은 공급자·발신 범위(`검사한 변경분`)·목적지를 보여 주고 그날의 외부 요약 동의로 이어진다. 동의는 규칙 시간대의 같은 날짜에만 유효하다(구현 전, 현재는 규칙의 `allow_external` 불리언). 날짜가 바뀐 뒤 첫 외부 요약 회차도 이 상태로 멈춘다. 채팅의 `이번만 전송` 동의는 예약으로 이어지지 않는다. [동의 정책](runs.md#네-가지-정책을-ui에-반영하는-방법) [디자인 기준서 6절](../design-system/README.md#6-외부-전송과-보호)

## BE에 제안하는 추가

번호는 FE 코드와 문서에서 같은 이름으로 쓴다. 제안 필드는 FE 타입에 `proposed`로 표시하고, BE가 받아들이면 표시를 지운다. [FE 계약 타입](../../frontend/src/lib/schedule/contract.ts)

| 번호 | 필요한 화면 | 제안 | BE 전까지 FE 처리 |
| --- | --- | --- | --- |
| G1 | 하루 타임라인, 예약 작업 목록 | `GET /api/v1/monitors`: 사용자의 모든 방 규칙에 `room: {id, title}`를 붙인 `MonitorView[]`. `group` 필터(`attention`, `running`, `scheduled`, `done`) | 방마다 목록을 불러 합친다 |
| G2 | 하루 타임라인, 날짜 선택 | `GET /api/v1/monitors/occurrences?from=&to=`: 기간 안의 회차 `ScheduleOccurrence[]`. 예정만 있는 회차는 `run_id: null`, `status: "PLANNED"` | 오늘의 `next_due`와 이력만 표시한다 |
| G3 | 하루 타임라인, 회차 이력 | `RunView`에 `occurrence`, `planned_at`, `started_at`, `finished_at` 추가 | 칸 폭을 고정하고 `created_at`을 예정 시각으로 쓴다 |
| G4 | 회차 과정 | `GET .../{rule_id}/runs/{run_id}`: `RunDetail`에 단계 `steps[]` (`key`, `status`, 시각, 처리 위치, 결과물 파일, 모델 호출 수) | 과정 탭을 감춘다 |
| G5 | 실패 근거 | `RunDetail.failure`: 멈춘 단계, 스크린샷 파일, 캡처 시각, 추정 `guess`(문구·근거·엔진·이 PC 처리 여부). 추정은 상태를 바꾸지 않는다 | 상태 문구와 요약만 표시한다 |
| G6 | 상태 칩, 이력 막대, 필터 | `last_status`와 `RunView.status`를 `Literal`로 고정하고 위 표와 같은 목록을 OpenAPI에 노출 | 위 표로 매핑하고 모르는 코드는 중립 칩과 원래 코드로 보인다 |
| G7 | 하루 타임라인에서 시간 옮기기 | 1차 범위에서는 하지 않는다. 한 회차만 옮기려면 `POST .../occurrences/{occurrence}/reschedule`이 필요하다 | 시간 변경은 기존 수정 폼에서 규칙 전체에 적용한다 |
| G8 | 회차 이력 막대 90칸 | `history?limit=&before=` 페이지 | 최근 100건을 쓴다 |

### 제안 응답 예시

```json
{
  "rule_id": "6f1c…",
  "room": { "id": "b2e0…", "title": "주간 업무 정리" },
  "occurrence": "2026-11-26T00:30:00+00:00",
  "planned_at": "2026-11-26T00:30:00+00:00",
  "timezone": "Asia/Seoul",
  "run_id": "9a77…",
  "status": "SUMMARIZING",
  "started_at": "2026-11-26T00:30:04+00:00",
  "finished_at": null
}
```

```json
{
  "id": "9a77…",
  "status": "CHANGED",
  "occurrence": "2026-11-19T00:30:00+00:00",
  "steps": [
    { "key": "open", "status": "done", "started_at": "…", "finished_at": "…", "location": "device", "outputs": [{ "kind": "screenshot", "file_id": "…", "label": "가림 적용" }], "model_calls": 0 },
    { "key": "summarize", "status": "done", "started_at": "…", "finished_at": "…", "location": "external", "outputs": [{ "kind": "summary", "file_id": null, "label": "변경 3행" }], "model_calls": 1 }
  ],
  "failure": null
}
```

단계 `key`는 `open`, `read`, `compare`, `summarize`, `save`다. 단계 `status`는 `done`, `running`, `stopped`, `skipped`, `pending`이다. `location`은 `device` 또는 `external`이고, 외부일 때 목적지는 기존 발신 동의 기록과 연결한다. [보호 실행 사양](../../docs/specs/protected-runtime.md)

## 상태와 복귀

| 상태와 진입 조건 | 표시할 문구와 가능한 행동 | 전환 뒤 보존할 값과 돌아갈 곳 |
| --- | --- | --- |
| 하루 타임라인에서 확인 필요 칸을 연다 | 회차 패널에 상태, 멈춘 단계, 다음 행동 하나 | 고른 날짜와 가로 스크롤 위치. 패널을 닫으면 그 칸으로 초점이 돌아온다 |
| 로그인 대기 회차를 재개한다 | `resume`. 같은 `occurrence`의 회차가 이어진다 | 새 회차 0건. 칸의 상태만 진행 중으로 바뀐다 |
| 놓친 회차가 여러 개다 | `run`(한 번 확인) 또는 `skip`. 묶음으로 한 번만 실행한다 | 놓친 칸은 `missed:` 회차로 남는다 |
| 기간 조회 실패 | 마지막으로 받은 날의 칸과 `다시 불러오기` | 고른 날짜 |

## 결정과 열린 질문

- **시간 옮기기:** abui처럼 칸을 끌어 옮기는 동작은 1차에서 뺀다. 규칙 전체가 바뀌는지 한 회차만 바뀌는지 화면에서 구분하기 어렵고, 키보드 대안도 필요하다. G7이 정해지면 다시 본다.
- **표시 시간대:** 칸과 상대 시각은 규칙 시간대로 그린다. 기기 시간대와 다르면 행 이름 옆에 시간대를 쓴다. 새 규칙의 기본 시간대는 [열린 질문](README.md#열린-질문)이다.
- **칸 길이:** `started_at`·`finished_at`이 없으면 최소 폭으로 그린다. 예정 시각이 칸의 왼쪽 끝이다.
- **추정 보관:** VLM 추정과 실패 스크린샷의 보관 기간과 `행동 화면 보관` 설정과의 관계는 [실행 기록 설계](runs.md#네-가지-정책을-ui에-반영하는-방법)에서 정한다. 화면 보관은 기본 켬, 7일이다.

## 검증과 구현 인계

| 시작 조건 | 검토자가 수행할 행동 | 성공 기준 |
| --- | --- | --- |
| 세 방에 매일·매주·분 간격 예약이 있다 | 오늘 하루 타임라인을 연다 | 방을 열지 않고 세 규칙의 오늘 칸이 규칙 시간대 기준 시각에 보인다. 서머타임 전환일에도 BE가 준 `planned_at`과 같다 |
| 로그인 대기 회차가 있다 | 칸을 열고 재개한다 | 같은 `occurrence`로 이어지고 새 회차 0건 |
| 알 수 없는 상태 코드가 온다 | 목록과 칸을 본다 | 중립 칩과 원래 코드가 보이고 화면이 깨지지 않는다 |
| 실패 회차가 있다 | 회차 과정을 연다 | 멈춘 단계, 스크린샷, `VLM 추정` 표시가 있고 상태는 `실패` 계열 코드 그대로다 |

FE는 [계약 타입과 변환](../../frontend/src/lib/schedule/)을 기준으로 개발 갤러리에서 합성 데이터로 부품을 먼저 만든다. BE는 G1–G6의 수용 여부와 필드 이름을 이 문서에 회신한다.
