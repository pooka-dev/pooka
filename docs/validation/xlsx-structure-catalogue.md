# XLSX 구조 속성 목록 P3-a 검증

| 제품 `mask`로 발급하고 `verify`로 확인한 사본 | 적용 전 | 초기 P3-a | r1 반영 | r2 반영 | r2 반영 및 P2 경로 보완 | CP-02 목표 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 처음 NER 오탐으로 차단된 표본 | 0/15 | 0/15 | 7/15 | 10/15 | **11/15** | 11/15 |
| 고정 공개 표본 전체 | 0/32 | 0/32 | 7/32 | 10/32 | **11/32** | 11/32 |

r2 반영과 P2 저장 경로 보완을 합친 임시 사본에서 목표를 충족했습니다. 새로 발급된 파일은 `issue_181_2.xlsx`, `issue_184_2.xlsx`, `issue_225.xlsx`, `wb_with_shared_strings.xlsx`입니다. P2 경로 보완 적용 전에는 `issue_184_2.xlsx`가 차단돼 10건이 발급됐습니다. 하위군의 남은 차단은 서식 리터럴, 시트 이름, 미등록 스타일 이름, 검사 텍스트 한도 각 1건입니다.

r3의 개인정보 보호 수정 `477b984`를 같은 P2 통합 사본에 적용해 32개를 다시 실행했습니다. 표의 마지막 열과 파일별 최초 차단 위치 및 검증 발급 여부가 모두 일치했습니다. 발급은 **11/15·11/32**입니다.

r4 후속으로 숫자 식별자 규칙을 좁힌 뒤 같은 P2 통합 사본에서 32개를 다시 검사했습니다. **11/15·11/32**를 유지했고, 아래 파일별 첫 차단과 발급 결과가 모두 같았습니다.

## 재현

