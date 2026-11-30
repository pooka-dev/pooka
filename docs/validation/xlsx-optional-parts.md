# XLSX 패키지 부품 제거 P3-b 검증

| 같은 32개에서 제품 `mask`·`verify`를 통과한 파일 | 적용 전 | 적용 후 |
| --- | ---: | ---: |
| 최신 Office 기준 `f39d078` → P3-b 2차 보완 `9a14351` | 0/32 | 0/32 |
| 최초 기준 `71fa32b` → P3-b r1 보완 `0cd5d8e` | 0/32 | 0/32 |
| P2 `943dc96`·초기 P3-a `7e50e6c`의 과거 임시 통합 | 0/32 | 0/32 |
| P2 통합 `96d3bf0`·P3-a r1 `da1a583` → P3-b r1 보완을 합친 평가 커밋 | **7/32** | **9/32** |

`f39d078` 기준 비교에서 첫 차단이 프린터·썸네일·시트 메타데이터였던 7건은 P3-b 병합 뒤 `fileVersion@rupBuild`까지 검사했다. 별도 P3-a r1 평가 참조에서는 `issue_220.xlsx`(WMF)와 `issue_343.xlsx`(EMF)가 추가 발급됐고 같은 방 복원까지 통과했다. 이 참조의 기존 발급 회귀는 0건이며 누적 15건 목표와는 6건 차이가 남았다. 해당 평가에서 정의된 이름, 조건부 서식 수식, 시트 간 참조와 배열 범위를 쓰는 수식 문법이 다음 차단으로 확인됐다. 최종 P3-a를 결합한 뒤에는 13/32였다. [결합 결과와 파일별 차단 사유](xlsx-p3-integration.md)

## 고아 이미지 선언 회귀

32개 밖의 `issue_200.xlsx`는 SHA-256 `32e512823df1400714f025128e6184a1fa822fdc03a68139c5c01ed90c288e97`이다. 이미지 부품이 없이 PNG·JPEG `Default`만 있었다. 빈 탐지기의 구조 대조에서 `71fa32b`는 발급, `e2ab914`는 차단, 수정한 `7b193b3`과 이번 평가 후보는 발급·검증·복원이었다. 이 대조는 이미지 선언의 영향을 분리한다. 실제 제품 발급률은 고정 NER를 쓰는 32개에서만 계산했다.

## 대상 부품이 든 파일

| 파일과 SHA-256 | 부품 조건 | P3-b 초기 구현의 첫 차단 변화 | P2·P3-a·P3-b r1 평가 후보 |
| --- | --- | --- | --- |
| `issue_188_3.xlsx` · `1c0fe025abb7fe1c750646ca57c358e89776e695fadaa42f2dc724db5b2f4683` | WMF 썸네일 검증 통과 | 그림 부품 → 그림 부품 | 그림 부품 |
| `issue_194.xlsx` · `b1c0293c1e778f2a7a807c13f54e275b0645615f3549b256c67646ae86862f3e` | WMF 썸네일과 장치 프린터 설정 | 썸네일 → 시트 관계 부품 | 일반 정의 이름 `definedName@name` |
| `issue_194_2.xlsx` · `401ea5aa4ecd8ea6f329655c2041752bad387368e433bfc676a5d882d879f997` | WMF 썸네일과 장치 프린터 설정 | 썸네일 → 시트 관계 부품 | 일반 정의 이름 `definedName@name` |
| `issue_206.xlsx` · `5d7103a32e5327588dadba1f5e0f5fced791bfe4626e800675eeaf17c932f557` | WMF·프린터 설정·동적 배열 `cm` | 썸네일 → 시트 관계 부품 | 프린터 제거와 배열 기준 셀의 선행 계산 체인 항목 검증 뒤 일반 정의 이름에서 차단 |
| `issue_220.xlsx` · `e3abf9161d2bbc2fa2cd16719b6df8069ac3b35c8836c86fe31c498df2cdaefd` | WMF 썸네일 검증 통과 | 썸네일 → `fileVersion@rupBuild` | 발급·검증·복원 |
| `issue_281.xlsx` · `08fcdb8fc6b8eefc304476dcbaa6d333f306d15df7497c882fd1ba34fa54febc` | 활성 MIP 레이블과 구형 레이블 속성 | 그림 부품 → 그림 부품 | 그림 부품. 별도 부품 검사에서 활성 레이블 차단 |
| `issue_343.xlsx` · `a6a1ac1ed4a2ff67fdcd6a9df9d26b17e92260d829b97f4c3bceecaecf42a008` | EMF 썸네일 검증 통과 | 썸네일 → `fileVersion@rupBuild` | 발급·검증·복원 |
| `pr_204.xlsx` · `8c42460efae7300ae7cd90b10a4d4d5ab6a15c2402e1686ebfcb7953ab451190` | 동적 배열 `cm` | 시트 메타데이터 → 계산 체인 | 기존 수식 검사에서 시트 참조 `!`와 배열 범위 `#`를 포함한 수식 차단 |

