---
id: "261127_010_browser-capture-stage"
date: "2026-11-27"
task: "browser-capture-stage"
epic: "2611-desktop-first"
status: progress
started-at: "2026-11-27"
related-code:
  - backend/app/services/monitoring/browser.py
  - backend/app/services/monitoring/read-page.mjs
spec: [docs/specs/desktop-runtime.md]
adr: [docs/adr/0001-local-only-runtime.md, docs/adr/0006-schedule-run-boundary.md]
review: pending
acceptance:
  - 가상 브라우저에서 범위가 확인된 정상 수집, 불완전 수집, 로그인 대기와 같은 Space 재개를 재현한다
  - 수집 모듈을 앱 없이 호출하고 제품과 평가 앱에서 호출 구현 하나만 바꿔도 같은 계약을 만족한다
  - 인증 정보·범위 밖 응답·원본 픽셀이 요약 발신 본문과 평가 결과에서 제외된다
links: [261127_001_stage-ports-and-fixtures, 261125_005_desktop-browser, 261125_010_chat-room-web-monitoring, 261125_025_agent-stage-apis]
---

# 브라우저 수집 단계 분리

## 목표

예약 회차가 지정 범위만 읽고 로그인이 필요할 때 사용자가 넘겨받은 Space에서 이어가도록, 브라우저 드라이버와 수집 판정을 독립적으로 평가할 수 있게 한다. [로드맵](../../roadmap.md#마일스톤) · [025 웹 수집 단계](261125_025_agent-stage-apis.md#에이전트-기능별-전처리와-후처리)

## 현재 상태와 범위

- `capture_page`와 `read-page.mjs`가 ego-lite를 호출한다. `Capture`는 수집 결과, 로그인 대기용 Space 또는 로컬 OCR로 넘길 인메모리 이미지를 담는다. Playwright 대역과 가상 프로세스 출력의 회귀가 있다.
- 포함은 `pipeline/browser` 수집 포트, 앱의 ego-lite 드라이버 연결과 캔버스 OCR 인계다. 입력은 회차·캡처 범위·재개 Space 참조, 출력은 정상·불완전·로그인 대기·실패와 필요한 근거다. 자식 프로세스 제한, 결과 검증, 읽기 전용 동작을 유지한다. 파일·SQLite·출력 게시 처리는 앱이 맡는다.
- 스냅샷 비교와 요약은 [011](261127_011_web-snapshot-comparison.md), 제품 워커의 호출 연결과 회차 실행권은 [012](261127_012_schedule-worker-assembly.md)가 맡는다. 실계정 로그인 및 ego-lite 지원 환경은 [005](261125_005_desktop-browser.md), 방문 이미지 정책은 [020](261126_020_daily-summary-consent.md)에서 검증한다. 계정 라벨을 실제 Space에 어떻게 귀속할지는 기존 열린 결정으로 남긴다.

## 착수 조건

[001 공용 계약](261127_001_stage-ports-and-fixtures.md)과 수집 입력·결과 계약을 맞춘다. 실제 브라우저 없이 투입할 가상 페이지·가상 드라이버·OCR 결과부터 준비한다.

## 완료 조건

- [ ] 독립 수집 모듈을 깨끗한 환경에서 호출하고, 제품 어댑터를 가상 드라이버로 바꿔 `/web/capture`와 제품 경로에서 정상·불완전·로그인 대기·실패의 상태·범위를 대조한다.
- [ ] 같은 회차의 유효한 Space만 재개한다. 잘못된 Space·범위 이탈·시간 초과에서는 새 인증 세션 재사용이나 읽기 결과 게시가 일어나지 않는다.
- [ ] 원본 이미지가 필요한 캔버스는 기기 내 OCR에만 전달한다. 인증 정보·원본 픽셀·보호 원문이 평가 결과나 외부 요약 입력에 들어가지 않는지 점검한다.

- [ ] 재로그인 뒤 같은 URL·Space·예약 라벨을 유지한 채 시험 계정 B가 나타나는 경우를 합성 수집기로 재생한다. A의 계정을 확인할 수 있을 때까지 A방 기준 교체·결과 게시·외부 요약은 각 0건이고, 유효한 A로 복귀한 뒤 원래 회차의 변경만 1건이다. 식별 또는 사용자 확인 방식을 [포털 모니터링 작업](261125_010_chat-room-web-monitoring.md)에서 정하고 [026 실포털 인수](../../2611-release-schedule-recovery/pending/261127_026_portal-resume.md)에 연결한다.
- [ ] 자동 준비 대상 회차에는 허용된 수집 범위의 공지 ID와 출처 참조, 확인 가능한 거래처·항목·적용일·개정 정보를 [012 로컬 워커](261127_012_schedule-worker-assembly.md)에 제공한다. 출처나 개정 근거가 없으면 그 상태를 그대로 전달한다. 같은 URL의 다른 계정, 범위 밖 공지, 확인되지 않은 개정은 자동 준비 근거로 넘기지 않는다. [새 공지 자동 선택과 준비](../../../plans/zero-ui/simplification/artifact.md#새-공지-자동-선택과-준비)

## 체크리스트

- [x] `uv run --directory backend pytest tests/test_corpus_web_browser.py tests/test_corpus_monitoring_runtime.py tests/test_eval_stage_app.py`로 기존 캡처·재개·실패 계약을 대조한다.
- [ ] 지원 브라우저·OCR이 필요한 항목과 가상 검증을 나누어 기록하고, 실제 환경 결과는 005에 연결한다.

## 모듈 검증 체크포인트

2026-11-27 02:21 KST

- 확인한 경로. 범위 이탈, 브라우저 인증 대기와 재개 경계는 합성 캡처·SQLite 회귀에서 확인했다.
- 다음 수용 기준. 실제 ego-lite 설치와 포털 로그인·같은 Space 실측이 필요하다.
- [설치·브라우저·HTTP 검증 보고서](../phase-1-2-e2e-report.md)
