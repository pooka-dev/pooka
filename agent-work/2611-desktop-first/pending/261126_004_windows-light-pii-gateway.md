---
id: 261126_004_windows-light-pii-gateway
date: 2026-11-26
task: windows-light-pii-gateway
epic: 2611-desktop-first
status: pending
related-code:
  - backend/app/services/protected_runtime
  - backend/app/commands
spec: [docs/specs/protected-runtime.md]
adr: docs/adr/0004-outbound-privacy-boundary.md
review: pending
acceptance:
  - RAM 8 GB·외장 GPU 없는 Windows에서 범용 로컬 LLM 없이 보호 문서를 가명처리하고 승인한 외부 실행으로 작업한다
  - FastAPI와 NER 워커 동시 피크 350 MB 이하, 추출물 기준 CPU 150 ms 미만, 추가 설치 약 50 MB를 실측한다
  - NER 모델을 첫 보호 요청에 로드하고 유휴 해제 뒤 실제 메모리 회수와 재로드를 측정한다
links: [261125_003_local-pii-and-model-routing, 261125_011_agent-pipeline-eval, 261125_016_document-contracts, 261126_005_windows-desktop-release]
---

# 저사양 Windows 경량 PII 경로

## 목표

범용 로컬 LLM을 상주시킬 수 없는 Windows PC에서도 보호 문서를 기기에서 가명처리하고 사용자가 허용한 외부 실행으로 작업한다. 설계와 측정 범위는 [경량 PII 게이트웨이](../lightweight-pii-gateway.md)에 있다. 송신 경계는 [003](../progress/261125_003_local-pii-and-model-routing.md)과 [ADR 0004](../../../docs/adr/0004-outbound-privacy-boundary.md)를 따른다.

## 범위

- 포함
  - FastAPI 루프백 서버에서 사용자 보호 표현·승인한 열, 형식과 체크섬, `pyahocorasick` 사전 후보를 단계별로 처리한다. 남은 자유 서술에는 CPU용 INT8 ONNX NER을 쓴다.
  - Windows 배포 후보의 체크포인트·토크나이저 해시, 모델·학습 자료 고지, 한국어 레이블·구간 정확도, CPU 실행 확인.
  - 첫 요청 지연 로드, 유휴 해제 후 메모리 회수와 다음 요청 재로드 측정.
- 후속
  - Windows 설치본·트레이·자동 시작은 [261126_005](261126_005_windows-desktop-release.md)에서 다룬다.

## 완료 조건

- [ ] 지정한 Windows 장비에서 합성 HWP·Excel을 가명처리하고 승인한 외부 실행의 실제 송신 본문을 캡처한다. 원문 노출 0건, 실패 시 발신 0건이다.
- [ ] [성능 목표 표](../lightweight-pii-gateway.md#성능-목표와-검증-방법)의 피크 메모리·CPU 처리 시간·추가 설치 용량을 CPU 모델·RAM·입력 크기와 함께 기록한다.
- [ ] `pyahocorasick`과 ONNX Runtime의 Windows 패키징을 확인한다.
- [ ] NER 유휴 해제 뒤 실제 메모리 회수, 재로드, 모델 파일 손상 시 송신 차단을 확인한다.

## 메모

macOS의 한국어 CPU NER은 구현돼 있다. 고정 모델은 KoELECTRA-small-v3 기반 INT8이며 256토큰 창·32토큰 중첩, 5분 유휴 해제를 쓴다. [선택형 한국어 CPU NER](../../../docs/specs/protected-runtime.md#선택형-한국어-cpu-ner)