`aaa_2.xlsx`는 프린터 제거 뒤 워크시트의 조건부 서식 `formula`에서 차단됐다. 장치 설정과 미리보기 제거 후에도 통합 문서 전체에 기존 탐지와 수식 검사를 적용한다.

## 재현 조건

- umya-spreadsheet 3.1.1의 `tests/test_files/` 중 저장 경로가 있는 32개를 사용했다. 파일별 해시는 P2의 `3205af4:docs/validation/xlsx-editor-parts-umya.md`에 있다. 순차 실행 전후에 32개 전부의 SHA-256과 읽기 전용 사본을 대조했다. 저장 경로·레이블 값·원본 미리보기는 저장소에 반입하지 않았다. [배포 소스](https://static.crates.io/crates/umya-spreadsheet/umya-spreadsheet-3.1.1.crate)
- 제품 서비스 `_operate`를 빈 방 사전과 기본 프린터 정책으로 호출했다. 별도 HOME·TMPDIR, Seatbelt `deny network*`, `ORT_DISABLE_TELEMETRY=1`을 적용했다. 한국어 CPU NER의 매니페스트 SHA-256은 `61b55b92854ab1742bb3770ba47caf073ec20db1e2177020d09e9c809544a2c0`, ONNX SHA-256은 `53cd2da73867d0a66ea2bec70b582d164115803788438bd63fd8a9ed365868e7`이다.
- 로컬 평가 기준 `098a705`는 `96d3bf0`과 `da1a583`을 합친 커밋이다. 후보 `e15327b`는 같은 기준에 P3-b `0cd5d8e`를 함께 적용했다. 아래 `refs/validation/` 참조는 이 저장소의 로컬 평가용이다. 스크립트는 선택한 커밋의 소스를 Git에서 꺼내 순차 실행한다.
- 새로 발급한 두 파일은 `removed_parts`에 각각 WMF·EMF 썸네일 경로가 기록됐다. 가명 사본과 복원본에서 원본 썸네일 바이트의 잔존은 0건이었다. 9개 파일의 발급본·복원본에서 ZIP 항목 192개와 저장 경로·계정·리비전의 전체·부분 표식 78개를 대조했고 잔존은 0건이었다. 복원 후 셀의 값과 타입이 원본과 일치했고, 입력 32개의 SHA-256은 실행 전후 일치했다. 공개 발급본의 수식은 0개였으며, 수식·캐시 보존은 합성 대조에서 확인했다.

```sh
backend/.venv/bin/python scripts/measure-xlsx-protection.py \
  --baseline refs/validation/xlsx-p3b-r1/baseline \
  --candidate refs/validation/xlsx-p3b-r1/candidate \
  --corpus "$UMYA_TEST_FILES" --ner-manifest "$PINNED_NER_MANIFEST"
```

macOS에서 실행하며, 한국어 CPU NER 의존성이 설치된 백엔드 Python과 로컬 umya 3.1.1 `tests/test_files`가 필요하다. 다음 통합에서는 `--baseline`과 `--candidate`에 비교할 로컬 브랜치 또는 SHA를 지정한다. 기본 프린터 정책은 각 커밋의 제품 설정을 사용한다. `--printer-policy strip`이나 `block`은 양쪽에 같은 정책을 적용하는 대조에 쓴다. [측정 스크립트](../../scripts/measure-xlsx-protection.py)

최신 Office 기준을 재현하려면 위 명령의 참조를 각각 `f39d078`과 `9a14351`로 지정한다. 스크립트는 기준선에서 지원 밖 ZIP 항목과 구조·크기 제한을 구분한다. 검증 실패는 명시적인 오류로 처리한다. 최적화 모드에서도 같은 방의 불투명한 ZIP 참조는 허용하고 임의 주석은 거절하는 합성 대조가 통과했다.

## 합성 보호 대조

- 부품별 단독 입력과 복합 파일에서 `removed_parts`를 확인했다. 발급본과 복원본의 전 ZIP 항목을 UTF-8 및 UTF-16 양쪽 순서로 검사했다. 제거한 부품·선언·관계, 레이블 표식, 원본 썸네일 바이트의 잔존은 0건이었다. 같은 방에서 가린 셀의 문구·숫자를 복원하고 수식·캐시를 비교했다. 프린터 설정·썸네일·레이블은 방 금고의 복원 대상에서 제외한다.
- 썸네일·프린터 설정·저장 경로를 함께 넣은 합성 파일에서 두 제거 단계가 수정한 선언을 대조했다. 저장 경로의 원문은 같은 방 금고에 보관하고 사본 ZIP에는 불투명한 참조만 남겼다. 같은 방 검증은 통과했고 방 금고에 참조가 없는 경우는 차단했다. 복원본에는 ZIP 참조가 없었다. [저장 경로 검증 계약](../specs/protected-runtime.md#excel-재저장-부품)
- 파일 API의 임시 SQLite 방에 XLSX 원본을 저장하고 별도 장부를 편집·확정한 뒤, 사본 생성·검증·복원을 수행했다. 저장 파일과 다운로드 응답에서 원본·확정본 SHA-256 및 현재 확정본 포인터가 같았다. 고정 NER와 탐지 대역 모두에서 진행했다.
- 장치 프린터 설정을 기본으로 제거하고 `pageSetup`의 일반 속성을 보존했다. 검증된 동적 배열의 `cm`·위치·수식·캐시와 계산 체인을 왕복 대조했다. 종료 표식 뒤에 0이 붙은 JPEG 썸네일도 검사 후 제거했다. `vm`, 유효하지 않은 범위와 셀 주소, 중복 관계, 외부 대상, 손상된 이미지, 활성·구형·반복 레이블은 차단했다.
- 최신 Office 병합 뒤 고정 NER를 사용한 오프라인 회귀 1,075건을 통과했다. 네이티브 Claude·OCR·kordoc·OfficeCLI가 필요한 13건은 건너뛰었다. Ruff 검사·포맷은 통과했고 ty는 변경 경로 밖의 기존 진단 20개를 보고하며 정상 종료했다. [합성 회귀 코드](../../backend/tests/test_file_pseudonyms.py)
- 평가 후보의 파일 가명 사본 시험은 742건을 통과했다. 통합 시험에서는 짧은 숫자 계정 대조의 리비전 데이터를 유효한 구조로 구성하고, 제거 결과와 P2의 부품별 검증 오류에 기대값을 맞췄다.

독립 리뷰에서 생존한 변이를 하나씩 적용해 아래 시험이 포착함을 확인했다.

| 변이 | 비활성화한 검사 | pytest `-k` |
| --- | --- | --- |
| M1 | 남은 관계 유형의 대소문자 무시 대조 | `leftover-relationship-type` |
| M5 | 레이블 식별자의 XML 직렬화 뷰 검사 | `label-attribute` |
| M6 | ZIP 썸네일 개수 사전 검사 | `thumbnail_count_is_validated` |
| M8 | ZIP의 원래 항목 이름과 정규화한 이름 대조 | `thumbnail_rejects_windows` |
| R5 | 사용되지 않는 이미지 `Default`의 확장자와 MIME 일치 | `orphan-default-mime` |
| R7 | 워크시트 최상위 `pageSetup`의 단일성 | `duplicate-page-setup` |
| R8 | 프린터 관계 대상의 패키지 절대 경로 또는 규격 상대 경로 대조 | `unsupported-printer-target` |

Excel의 복구 안내 없이 열기, 썸네일 재생성, 장치 기본값에서의 인쇄 레이아웃, 수식 재계산과 재저장, 지원 OS의 서명 후보 인수는 남아 있다. [현재 사양](../specs/protected-runtime.md#편집기가-저장한-개인정보-메타데이터)
