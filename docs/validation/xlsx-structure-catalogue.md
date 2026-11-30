# XLSX 구조 속성 목록 P3-a 검증

| 제품 `mask`로 발급하고 `verify`로 확인한 사본 | 적용 전 | 초기 P3-a | r1 보호 수정 및 구조 목록 확장 | CP-02 목표 |
| --- | ---: | ---: | ---: | ---: |
| r2 첫 NER 차단 표본 | 0/15 | 0/15 | **7/15** | 11/15 |
| 고정 공개 표본 전체 | 0/32 | 0/32 | **7/32** | 11/32 |

15개 파일에서 `fileVersion@rupBuild` 첫 차단을 해소한 뒤, r1 반영으로 7개가 사후 검증과 같은 방 복원까지 통과했습니다. 하위군의 남은 차단은 사용자 지정 숫자 형식 2건, 시트 이름 2건, 수식 문법 1건, 색조 값의 정형 검사 1건, 저장 경로 계정 잔존 1건, 검사 텍스트 한도 1건입니다. 시트 이름, 사용자 지정 서식의 일반 문구, 수식 문법은 후속 단계입니다.

## 재현

- 원본은 umya-spreadsheet 3.1.1의 `tests/test_files/`에 있는 32개입니다. 아래 입력 SHA-256을 전체 대조한 읽기 전용 로컬 사본으로 실행했습니다. 원본 바이트, 보호값, 마스킹 허용을 위해 수정한 공개 자료는 저장소에 포함하지 않았습니다. [umya-spreadsheet 3.1.1 배포 소스](https://static.crates.io/crates/umya-spreadsheet/umya-spreadsheet-3.1.1.crate)
- 준비 브랜치는 `9d290e5`에서 갈라졌습니다. 해당 기준에서 0/32였고, 고정 15개 중 11개는 `rupBuild`에서, 4개는 `xl/calcChain.xml`에서 먼저 막혔습니다. P2의 r2 판본 `1cce2e2`를 별도로 재실행해 15/15의 첫 위치가 `rupBuild`임을 대조했습니다.
- 아래 표는 `9d290e5`와 P2 2단계 `943dc96`을 충돌 해결한 임시 소스 사본에서 측정했습니다. 초기 P3-a는 `7e50e6c`, r1 보호 수정과 등록 목록 확장은 `475cf8b`·`dd9bbac`을 적용했습니다. 임시 통합본에서 P2 저장 경로 탐지도 새 숫자 검사에 연결했습니다. 준비 브랜치의 기반은 `9d290e5`입니다.
- 제품 서비스 `_operate`의 `mask`·`verify`·`restore`를 빈 방 사전, 프린터 옵션 기본값으로 호출했습니다. 성공 기준은 `mask`가 비어 있지 않은 결과를 내고 `verify`를 통과하는 것입니다. 순차 실행에 별도 HOME·TMPDIR, Seatbelt `deny network*`, `ORT_DISABLE_TELEMETRY=1`을 적용했습니다. 한국어 CPU NER 매니페스트 SHA-256은 `61b55b92854ab1742bb3770ba47caf073ec20db1e2177020d09e9c809544a2c0`, ONNX SHA-256은 `53cd2da73867d0a66ea2bec70b582d164115803788438bd63fd8a9ed365868e7`입니다.
- 비발급 표본은 사후 잔존과 복원이 적용되지 않습니다. Microsoft Excel 열기와 재저장 인수는 별도입니다.

## 파일별 첫 차단

| 파일 | 입력 SHA-256 | r2 하위군 | 적용 전 | 초기 P3-a | r1 반영 |
| --- | --- | --- | --- | --- | --- |
| `FormulaEvalTestData_Copy.xlsx` | `01b21647d53501e8ec10f4eb522945d41ea3c8d1fdd57f8b0142ec34884c33eb` | — | 부품 · `xl/drawings/vmlDrawing1.vml` | 부품 · `xl/drawings/vmlDrawing1.vml` | 부품 · `xl/drawings/vmlDrawing1.vml` |
| `aaa_2.xlsx` | `942ce61fac1b3ce7051d695b2aad4fabba72350738a4c1e43e49f05ccd7df29a` | — | 프린터 설정 기본 차단 | 프린터 설정 기본 차단 | 프린터 설정 기본 차단 |
| `aaa_large_string.xlsx` | `b468f523b2176df62fc18676e0298c6cdb393e5486c7ab4ec4290eb806903775` | — | ZIP 확장 크기 한도 | ZIP 확장 크기 한도 | ZIP 확장 크기 한도 |
| `aaa_theme.xlsx` | `ed24cb9de44194895f5d47ad595ee21fd53b7e4a5635e9c1270386b530ff7c68` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/extLst/ext/calcFeatures/feature@name` | 발급 · 검증 통과 |
| `book_lock.xlsx` | `393ed8358a0524bac43bb169d53a387987292e330e9a4306d5a6f616533b442a` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/workbookProtection@workbookHashValue` | 발급 · 검증 통과 |
| `functions-excel-2010.xlsx` | `16a2f714110e538e505d566ff4fdf8267c49ac80b11f87b2b671bac894537b25` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `styleSheet/numFmts/numFmt@formatCode` | NER · `styleSheet/numFmts/numFmt@formatCode` |
| `issue_162.xlsx` | `dd2a88ec4dae0dbf00b412db246154d948be8a07cd78b0f169f1aac6af3f2a26` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/sheets/sheet@name` | NER · `workbook/sheets/sheet@name` |
| `issue_178.xlsx` | `bf7a5e5509176ba2181c16959f9dbe24eb54b2f62b2bec8f4dc4cb5617b32c02` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/extLst/ext/calcFeatures/feature@name` | 발급 · 검증 통과 |
| `issue_178_2.xlsx` | `1fd87c6407b4bbac0423f8a85f1eb5110a3772d150802a22c6e78e3649c6d7da` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/extLst/ext/calcFeatures/feature@name` | 발급 · 검증 통과 |
| `issue_181.xlsx` | `58b74d9939a2c32305d8ffa86ca8e3d9f3b36ebc4bbb9ba918df81dac7bbb89a` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/extLst/ext/calcFeatures/feature@name` | 발급 · 검증 통과 |
| `issue_181_2.xlsx` | `010e785ea1f104718480f5ed4b008b84f424fe88147fa6a56a06928ef6a4cdd2` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/extLst/ext/calcFeatures/feature@name` | NER · `styleSheet/numFmts/numFmt@formatCode` |
| `issue_184_2.xlsx` | `339648d94decc4ac6ee1c532b6534a158bf5e18d03fa4b0d649288c25cd26b14` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/extLst/ext/calcFeatures/feature@name` | 정형 규칙·사전 · `styleSheet/fills/fill/patternFill/fgColor` |
| `issue_185.xlsx` | `ee9f72808d62f16acaf3d171ff58a49d30ec698605fb237b5031da33875ad86e` | 15건 | NER · `workbook/fileVersion@rupBuild` | 저장 경로 계정 잔존 · `workbook/sheets/sheet` | 저장 경로 계정 잔존 |
| `issue_188_3.xlsx` | `1c0fe025abb7fe1c750646ca57c358e89776e695fadaa42f2dc724db5b2f4683` | — | 부품 · `xl/drawings/drawing1.xml` | 부품 · `xl/drawings/drawing1.xml` | 부품 · `xl/drawings/drawing1.xml` |
| `issue_194.xlsx` | `b1c0293c1e778f2a7a807c13f54e275b0645615f3549b256c67646ae86862f3e` | — | 부품 · `docProps/thumbnail.wmf` | 부품 · `docProps/thumbnail.wmf` | 부품 · `docProps/thumbnail.wmf` |
| `issue_194_2.xlsx` | `401ea5aa4ecd8ea6f329655c2041752bad387368e433bfc676a5d882d879f997` | — | 부품 · `docProps/thumbnail.wmf` | 부품 · `docProps/thumbnail.wmf` | 부품 · `docProps/thumbnail.wmf` |
| `issue_206.xlsx` | `5d7103a32e5327588dadba1f5e0f5fced791bfe4626e800675eeaf17c932f557` | — | 부품 · `docProps/thumbnail.wmf` | 부품 · `docProps/thumbnail.wmf` | 부품 · `docProps/thumbnail.wmf` |
| `issue_208.xlsx` | `4e7eb582eec866173e0612ec544763644d51f4659cf86a25f70955c1d88d09e0` | — | 부품 · `xl/drawings/drawing1.xml` | 부품 · `xl/drawings/drawing1.xml` | 부품 · `xl/drawings/drawing1.xml` |
| `issue_215.xlsx` | `a5a7be28d650c276f3be786d7becd40d2c7add8ee200ce8846289d364ac0eff6` | — | 부품 · `xl/tables/table1.xml` | 부품 · `xl/tables/table1.xml` | 부품 · `xl/tables/table1.xml` |
| `issue_220.xlsx` | `e3abf9161d2bbc2fa2cd16719b6df8069ac3b35c8836c86fe31c498df2cdaefd` | — | 부품 · `docProps/thumbnail.wmf` | 부품 · `docProps/thumbnail.wmf` | 부품 · `docProps/thumbnail.wmf` |
| `issue_222.xlsx` | `00e2e0e29c67557d32c36d07fddb183f59f6324373fed62978af55aaebe3591f` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/extLst/ext/calcFeatures/feature@name` | 발급 · 검증 통과 |
| `issue_225.xlsx` | `e62d2e6019c89223d9a942e270e98a2276301fcd2eebe4119d2498e7d7bc0e59` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/sheets/sheet@name` | NER · `workbook/sheets/sheet@name` |
| `issue_233.xlsx` | `66e7e6c6095bee32476bcfd95cfeb723bef0cab008cedb7d8faa60c1be07b263` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `theme/themeElements/fontScheme/majorFont/font@typeface` | 검사 텍스트 한도 |
| `issue_268.xlsx` | `4719b36022814a3605688cc0be750c82cc2477fb1a38fd69040bc61947ed50b1` | — | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/sheets/sheet@name` | NER · `workbook/sheets/sheet@name` |
| `issue_281.xlsx` | `08fcdb8fc6b8eefc304476dcbaa6d333f306d15df7497c882fd1ba34fa54febc` | — | 부품 · `xl/drawings/drawing1.xml` | 부품 · `xl/drawings/drawing1.xml` | 부품 · `xl/drawings/drawing1.xml` |
| `issue_296.xlsx` | `197e3f0a7f95d97988ecaeb3133fbc32cfa0d3f96501464781ac7662c97a6479` | — | 부품 · `customXml/item1.xml` | 부품 · `customXml/item1.xml` | 부품 · `customXml/item1.xml` |
| `issue_297.xlsx` | `7dd6e8a9cecbf87851c5fe3fdf5989aedc6cd12eae3602da126c0a8c244120db` | — | 부품 · `xl/externalLinks/externalLink1.xml` | 부품 · `xl/externalLinks/externalLink1.xml` | 부품 · `xl/externalLinks/externalLink1.xml` |
| `issue_343.xlsx` | `a6a1ac1ed4a2ff67fdcd6a9df9d26b17e92260d829b97f4c3bceecaecf42a008` | — | 부품 · `docProps/thumbnail.emf` | 부품 · `docProps/thumbnail.emf` | 부품 · `docProps/thumbnail.emf` |
| `pr_204.xlsx` | `8c42460efae7300ae7cd90b10a4d4d5ab6a15c2402e1686ebfcb7953ab451190` | — | 부품 · `xl/metadata.xml` | 부품 · `xl/metadata.xml` | 부품 · `xl/metadata.xml` |
| `sheet_lock.xlsx` | `0eb97582937aada72e1eaaa8559a04d6943c0038c4cddd2462fe63c2543d7e20` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/extLst/ext/calcFeatures/feature@name` | 발급 · 검증 통과 |
| `table.xlsx` | `1d452177b7283dae197920a015c63a8acec243018cffce35ae290ee4c187f880` | — | 부품 · `xl/tables/table1.xml` | 부품 · `xl/tables/table1.xml` | 부품 · `xl/tables/table1.xml` |
| `wb_with_shared_strings.xlsx` | `432c66320096809f0651d37e14d5c0c08b08586b74725578855b33537f11a4be` | 15건 | NER · `workbook/fileVersion@rupBuild` | NER · `workbook/extLst/ext/calcFeatures/feature@name` | 현행 수식 문법 |

r2에서 불변 위치의 후속 탐지 대상으로 통합 문서의 `fileVersion@rupBuild`, `workbookPr@defaultThemeVersion`, `revisionPtr@documentId`·`xr10:uidLastSave` 속성명, `workbookView@windowWidth`·`windowHeight`·`tabRatio`, `calcPr@calcId`를 확인했습니다. 스타일은 `numFmt@numFmtId`·`formatCode`, `color@rgb`, `xf@numFmtId`, `tableStyles@defaultPivotStyle`, `ext@uri`, `slicerStyles@defaultSlicerStyle`였습니다. 워크시트에는 `tabColor@rgb`, `dimension@ref`, `col@width`·`max`와 숫자 셀 `c/v`가 있었습니다. 사용자 지정 `formatCode`는 전체 탐지 경로를 유지합니다.

## 보호 대조

| 검사 | 결과 |
| --- | --- |
| P1·P2 회귀와 P3-a 단위·제품 검사 | r1 반영 준비 브랜치 453건, P2를 합친 임시 사본 574건 통과 |
| 정수 속성의 주민번호·전화 값 | 문법에 맞는 숫자 양성 대조 2건 차단 |
| 숫자 셀과 표시 서식 | 앞자리 0 없는 리뷰어 전화번호 4건, `070`·국가번호·계좌·카드·사번형·점 구분 주민번호 및 사용자 지정 표시 양성 대조를 마스킹하고 원래 숫자 타입으로 복원. 같은 값이 남은 원본과 다른 방 토큰은 검증에서 거절 |
| 정상 대조와 보수적 차단 | 일반 숫자 `1234567`은 보존. 식별자와 비슷할 수 있지만 지원 문법으로 표시를 계산할 수 없는 대조는 차단 |
| 방 사전과 불변 속성 | 방 사전에 있는 빌드 번호와 선행 0이 붙은 숫자 셀을 보호. 앞자리 0이 빠진 전화번호가 있는 창 너비 속성과 주민번호·전화가 있는 리비전 정수 속성을 차단 |
| 저장 식별자 | 합성 왕복에서 전체·부분 표식 잔존 0건, 불변 위치 반복 3건 차단. 저장 식별자가 들어 있는 경로의 가명 사본 검증은 거절 |
| 사용자 문자열과 위치 대조 | 시트명·정의된 이름·부모나 URI가 다른 동명 속성은 일반 탐지 유지 |
| 저장 경로 | 합성 제품 왕복에서 전체·부분 표식 잔존 0건과 공개 수식·표시값 유지, 경로에서 추출한 숫자 계정을 정규화된 속성에서 차단 |

공개 7개에서 가명본과 복원본의 ZIP 부품 156개를 읽고, 원본 저장 경로·계정·리비전 식별자의 전체 및 부분 표식 60개를 확인했습니다. 검사한 표식의 잔존은 0건이었습니다. 이 7개에는 수식이 없으며, 합성 경로 회귀에서 공개 수식과 숫자 값이 보존됐습니다. 정형·사전·저장 경로 양성 대조의 신규 미탐은 0건입니다. [등록 위치와 규격](../specs/xlsx-structure-catalogue.md)
