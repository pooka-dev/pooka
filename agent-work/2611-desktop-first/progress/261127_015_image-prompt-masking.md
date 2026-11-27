---
id: "261127_015_image-prompt-masking"
date: "2026-11-27"
task: "image-prompt-masking"
epic: "2611-desktop-first"
status: progress
started-at: "2026-11-27"
related-code:
  - backend/app/services/documents/images.py
  - backend/app/services/documents/ocr_worker.py
spec: [docs/specs/document-review.md, docs/specs/protected-runtime.md]
adr: [docs/adr/0004-outbound-privacy-boundary.md, docs/adr/0008-file-pseudonym-copies.md]
review: pending
acceptance:
  - 영구 가림 사본을 다시 열어 보호 영역과 메타데이터를 확인한다
  - AI에 내보내는 보호 텍스트는 원래 값 대신 치환자로 영역을 참조한다
  - OCR이 모호하거나 중단되면 해당 부위의 외부 전송을 막는다
links: [261126_023_file-pseudonymization, 261127_008_privacy-stage-integration]
---

# 이미지 영구 가림과 AI 프롬프트 치환자

## 목표

[IMG-07 결정](../../roadmap-decisions.md#phase-2--이미지-보호-결정)을 현재 로컬 이미지 공지 경로부터 적용하고 검증한다. 각 원본과 대응표는 기기에 둔다.

## 범위

OCR 좌표·판독 결과와 실제로 가린 픽셀을 연결한다. 보호된 텍스트 근거는 가명 치환자로 가림 영역을 참조한다. 파일 형식과 공개 조건은 [F4 검증](../../../plans/file-pseudonymization/README.md#phase-2-이미지-검증-f4)에 연결한다.

## 검증

- [ ] 포맷별 정상·모호한 OCR·취소, 최종 보호 텍스트와 사본의 원본 노출 0건을 확인한다.
- [ ] 보호 실행 HTTP 경로와 F4 합성 견본에서 이미지 보호 결과가 근거 선택·발신 준비까지 이어지는지 확인하고 실제 우회 가능한 경로를 점검한다.
- [ ] 한국어 공지에서 담당자 이름과 업무값(단가·단위·시행일)이 같은 줄인 견본과 서로 다른 줄인 견본을 비교한다. 보호 근거에서 기대한 값으로 Excel 변경을 제안하는지 본다. 글줄 전체를 가려 업무값을 확인할 수 없는 경우에는 추정값 반영·원값 발신이 0건이고, 화면에서 실제 제공하는 수동 경로로 담당자가 이어갈 수 있어야 한다. 자동 성공과 수동 완료를 구분한다.
- [ ] 고정한 독립 한국어 견본에서 RapidOCR 한국어 모델과 Tesseract `kor`의 유형별 누락·과탐을 비교한다. 공개할 조합은 민감 글자 재현율 99% 이상이고, 지원하는 단독 이미지·문서 삽입 이미지·스캔 묶음의 최종 파일을 다시 열어 픽셀·관계·썸네일·메타데이터에서 가림 대상 원값 잔여 0건을 확인한다.
- [ ] 설치본에서 CPU 한 장 2초 목표와 100쪽 묶음의 쪽별 진행·취소·피크 메모리를 측정한다. 오프라인 모델 가용성, 재시작 뒤 임시 자료 정리, 실패·취소·크래시에서 미검사 파일·부분 결과의 외부 발신 0건을 확인한다. [Phase 2 데스크톱 계획](../../../plans/desktop-delivery/README.md#phase-2-데스크톱-계획)
- [ ] 실기기 OCR 측정과 폴더·서명 배포 결과의 증거를 기록한다.

## 모듈 검증 체크포인트

2026-11-27 02:21 KST

- 확인한 경로. 실제 RapidOCR 단일 공지와 합성 잔여 검사 및 HTTP 발신 준비의 치환자 연결을 확인했다.
- 다음 수용 기준. 삽입 이미지와 스캔 컨테이너, 100쪽 처리 및 독립 탐지 품질이 남았다.
- [설치·브라우저·HTTP 검증 보고서](../phase-1-2-e2e-report.md)
