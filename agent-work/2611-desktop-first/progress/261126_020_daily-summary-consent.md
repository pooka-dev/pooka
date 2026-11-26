---
id: "261126_020_daily-summary-consent"
date: "2026-11-26"
task: "daily-summary-consent"
epic: "2611-desktop-first"
status: progress
started-at: "2026-11-27"
related-code:
  - backend/app/db/models/monitor.py
  - backend/app/schemas/monitor.py
  - backend/app/services/monitoring/summary.py
  - backend/app/services/monitoring/service.py
  - frontend/src/components/workbench/monitor-panel.tsx
spec:
  - docs/specs/desktop-runtime.md
adr: docs/adr/0006-schedule-run-boundary.md
review: pending
acceptance:
  - 외부 요약 동의가 규칙 시간대의 같은 날짜에만 유효하다.
  - 날짜가 바뀐 뒤 첫 외부 요약 회차는 발신 0회로 `EXTERNAL_CONSENT_REQUIRED`에서 멈춘다.
  - 엔진·전송 대상·읽을 범위·계정 이름을 바꾸면 그날의 동의가 사라진다.
  - 방문 화면 보관이 기본으로 켜지고, 가림 실패·범위 이탈·인증 입력이 있는 회차는 이미지를 저장하지 않는다.
links:
  - 261125_010_chat-room-web-monitoring
---

# 예약 외부 요약의 하루 단위 동의와 방문 화면 기본 보관

## 목표

외부 요약을 쓰는 예약이 사용자의 확인 없이 계속 발신하지 않도록, 사용자가 하루에 한 번 보내는 대상을 확인하게 한다. 결과를 검토할 때 읽은 화면을 근거로 볼 수 있게 방문 화면 보관을 기본으로 켠다. [ADR 0006](../../../docs/adr/0006-schedule-run-boundary.md)

## 범위

- 포함
  - 지금은 예약 규칙의 불리언 `allow_external`([모델](../../../backend/app/db/models/monitor.py), [스키마](../../../backend/app/schemas/monitor.py))로 동의를 저장한다. 이를 확인 시각과 규칙 시간대의 날짜를 담는 동의 기록으로 바꾸는 Alembic 마이그레이션. 기존 `true`는 다음 첫 회차에서 다시 확인받는다.
  - 요약 준비와 발신 직전 재확인(`SUMMARY_REVOKED`)에서 동의 날짜 검사.
  - 예약 카드의 동의 만료 표시와 **오늘 외부 요약 허용** 버튼.
  - 방문 화면 수집(지금은 없음): 허용한 출처의 읽기 범위를 가린 이미지 캡처, 범위 이탈·인증 입력·가림 실패 시 저장 중단. [수집기](../../../backend/app/services/monitoring/read-page.mjs) · [설계](../../../plans/schedule/runs.md)
  - 방문 화면 보관 기본값 켬, 7일 보관, 저장 한도 반영.
- 후속
  - 회차 상세에서 방문 화면 재생 UI.

## 완료 조건

- [ ] 위 acceptance 4개를 백엔드 테스트로 고정한다(날짜 경계, 서머타임 전환 규칙 시간대 포함).
- [ ] 같은 날 두 번째 회차는 다시 묻지 않고 발신한다.
- [ ] 동의 없는 날의 회차는 외부 호출 없이 `EXTERNAL_CONSENT_REQUIRED`로 끝나고 직전 기준과 메시지를 유지한다.
- [ ] [데스크톱 사양](../../../docs/specs/desktop-runtime.md)의 예약 동의 문단을 갱신한다.
- [ ] 독립 리뷰.

## 체크리스트

- [ ] 마이그레이션은 `SQLITE_DB_PATH`를 임시 파일로 두고 업그레이드·다운그레이드를 확인한다.

## 메모

2026-11-26 사용자 결정: 예약 외부 요약 동의는 "1일 한 번", 방문 화면 보관 기본값은 켬. 하루의 기준은 규칙의 시간대(`timezone`)로 둔다. 확인 시각부터 24시간으로 할지 필요하면 구현 전에 다시 확인한다.

## 모듈 검증 체크포인트

2026-11-27 02:21 KST

- 확인한 경로. 규칙 시간대의 웹 요약 당일 동의와 목적지·범위 변경·만료를 확인했다.
- 다음 수용 기준. 가림 방문 증거의 7일 보관·폐기 경로는 남아 있다.
- [설치·브라우저·HTTP 검증 보고서](../phase-1-2-e2e-report.md)
