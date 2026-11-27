---
id: "261127_016_module-benchmarks"
date: "2026-11-27"
task: "module-benchmarks"
epic: "2611-desktop-first"
status: done
started-at: "2026-11-27"
completed-at: "2026-11-27"
related-code:
  - backend/evals/benchmarks.py
  - backend/evals/benchmark_markdown.py
  - backend/evals/benchmark_workloads.py
  - backend/evals/benchmark_runtime_web.py
  - backend/tests/test_benchmarks.py
spec: [plans/module-benchmarks/README.md]
adr: "none — 개발용 합성 측정 도구이며 제품 라이브러리 교체 결정 없음"
review: "passed (2026-11-27)"
acceptance:
  - 현재 앱 모듈과 대체 후보를 1차 출처에 연결하고 제품 범위와 평가 범위를 기록한다
  - 합성 입력의 정답을 확인한 로컬 실행만 시간 표본과 p50·p95를 기록한다
  - 설치 여부, 실행 오류, 오라클 불일치와 비교 불가를 결과에 기록한다
  - JSON 결과와 읽기용 Markdown을 만들고, 입력·오라클·측정 환경이 다른 결과의 비율을 표시하지 않는다
links: [261127_014_eval-console-backend, 261127_015_image-prompt-masking]
---

# 모듈별 라이브러리 조사와 로컬 벤치마크

## 최종 사양

개발용 `evals.benchmarks`는 모듈과 대체 라이브러리에 같은 합성 입력을 적용하고 독립 정답과 결과를 대조한다. 설치 상태, 실행 오류, 정답 일치 여부를 JSON에 기록하고, 모든 측정 반복이 통과한 구현에 대해 p50·p95를 계산한다. Markdown 보고서는 비교 가능한 후보의 배율과 비교를 생략한 사유를 표시한다. [모듈별 후보·출처·실행법](../../../plans/module-benchmarks/README.md)

## 예외 케이스

| 조건 | 판정과 근거 |
| --- | --- |
| 입력·정답 해시, 측정 범위, CPU 또는 임시 저장 볼륨이 달라짐 | 이전 실행과의 시간 배율을 생략한다. 예약 시각만 다른 입력과 JSONL 프레임 순서만 다른 입력으로도 비교가 거절되는 것을 확인했다. |
| Excel의 구조 검증 범위나 OCR 결과에 포함된 정보가 다름 | 구현별 시간은 남기고 두 비교의 배율은 생략한다. |
| 후보 설치 실패, 실행 오류, 정답 불일치 | 원인을 기록하고 해당 실행의 시간 배율을 내지 않는다. |

## 결정

합성 작업과 정답, 구현별 시간 측정을 개발 도구에 두고 결과에는 원본·복원 값과 모델 발신 본문을 저장하지 않는다. 라이브러리 교체는 이 작업에서 채택하지 않았다. 독립 한국어 OCR·NER 정답 검증, 실제 포털·모델·문서 업무, 플랫폼별 자원 실측은 후속 출고 작업에서 추적한다. [Phase 1·2 잔여 작업](../phase-1-2-remaining.md)

## 검증

2026-11-27 03:12 KST, Apple M2 Pro 번들 Python에서 합성 작업 10종의 구현별 판정 16건이 통과했다. 구현마다 준비 2회·측정 15회를 실행했다. 원자료 240표본으로 계산한 p50·p95 및 후보 비교 6건을 표와 대조했다. [측정 표](../../../plans/module-benchmarks/results/2026-11-27-macos-arm64.md) · [원본 JSON](../../../plans/module-benchmarks/results/2026-11-27-macos-arm64.json)

벤치마크·웹 비교·예약 날짜 계산 집중 테스트 59개, Ruff, 변경 코드 타입 검사를 통과했다. 같은 환경의 보고서 비교와 Markdown 재생성을 확인했다.