- 원본은 umya-spreadsheet 3.1.1의 `tests/test_files/`에 있는 32개입니다. 아래 입력 SHA-256을 전체 대조한 읽기 전용 로컬 사본으로 실행했습니다. 원본 바이트, 보호값, 마스킹 허용을 위해 수정한 공개 자료는 저장소에 포함하지 않았습니다. [umya-spreadsheet 3.1.1 배포 소스](https://static.crates.io/crates/umya-spreadsheet/umya-spreadsheet-3.1.1.crate)
- 준비 브랜치는 `9d290e5`에서 갈라졌습니다. 해당 기준에서 0/32였고, 고정 15개 중 11개는 `rupBuild`에서, 4개는 `xl/calcChain.xml`에서 먼저 막혔습니다. P2의 r2 판본 `1cce2e2`를 별도로 재실행해 15/15의 첫 위치가 `rupBuild`임을 대조했습니다.
- 표는 준비 브랜치 기반 `9d290e5`와 P2 2단계 `943dc96`을 합친 임시 소스 사본에서 측정했습니다. 초기 P3-a는 `7e50e6c`, r1 반영은 `475cf8b`·`dd9bbac`, r2 반영은 `7baa587`입니다. 임시 통합본에서는 새 숫자 검사에 P2 저장 경로 탐지를 연결했습니다. 마지막 열은 같은 구성에 P2 경로 용어 보완 `0dfafd5`를 추가한 결과입니다.
- 제품 서비스 `_operate`의 `mask`·`verify`·`restore`를 빈 방 사전, 프린터 옵션 기본값으로 호출했습니다. 성공 기준은 `mask`가 비어 있지 않은 결과를 내고 `verify`를 통과하는 것입니다. 순차 실행에 별도 HOME·TMPDIR, Seatbelt `deny network*`, `ORT_DISABLE_TELEMETRY=1`을 적용했습니다. 한국어 CPU NER 매니페스트 SHA-256은 `61b55b92854ab1742bb3770ba47caf073ec20db1e2177020d09e9c809544a2c0`, ONNX SHA-256은 `53cd2da73867d0a66ea2bec70b582d164115803788438bd63fd8a9ed365868e7`입니다.
- 비발급 표본은 사후 잔존과 복원이 적용되지 않습니다. Microsoft Excel 열기와 재저장 인수는 별도입니다.

## 파일별 첫 차단

| 파일 | 입력 SHA-256 | 최초 NER 하위군 | 적용 전 | 초기 P3-a | r1 반영 | r2 및 P2 경로 보완 |
| --- | --- | --- | --- | --- | --- | --- |
| `FormulaEvalTestData_Copy.xlsx` | `01b21647d53501e8ec10f4eb522945d41ea3c8d1fdd57f8b0142ec34884c33eb` | — | 부품 · `xl/drawings/vmlDrawing1.vml` | 부품 · `xl/drawings/vmlDrawing1.vml` | 부품 · `xl/drawings/vmlDrawing1.vml` | 부품 · `xl/drawings/vmlDrawing1.vml` |
| `aaa_2.xlsx` | `942ce61fac1b3ce7051d695b2aad4fabba72350738a4c1e43e49f05ccd7df29a` | — | 프린터 설정 기본 차단 | 프린터 설정 기본 차단 | 프린터 설정 기본 차단 | 프린터 설정 기본 차단 |
| `aaa_large_string.xlsx` | `b468f523b2176df62fc18676e0298c6cdb393e5486c7ab4ec4290eb806903775` | — | ZIP 확장 크기 한도 | ZIP 확장 크기 한도 | ZIP 확장 크기 한도 | ZIP 확장 크기 한도 |
| `aaa_theme.xlsx` | `ed24cb9de44194895f5d47ad595ee21fd53b7e4a5635e9c1270386b530ff7c68` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/extLst/ext/calcFeatures/feature@name` | 발급 · 검증 통과 | 발급 · 검증 통과 |
| `book_lock.xlsx` | `393ed8358a0524bac43bb169d53a387987292e330e9a4306d5a6f616533b442a` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/workbookProtection@workbookHashValue` | 발급 · 검증 통과 | 발급 · 검증 통과 |
| `functions-excel-2010.xlsx` | `16a2f714110e538e505d566ff4fdf8267c49ac80b11f87b2b671bac894537b25` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `styleSheet/numFmts/numFmt@formatCode` | NER · `styleSheet/numFmts/numFmt@formatCode` | NER · `numFmt@formatCode` 리터럴 |
| `issue_162.xlsx` | `dd2a88ec4dae0dbf00b412db246154d948be8a07cd78b0f169f1aac6af3f2a26` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/sheets/sheet@name` | NER · `workbook/sheets/sheet@name` | NER · `workbook/sheets/sheet@name` |
| `issue_178.xlsx` | `bf7a5e5509176ba2181c16959f9dbe24eb54b2f62b2bec8f4dc4cb5617b32c02` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/extLst/ext/calcFeatures/feature@name` | 발급 · 검증 통과 | 발급 · 검증 통과 |
| `issue_178_2.xlsx` | `1fd87c6407b4bbac0423f8a85f1eb5110a3772d150802a22c6e78e3649c6d7da` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/extLst/ext/calcFeatures/feature@name` | 발급 · 검증 통과 | 발급 · 검증 통과 |
| `issue_181.xlsx` | `58b74d9939a2c32305d8ffa86ca8e3d9f3b36ebc4bbb9ba918df81dac7bbb89a` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/extLst/ext/calcFeatures/feature@name` | 발급 · 검증 통과 | 발급 · 검증 통과 |
| `issue_181_2.xlsx` | `010e785ea1f104718480f5ed4b008b84f424fe88147fa6a56a06928ef6a4cdd2` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/extLst/ext/calcFeatures/feature@name` | NER · `styleSheet/numFmts/numFmt@formatCode` | 발급 · 검증 통과 |
| `issue_184_2.xlsx` | `339648d94decc4ac6ee1c532b6534a158bf5e18d03fa4b0d649288c25cd26b14` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/extLst/ext/calcFeatures/feature@name` | 정형 규칙·사전 · `styleSheet/fills/fill/patternFill/fgColor` | 발급 · 검증 통과 |
| `issue_185.xlsx` | `ee9f72808d62f16acaf3d171ff58a49d30ec698605fb237b5031da33875ad86e` | 15건 | NER · `workbook/fileVersion@rupBuild` | 저장 경로 계정 잔존 · `workbook/sheets/sheet` | 저장 경로 계정 잔존 | NER · `styleSheet/cellStyles/cellStyle@name` |
| `issue_188_3.xlsx` | `1c0fe025abb7fe1c750646ca57c358e89776e695fadaa42f2dc724db5b2f4683` | — | 부품 · `xl/drawings/drawing1.xml` | 부품 · `xl/drawings/drawing1.xml` | 부품 · `xl/drawings/drawing1.xml` | 부품 · `xl/drawings/drawing1.xml` |
| `issue_194.xlsx` | `b1c0293c1e778f2a7a807c13f54e275b0645615f3549b256c67646ae86862f3e` | — | 부품 · `docProps/thumbnail.wmf` | 부품 · `docProps/thumbnail.wmf` | 부품 · `docProps/thumbnail.wmf` | 부품 · `docProps/thumbnail.wmf` |
| `issue_194_2.xlsx` | `401ea5aa4ecd8ea6f329655c2041752bad387368e433bfc676a5d882d879f997` | — | 부품 · `docProps/thumbnail.wmf` | 부품 · `docProps/thumbnail.wmf` | 부품 · `docProps/thumbnail.wmf` | 부품 · `docProps/thumbnail.wmf` |
| `issue_206.xlsx` | `5d7103a32e5327588dadba1f5e0f5fced791bfe4626e800675eeaf17c932f557` | — | 부품 · `docProps/thumbnail.wmf` | 부품 · `docProps/thumbnail.wmf` | 부품 · `docProps/thumbnail.wmf` | 부품 · `docProps/thumbnail.wmf` |
| `issue_208.xlsx` | `4e7eb582eec866173e0612ec544763644d51f4659cf86a25f70955c1d88d09e0` | — | 부품 · `xl/drawings/drawing1.xml` | 부품 · `xl/drawings/drawing1.xml` | 부품 · `xl/drawings/drawing1.xml` | 부품 · `xl/drawings/drawing1.xml` |
| `issue_215.xlsx` | `a5a7be28d650c276f3be786d7becd40d2c7add8ee200ce8846289d364ac0eff6` | — | 부품 · `xl/tables/table1.xml` | 부품 · `xl/tables/table1.xml` | 부품 · `xl/tables/table1.xml` | 부품 · `xl/tables/table1.xml` |
| `issue_220.xlsx` | `e3abf9161d2bbc2fa2cd16719b6df8069ac3b35c8836c86fe31c498df2cdaefd` | — | 부품 · `docProps/thumbnail.wmf` | 부품 · `docProps/thumbnail.wmf` | 부품 · `docProps/thumbnail.wmf` | 부품 · `docProps/thumbnail.wmf` |
| `issue_222.xlsx` | `00e2e0e29c67557d32c36d07fddb183f59f6324373fed62978af55aaebe3591f` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/extLst/ext/calcFeatures/feature@name` | 발급 · 검증 통과 | 발급 · 검증 통과 |
| `issue_225.xlsx` | `e62d2e6019c89223d9a942e270e98a2276301fcd2eebe4119d2498e7d7bc0e59` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/sheets/sheet@name` | NER · `workbook/sheets/sheet@name` | 발급 · 검증 통과 |
| `issue_233.xlsx` | `66e7e6c6095bee32476bcfd95cfeb723bef0cab008cedb7d8faa60c1be07b263` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `theme/themeElements/fontScheme/majorFont/font@typeface` | 검사 텍스트 한도 | 검사 텍스트 한도 |
| `issue_268.xlsx` | `4719b36022814a3605688cc0be750c82cc2477fb1a38fd69040bc61947ed50b1` | — | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/sheets/sheet@name` | NER · `workbook/sheets/sheet@name` | NER · 수식 문자열 리터럴 |
| `issue_281.xlsx` | `08fcdb8fc6b8eefc304476dcbaa6d333f306d15df7497c882fd1ba34fa54febc` | — | 부품 · `xl/drawings/drawing1.xml` | 부품 · `xl/drawings/drawing1.xml` | 부품 · `xl/drawings/drawing1.xml` | 부품 · `xl/drawings/drawing1.xml` |
| `issue_296.xlsx` | `197e3f0a7f95d97988ecaeb3133fbc32cfa0d3f96501464781ac7662c97a6479` | — | 부품 · `customXml/item1.xml` | 부품 · `customXml/item1.xml` | 부품 · `customXml/item1.xml` | 부품 · `customXml/item1.xml` |
| `issue_297.xlsx` | `7dd6e8a9cecbf87851c5fe3fdf5989aedc6cd12eae3602da126c0a8c244120db` | — | 부품 · `xl/externalLinks/externalLink1.xml` | 부품 · `xl/externalLinks/externalLink1.xml` | 부품 · `xl/externalLinks/externalLink1.xml` | 부품 · `xl/externalLinks/externalLink1.xml` |
| `issue_343.xlsx` | `a6a1ac1ed4a2ff67fdcd6a9df9d26b17e92260d829b97f4c3bceecaecf42a008` | — | 부품 · `docProps/thumbnail.emf` | 부품 · `docProps/thumbnail.emf` | 부품 · `docProps/thumbnail.emf` | 부품 · `docProps/thumbnail.emf` |
| `pr_204.xlsx` | `8c42460efae7300ae7cd90b10a4d4d5ab6a15c2402e1686ebfcb7953ab451190` | — | 부품 · `xl/metadata.xml` | 부품 · `xl/metadata.xml` | 부품 · `xl/metadata.xml` | 부품 · `xl/metadata.xml` |
| `sheet_lock.xlsx` | `0eb97582937aada72e1eaaa8559a04d6943c0038c4cddd2462fe63c2543d7e20` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/extLst/ext/calcFeatures/feature@name` | 발급 · 검증 통과 | 발급 · 검증 통과 |
| `table.xlsx` | `1d452177b7283dae197920a015c63a8acec243018cffce35ae290ee4c187f880` | — | 부품 · `xl/tables/table1.xml` | 부품 · `xl/tables/table1.xml` | 부품 · `xl/tables/table1.xml` | 부품 · `xl/tables/table1.xml` |
| `wb_with_shared_strings.xlsx` | `432c66320096809f0651d37e14d5c0c08b08586b74725578855b33537f11a4be` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/extLst/ext/calcFeatures/feature@name` | 현행 수식 문법 | 발급 · 검증 통과 |

r2에서 불변 위치의 후속 탐지 대상으로 통합 문서의 `fileVersion@rupBuild`, `workbookPr@defaultThemeVersion`, `revisionPtr@documentId`·`xr10:uidLastSave` 속성명, `workbookView@windowWidth`·`windowHeight`·`tabRatio`, `calcPr@calcId`를 확인했습니다. 스타일은 `numFmt@numFmtId`·`formatCode`, `color@rgb`, `xf@numFmtId`, `tableStyles@defaultPivotStyle`, `ext@uri`, `slicerStyles@defaultSlicerStyle`였습니다. 워크시트에는 `tabColor@rgb`, `dimension@ref`, `col@width`·`max`와 숫자 셀 `c/v`가 있었습니다. 사용자 지정 `formatCode`는 전체 탐지 경로를 유지합니다.

## 보호 대조

| 검사 | 결과 |
| --- | --- |
| P1·P2 회귀와 P3-a 단위·제품 검사 | 준비 브랜치 556건, 임시 통합 사본 677건 통과, 각 5건 건너뜀. 파일 가명 사본 회귀만 각각 466건·587건 |
| 정수 속성의 주민번호·전화 값 | 문법에 맞는 리비전 속성 2건과 창 너비 속성 2건의 양성 대조를 차단 |
| 숫자 셀과 표시 서식 | 앞자리 0 없는 리뷰어 전화번호 4건, `070`·국가번호·계좌 라벨·카드·점 구분 주민번호 및 사용자 지정 표시 양성 대조를 마스킹하고 원래 숫자 타입으로 복원. 같은 값이 남은 원본과 다른 방 토큰은 검증에서 거절 |
| 정상 대조와 보수적 차단 | 견적 `12000000` 및 계산 캐시 `13200000` 보존. 같은 12자리 숫자는 계좌 라벨이 있는 열에서만 가림. 해석할 수 없는 식별자형 표시 서식은 차단 |
| 재저장과 내보내기 | 같은 방의 숫자 토큰은 공유·인라인 문자열과 MD·TXT·CSV에서 텍스트로 복원. 가명 사본 검증에서 재배치된 숫자 토큰을 거절하는 시험 2건이 V4 변이를 검출 |
| 파생 수식 캐시 | 가린 숫자의 일부가 있던 캐시 제거, 원래 수식 보존, `fullCalcOnLoad="1"` 설정 확인 |
| 방 사전과 불변 속성 | 방 사전에 있는 빌드 번호와 선행 0이 붙은 숫자 셀을 보호. 앞자리 0이 빠진 전화번호가 있는 창 너비 속성과 주민번호·전화가 있는 리비전 정수 속성을 차단 |
| 저장 식별자 | 합성 왕복에서 전체·부분 표식 잔존 0건, 불변 위치 반복 3건 차단. 저장 식별자가 들어 있는 경로의 가명 사본 검증은 거절 |
| 사용자 문자열과 위치 대조 | 시트명·정의된 이름·부모나 URI가 다른 동명 속성은 일반 탐지 유지 |
| 저장 경로 | 합성 제품 왕복에서 전체·부분 표식 잔존 0건과 공개 수식·표시값 유지, 경로에서 추출한 숫자 계정을 정규화된 속성에서 차단 |

공개 11개에서 가명본과 복원본의 ZIP 부품 242개를 읽고 저장 경로·계정·리비전 식별자의 전체 및 부분 표식 94개의 잔존이 0건임을 확인했습니다. 원본과 가명본·복원본 간 수식 7개가 일치했습니다. 합성 대조에서 요구한 전화·주민번호·카드·계좌 라벨·방 사전·저장 경로 검사에는 신규 미탐이 없었습니다. Excel에서의 개봉과 재저장은 별도 인수 항목입니다. [등록 위치와 규격](../specs/xlsx-structure-catalogue.md)

### r3 지적 반영 후 검증

| 검사 | 결과 |
| --- | --- |
| 선행 0이 없어진 주민·외국인등록번호, 운전면허번호 | 숫자 13개를 일반 머리글과 주민등록번호 머리글에 각각 배치한 양성 대조 26건 모두 가명 처리. 복원에서 저장 숫자 값과 타입 일치 |
| 금액·날짜 및 구조가 맞지 않는 번호 | 정상 금액과 날짜 숫자, 등록번호 조건을 충족하지 않는 대조 5건 모두 숫자로 보존 |
| 수식 캐시 제거 및 차단 | 가려지지 않은 전화·주민번호 입력으로 값을 재구성하는 경우와 `INDIRECT`·`OFFSET`를 포함한 음성 대조 5건 모두 차단. 모든 입력을 가린 직접 참조와 범위 참조 2건에서만 캐시 제거 및 재계산 플래그를 확인 |
| 계좌 머리글 | 병합·2단·장거리 머리글, 통장번호·A/C·Bank·공백 표기, 같은 행의 좌우 라벨과 수식 라벨에서 계좌 양성 대조 16건 가명 처리 |
| 원본과 가명본·복원본 대조 | 발급된 11개에서 사후 검증과 복원 성공. ZIP 부품 242개, 보호 표식 94개 잔존 0, 수식 7개 일치 |
| 회귀 3개 파일 | `test_file_pseudonyms`, `test_document_workflow`, `test_pipeline_contracts`의 순차 오프라인 실행. 준비 브랜치 668건·임시 P2 통합 사본 789건 통과, 각각 4건 건너뜀 |

### r4 후속 숫자 과탐

r4와 같은 난수열을 사용했습니다. Python `random.Random(7)`에서 10자리 정수 200개를 먼저 소비한 뒤 10·11·12자리를 각각 5,000개씩 균등 추출했습니다. 라벨이 없는 숫자를 `identifier_views`에 넣어 주민·전화·운전면허 구조 추론이 보호 대상으로 분류한 비율을 셌습니다.

| 정수 길이 | 변경 전 | 변경 후 |
| --- | ---: | ---: |
| 10자리 | 39.6% | 34.3% |
| 11자리 | 28.9% | 1.4% |
| 12자리 | 19.2% | 17.4% |

리뷰의 선행 0이 빠진 주민번호 6종은 모두 가려지고 숫자로 복원됐습니다. 전화·운전면허·계좌 라벨, Luhn 카드, 정수 속성 차단, 재계산 참조 추적 대조도 다시 확인했습니다. 기존에 발급한 11개의 가명본 및 복원본에서 ZIP 부품 242개를 검사해 전체·부분 표식 94개 잔존 0건과 수식 7개 일치를 확인했습니다. 위 회귀 3개 파일을 동일한 격리 조건으로 순차 실행해 준비 브랜치에서 697건, P2 임시 통합본에서 818건이 통과했고 각각 4건을 건너뛰었습니다.

식별자 구조에 해당하지 않는 금액 105억 원은 `SUM`의 저장 캐시에서도 보존됐습니다. 실제 접두와 길이가 일치하는 금액은 전화번호와 겹칠 수 있고, 12자리 금액도 운전면허 구조와 겹칠 수 있습니다. 예를 들어 `1234567890`은 선행 0을 채운 주민번호 후보에 해당하므로 가려지지 않은 입력으로 만든 `SUM` 캐시에 있으면 차단됩니다.

분할 주민번호를 담은 6자리·7자리 열은 결합 수식의 캐시가 없거나 오래되어 보호값을 담지 않으면 따로 탐지되지 않을 수 있습니다. `게좌번호`나 `acount`처럼 라벨에 오탈자가 있으면 해당 유형의 더 넓은 탐지가 적용되지 않을 수 있습니다. r4의 분할 값 및 오탈자 대조에서 이 한계를 재확인했습니다.

### 숫자 규칙별 기여와 SUM

기준 `e226f69`와 수정 `95d69c4`에서 r4와 같은 난수열을 사용했습니다. 아래 값은 길이별 5,000개 중 각 규칙에 걸린 개수입니다. 중복 행은 두 가지 이상 규칙에 걸린 값의 개수이고, 합계는 고유 값 수입니다. 이 지표는 라벨 없는 정수에 대한 구조 추론만 측정합니다. 실제 업무 금액의 분포나 파일 전체 탐지기의 과탐률은 별도 지표입니다. [측정 스크립트](../../scripts/measure-xlsx-number-rules.py)

| 규칙 | 10자리 기준 → 수정 | 11자리 기준 → 수정 | 12자리 기준 → 수정 |
| --- | ---: | ---: | ---: |
| 0 복원 주민·외국인등록번호 | 589 → 589 | 23 → 23 | 62 → 62 |
| 010 | 75 → 75 | 0 → 0 | 2 → 2 |
| 011·016~019 | 287 → 287 | 1 → 1 | 4 → 4 |
| 서울 | 5 → 5 | 7 → 7 | 0 → 0 |
| 그 밖의 지역번호 | 924 → 831 | 6 → 6 | 10 → 9 |
| 050·070·080 | 138 → 90 | 34 → 34 | 2 → 0 |
| 운전면허 | 0 → 0 | 0 → 0 | 798 → 798 |
| 중복 | 303 → 257 | 0 → 0 | 9 → 9 |
| 합계 | **1,715 → 1,620** | **71 → 71** | **869 → 866** |
| 비율 | **34.30% → 32.40%** | **1.42% → 1.42%** | **17.38% → 17.32%** |

계좌 라벨 탐지는 이 표본에 라벨이 없어 기여가 0입니다. Luhn 카드는 원시 숫자 13자리부터 검사하므로 이 길이에서 직접 일치하는 값도 0입니다. 전화 행에는 국내형과 국가번호 82를 해석한 경우가 모두 포함됩니다.

10자리와 12자리 모두 5% 목표에 미달했습니다. 10자리 정수를 13자리로 채우면 연도는 00이 됩니다. 이때 생년월일과 3·4·7·8 구분을 충족한 수만 589개(11.78%)입니다. 2020년 10월 이후 임의 뒷자리가 발급되므로 이 표본을 구형 체크섬으로 걸러내면 유효한 번호도 놓칠 수 있습니다. 12자리에서는 면허 지역 코드 11~28, 1950년 이후부터 현재까지로 해석할 수 있는 두 자리 발급 연도, 0이 아닌 일련번호가 798개(15.96%)에 겹쳤습니다. 구분 근거가 없는 연도나 일련번호를 추가로 배제하지 않았습니다.

라벨 없는 비서울 지역번호는 가입자 번호의 첫 숫자 0을 제외합니다. 1로 시작하는 가입자 번호는 보호합니다. 080은 국내형 `080-XXX-XXXX` 길이를 검사합니다. 010은 기존부터 선행 0이 빠진 10자리에서 `10`으로 시작하는 경우를 검사합니다. 라벨이 있는 전화번호의 넓은 규칙은 유지합니다. 근거로 오프라인의 `phonenumberslite 9.0.44` 한국 메타데이터에서 `fixed_line`, `mobile`, `toll_free`를 대조했습니다. 해당 모듈의 SHA-256은 `3571e34140d845adf57a809280cd9e3d092f4840c6722026fb887ac6bc593db7`입니다. [한국 번호 메타데이터](https://github.com/daviddrysdale/python-phonenumbers/blob/v9.0.44/python/phonenumbers/data/region_KR.py) · [번호 체계 사양](../specs/xlsx-structure-catalogue.md#숫자-셀과-표시-서식)

고정 NER와 SHA-256을 확인한 원본 32개에서 기준과 수정본이 모두 **16/32**를 발급했습니다. 파일별 발급·차단 결과와 첫 차단 원인, 발급본의 검증·복원 비교 결과도 일치했습니다. P3-a 119개와 P2 24개 프로브, XLDAPR·core 작성자·P1 대조 60개가 통과했습니다. 파일 가명처리·문서 워크플로·파이프라인 계약·Office guard·Office agent 회귀는 1,218건 통과, 환경 의존 13건 건너뜀입니다. 모두 별도 HOME·TMPDIR, 네트워크 차단과 ONNX 텔레메트리 비활성화 상태에서 순차 실행했습니다. [고정 표본 측정](../../scripts/measure-xlsx-protection.py) · [보호 프로브](../../scripts/probe-xlsx-p3.py)

합성 통합 문서에서 같은 시트의 범위와 쉼표로 나열한 참조에 대해 가린 숫자 두 개의 저장값 1·1, 원래 SUM 수식, 파생 캐시 제거를 확인했습니다. 같은 방에서 두 입력을 정확히 복원했고 다른 방 검증은 거절했습니다. 별도 openpyxl 왕복에서도 사본을 숫자 결과 모드로 읽어 1·1을 확인하고 수식 모드로 재저장한 뒤 원래 두 숫자와 SUM 수식을 복원했습니다. Excel 앱에서 열어 재계산하는 수동 인수는 수행하지 않았습니다.
