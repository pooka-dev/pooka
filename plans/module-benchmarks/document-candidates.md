# 문서·개인정보 보호 모듈 오픈소스 후보

2026-11-27 KST 기준. 표의 버전은 현재 POOKA가 잠근 버전 또는 확인한 모델이다. 후보는 제품과 별도의 환경에서 평가한다. 현재까지의 제품 검증은 합성 HWPX의 Excel 승인·복원, 가명 사본 6종, 네이티브 ONNX 합성 모형, 단일 OCR 공지까지다. 제품 전체에서 후보가 어느 정도 빨라지는지는 별도 검증 대상이다. 일부 후보의 동일 합성 작업 실측은 아래 표와 연결된 측정 기록에 있다. [첫 측정 기록](results/2026-11-27-macos-arm64.md) · [잠금 파일](../../backend/uv.lock) · [모듈 E2E 보고서](../../agent-work/2611-desktop-first/phase-1-2-e2e-report.md)

## 문서 읽기·수정

| 모듈과 현재 구현 | 비교 후보와 사용 범위 | 측정과 통과 기준 |
| --- | --- | --- |
| **HWP·HWPX 근거 추출.** kordoc 4.25.14(MIT)를 제한된 로컬 프로세스로 실행한다. HWP 구조가 확인되면 HWPX 좌표로 연결하고, HWPX는 ZIP/XML에서 근거를 읽는다. | **python-hwpx**(Apache-2.0)는 문단·표·셀 구조를 읽으며 HWP 5.0 입력과 HWPX 저장을 지원한다. HWP 저장은 실험 단계다. **rhwp**(MIT)는 Rust·WASM·CLI의 HWP/HWPX 파싱 및 렌더링 후보이며 별도 네이티브 패키지 크기를 측정한다. **pyhwp**(AGPL-3.0 계열)는 HWP v5 독립 판독기 후보로 두고 POOKA의 Python 3.12 설치와 배포 조건을 확인한다. [현재 고정 버전](../../backend/kordoc/package.json) · [kordoc](https://github.com/chrisryugj/kordoc) · [python-hwpx](https://github.com/airmang/python-hwpx/blob/main/README_EN.md) · [rhwp 릴리스](https://github.com/edwardkim/rhwp/releases) · [rhwp 라이선스](https://github.com/edwardkim/rhwp/blob/main/LICENSE) · [pyhwp](https://github.com/mete0r/pyhwp) | 같은 합성 HWP 5·HWPX의 텍스트와 행·열·표 계층을 비교한다. 근거 좌표가 불확실하면 부분 추출로 판정한다. 병합·중첩표, 한글 자모, 빈 셀과 잘린 패키지를 시험한다. 프로세스 시작을 포함한 첫 결과, 반복 추출 시간과 최대 RSS를 측정한다. [현재 변환 경계](../../backend/app/services/kordoc.py) · [근거 추출 포트](../../backend/pipeline/sources/__init__.py) |
| **Excel 선택 셀 읽기·사본 변경.** 기본은 `zipfile` + lxml 6.1.3이다. OfficeCLI v1.0.163(Apache-2.0)은 별도 일반 문서 도구와 미리보기에 쓰인다. | **openpyxl**(MIT/Expat)은 선택 좌표 읽기와 시험용 편집 후보이며 읽기 전용과 일반 모드를 분리한다. 업스트림은 저장 때 일부 도형 손실 가능성을 명시한다. **python-calamine**(MIT)은 Rust 기반 값 읽기 후보로 두고 표시값·수식과 캐시를 별개 필드로 확인한다. [워크북 구현](../../backend/pipeline/workbook/ooxml.py) · [OfficeCLI](https://github.com/iOfficeAI/OfficeCLI) · [고정 릴리스](https://github.com/iOfficeAI/OfficeCLI/releases/tag/v1.0.163) · [openpyxl 라이선스](https://openpyxl.readthedocs.io/en/stable/) · [openpyxl 제한](https://openpyxl.readthedocs.io/en/stable/tutorial.html#loading-from-a-file) · [python-calamine](https://github.com/dimastbk/python-calamine) · [라이선스](https://github.com/dimastbk/python-calamine/blob/master/LICENSE) | 같은 셀 값만 읽는 경로와 좌표·표시값·보호 헤더까지 읽는 제품 경로를 따로 측정한다. 변경 후보는 선택 외 셀·수식·병합·서식·관계·원본 해시 보존, 충돌과 원본 훼손 0건을 먼저 확인한다. 계약을 충족하지 못하면 해당 경로의 시간 비교에서 제외한다. |
| **DOCX/XLSX/HWPX 가명 사본·복원.** 가명 모듈이 파트를 검사하고 필요한 XML만 바꾼다. | **python-docx**(MIT)는 DOCX 텍스트·표 편집 후보, **Open XML SDK**(MIT)는 DOCX/XLSX의 파트·관계 단위 검증 후보로 비교한다. SDK를 별도 프로세스로 붙이면 시작과 배포 비용도 측정한다. [가명 사본 구현](../../backend/pipeline/file_pseudonyms/formats.py) · [python-docx](https://github.com/python-openxml/python-docx) · [Open XML SDK](https://github.com/dotnet/Open-XML-SDK) | 6종 사본에서 필드·본문·파트명·관계·메타데이터의 독립 검사와 복원 판정을 먼저 비교한다. 선택 값만 바뀌고 수식·병합·표·각주가 유지되는 범위의 쓰기와 재검사 시간을 잰다. 확인 불가 삽입 부위와 손상 패키지는 기존 차단을 유지한다. [사본 보호 사양](../file-pseudonymization/README.md) |

## 마스킹·NER

| 모듈과 현재 구현 | 비교 후보와 사용 범위 | 측정과 통과 기준 |
| --- | --- | --- |
| **정규식·사전·별칭 매칭.** 표준 `re`, pyahocorasick 2.3.1(BSD-3-Clause), RapidFuzz 3.14.6(MIT)를 사용한다. | **ahocorasick_rs**(Apache-2.0)는 정확 검색 후보로 원문 오프셋을 대조하고 `MatchKind.Standard`와 `overlapping=True`를 사용한다. Python 단순 비교를 작은 입력의 독립 정답으로 쓴다. **Presidio**(MIT)는 한국어 인식기를 별도 구성한 뒤 탐지기 비교 후보로 둔다. [제품 사전](../../backend/pipeline/privacy/document.py) · [pyahocorasick](https://github.com/WojciechMula/pyahocorasick) · [RapidFuzz](https://github.com/rapidfuzz/RapidFuzz) · [ahocorasick_rs](https://github.com/G-Research/ahocorasick_rs) · [Presidio](https://github.com/data-privacy-stack/presidio) | 정규화 후 원문으로 돌아오는 시작·끝 오프셋, 모든 중첩·반복 일치, 가명 잔여·복원 정확도를 확인한다. 사전 구성과 본문 검색을 따로 재고, 한글 자모·전각·공백·겹침·길이 경계와 탐지할 값이 없는 사례를 섞는다. 별칭 속도는 동일한 점수 정의에서 비교한다. |
| **한국어 NER.** ONNX Runtime CPU 1.32.0과 tokenizers 0.23.3으로 고정 INT8 KoELECTRA 가중치를 사용한다. 모델 파일 크기는 14,684,670바이트다. | 같은 리비전 KoELECTRA **FP32 ONNX**로 양자화 품질 차이를 먼저 분리한다. 다른 모델은 **AEGIS Personal PII NER v2**(Apache-2.0)의 한·영 INT8를 후보로 둔다. 추론 엔진만 비교할 때는 같은 ONNX를 **OpenVINO**(Apache-2.0) CPU에 제공하고 해당 OS·아키텍처의 배포 지원과 출력 일치를 확인한다. [POOKA 모델 고정값](../../backend/app/services/protected_runtime/ner_bundle.py) · [KoELECTRA 모델 카드](https://huggingface.co/atonlee/koelectra-ko-pii-ner) · [AEGIS 모델 카드](https://huggingface.co/YATAV-ENT/aegis-personal-pii-ner) · [OpenVINO](https://github.com/openvinotoolkit/openvino) · [지원 기기](https://docs.openvino.ai/2026/documentation/compatibility-and-support/supported-devices.html) | 256토큰·32토큰 겹침을 포함해 같은 토크나이저·오프셋 계약 또는 명시한 공통 라벨에서 측정한다. 이름·주소·기관·계좌 등 유형별 정확 구간 precision/recall, 누락 수와 가명문 잔여 정보를 기록한다. 단독 추론과 정규식·사전까지 결합한 보호 경로를 구분한다. 초기 로드, 반복 추론, 최대 RSS, 모델 파일·설치본 크기를 잰다. [현재 NER 구현](../../backend/app/services/protected_runtime/ner.py) |

가중치·토크나이저·사전·코덱의 리비전, 해시와 라이선스 고지를 코드와 별도로 기록한다. 모델 제작자의 다른 시험셋 성적은 출처가 확인된 참고값으로만 보관한다. 결과에는 실제 값·토큰 대응표·직렬화한 발신 본문을 쓰지 않고 유형별 집계와 합성 사례 ID를 남긴다. [보호 실행 사양](../../docs/specs/protected-runtime.md)

## Phase 2 OCR·비문자 영역

현재 제품의 OCR 작업자는 RapidOCR 3.10.0과 ONNX Runtime을 사용하며 인식 언어를 코드에서 지정하지 않는다. 검증에 쓴 macOS 번들의 패키지 `rapidocr/config.yaml`에는 인식기가 `lang_type: ch`, `ocr_version: PP-OCRv6`, `model_type: small`로 설정돼 있었다. 단일 합성 공지의 E2E는 픽셀 제거와 재검사가 작동한 근거다. 한국어 지원 범위는 한국어 모델·사전의 해시와 별도 정답으로 확인한다. [현재 OCR 작업자](../../backend/app/services/documents/ocr_worker.py) · [실제 OCR 테스트](../../backend/tests/test_document_workflow.py) · [RapidOCR 모델 목록](https://github.com/RapidAI/RapidOCRDocs/blob/main/docs/model_list.md)

검증 기기에서 확인한 Tesseract는 5.5.3이고 로드 가능한 언어는 `eng`와 `osd`다. 한글 후보 측정에는 해시를 기록한 `kor` 모델을 로컬에 준비해야 한다. macOS 번들에도 현재 Korean PP-OCRv5 모델은 없다.

| 평가 목적 | 후보 | 검증할 결과 |
| --- | --- | --- |
| **한글 문자와 좌표** | **RapidOCR + Korean PP-OCRv5 mobile rec**을 같은 런타임의 언어 프로필 후보로 먼저 비교한다. 별도 엔진은 **Tesseract + `tessdata_fast`·`tessdata_best` Korean**(Apache-2.0)이다. 모델은 실행 전에 해시를 확인해 로컬에 준비한다. [RapidOCR](https://github.com/rapidai/rapidocr) · [한국어 모델 목록](https://github.com/RapidAI/RapidOCRDocs/blob/main/docs/model_list.md) · [Tesseract 모델 선택](https://github.com/tesseract-ocr/tessdoc/blob/main/README.md) · [한국어 모델·라이선스](https://github.com/tesseract-ocr/tessdata_fast) | 같은 합성 한국어 스크린샷·작은 글씨·기울어진 표에서 문자를 얼마나 읽었는지, 민감 글자·값·픽셀을 모두 지웠는지 검사한다. 문자 인식→가림→독립 잔여 검사 전 구간을 잰다. |
| **표와 읽기 순서** | **PaddleOCR PP-StructureV3**(Apache-2.0 프로젝트)의 구조 인식만 보조 후보로 비교한다. 엔진·모델·모델별 라이선스와 설치본 비용을 확인한다. [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) · [PP-StructureV3](https://www.paddleocr.ai/v3.4.1/en/version3.x/pipeline_usage/PP-StructureV3.html) | 표 내부 텍스트 순서와 블록 중첩을 별도 정답으로 검사한다. 원문 근거와 가려야 하는 픽셀 좌표의 일치를 확인한다. |
| **얼굴·도장·서명** | 얼굴 탐지 분기만 **OpenCV Zoo YuNet**(모델 디렉터리 MIT)으로 시험한다. 도장·서명·손글씨 등은 해당 유형의 독립 품질 근거를 확보할 때까지 블록 전체 가림 또는 발신 차단으로 다룬다. [YuNet 모델 및 한계](https://github.com/opencv/opencv_zoo/blob/main/models/face_detection_yunet/README.md) · [모델 라이선스](https://github.com/opencv/opencv_zoo/blob/main/models/face_detection_yunet/LICENSE) | 회전·가림·작은 영역의 누락과 과다 가림을 유형별로 센다. 원본 픽셀·메타데이터·썸네일·첨부 자산이 가명 사본에 남지 않아야 한다. |

PaddleOCR의 **PP-OCRv5 한국어 인식기 88.0%, PP-OCRv3 한국어 인식기 23.0%**는 제작자가 한국어 텍스트 이미지 5,007건에서 공개한 인식 정확도다. POOKA의 온페이지 탐지·영구 가림·재검사를 포함한 F4 결과는 별도로 기록한다. F4의 기존 기준은 민감 글자 재현율 99% 이상, 가림 후 합성 정답 대비 잔여 0건, 화면 캡처 1장 2초 이내, 100쪽 진행 표시와 취소·재시작 검증이다. [공식 한국어 모델 비교](https://www.paddleocr.ai/v3.1.1/en/version3.x/algorithm/PP-OCRv5/PP-OCRv5_multi_languages.html) · [F4 수용 기준](../file-pseudonymization/README.md#phase-2-이미지-검증-f4)

## 공통 기록

1. 같은 CPU·OS·아키텍처·전원 조건에서 입력, 워커 수, 스레드와 모델 리비전을 고정한다. 새 프로세스의 로드·첫 결과와 이미 로드된 반복 p50·p95를 기록한다. 자식과 프로세스 트리의 최대 RSS, 설치본 증가량을 별도 열에 둔다.
2. 합성 픽스처에서 텍스트·좌표·문서 구조·클린 케이스의 기대값을 별도로 관리한다. 단계별 마이크로벤치마크와 전체 보호 제품 흐름은 별개 행으로 기록한다.
3. 기능·보호 조건을 통과한 결과에서만 시간·메모리 차이를 해석한다. 환경 미지원, 의존성 없음, 입력이나 오라클 실패는 실행 결과에 이유를 남긴다. [코퍼스와 수용 기준](../../agent-work/2611-desktop-first/agent-pipeline-tdd.md)
