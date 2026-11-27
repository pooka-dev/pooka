---
id: "261127_016_module-benchmarks"
date: "2026-11-27"
task: "module-benchmarks"
epic: "2611-desktop-first"
status: progress
started-at: "2026-11-27"
related-code:
  - backend/evals/benchmarks.py
  - backend/evals/benchmark_markdown.py
  - backend/evals/benchmark_workloads.py
  - backend/evals/benchmark_runtime_web.py
  - backend/tests/test_benchmarks.py
spec: [plans/module-benchmarks/README.md]
adr: none
review: "passed (2026-11-27)"
acceptance:
  - 현재 앱 모듈과 대체 후보를 1차 출처에 연결하고 제품 범위와 평가 범위를 기록한다
  - 합성 입력의 정답을 확인한 로컬 실행만 시간 표본과 p50·p95를 기록한다
  - 설치 여부, 실행 오류, 오라클 불일치와 비교 불가를 결과에 기록한다
  - JSON 결과와 읽기용 Markdown을 만들고, 입력·오라클·측정 환경이 다른 결과의 비율을 표시하지 않는다
links: [261127_014_eval-console-backend, 261127_015_image-prompt-masking]
---

# 모듈별 라이브러리 조사와 로컬 벤치마크

## 목표

Phase 1·2의 다음 라이브러리 선택 전에 현재 구성과 비교 후보에 같은 합성 작업을 적용하고, 실제 측정과 향후 검증 작업을 함께 기록한다.

## 범위

- 개발 전용 `evals.benchmarks`와 Markdown 보고 도구를 쓴다. 제품 앱의 API, 의존성, 배포 경로와 별개다.
- 판정에 원본·복원 값과 모델 발신 본문을 기록하지 않는다. 고정 로컬 합성 작업과 독립 오라클을 사용한다.
- 전체 설치 앱, 실제 포털 로그인, 모델 추론과 한글 OCR·NER 정확도는 각각의 시나리오 및 품질 기준으로 추적한다. [Phase 1·2 잔여 작업](../phase-1-2-remaining.md)

## 완료 조건

- 후보군별 입력과 성공 기준을 문서화한다.
- 메타데이터 보고 JSON과 비교용 JSON을 만든다. 시간은 반복마다 오라클을 통과한 실행만 집계한다.
- 파일과 환경이 다른 기존 보고서에는 숫자 비교 대신 사유를 표시한다.
- 현재 설치 환경과 임시 후보 환경에서 실행·렌더링·비교를 검증한다.

## 관련 문서

[모듈별 후보와 실행법](../../../plans/module-benchmarks/README.md)

## 검증 체크포인트

2026-11-27 03:12 KST

- [x] Apple M2 Pro의 번들 Python에서 합성 워크로드 10종과 후보를 합친 판정 16개가 통과했다. 각 경로는 준비 2회·측정 15회를 실행했다. [측정 표](../../../plans/module-benchmarks/results/2026-11-27-macos-arm64.md) · [원본 JSON](../../../plans/module-benchmarks/results/2026-11-27-macos-arm64.json)
- [x] 벤치마크·웹 비교·예약 날짜 계산의 집중 테스트 59개 통과. Ruff와 변경 코드 타입 검사 통과.
- [x] 입력·오라클 해시, 측정 컨텍스트, CPU와 임시 저장 볼륨이 다른 행의 비교를 차단한다. 독립 리뷰에서 시간 차만 바뀐 예약 입력과 순서만 바뀐 JSONL 프레임을 재현해 비교가 거절되는 것을 확인했다.
- [x] Excel의 구조 검증과 OCR 결과에 포함되는 정보 차이를 드러내고 두 후보 비교에서 시간 배율을 생략했다. 같은 환경의 동일 보고서 비교와 Markdown 재생성도 확인했다.

- 다음 범위는 한국어 OCR·NER 독립 정답, 문서·브라우저 후보의 전제품 비교와 플랫폼별 자원 실측이다. 현재 벤치는 [측정 방법](../../../plans/module-benchmarks/README.md)을 따른다.
