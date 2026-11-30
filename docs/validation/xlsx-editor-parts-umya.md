# umya-spreadsheet 공개 Excel 표본의 해시와 판정

출처는 umya-spreadsheet 3.1.1 배포 소스의 `tests/test_files/`이다. 배포본의 `Cargo.toml`과 `LICENSE`는 MIT 라이선스를 명시한다. 파일에는 원래 저장 경로가 있어, 검증에서는 SHA-256을 대조한 읽기 전용 사본을 사용했다. 합성 회귀는 동일한 `Choice Requires="x15"`와 자식의 인라인 `xmlns:x15ac`를 재현한다.

해당 디렉터리의 XLSX 75개 중 `absPath`가 있는 표본 32개를 시험했다. 32개 모두 기준에서 경로 처리가 차단됐고, 수정 뒤 경로가 제거됐다. 라이브러리는 빈 외부 탐지기로 생성·검증·복원을 시험했다. `0dfafd5`에서 측정한 제품 열은 고정 한국어 NER과 정형 규칙을 사용하는 가명 사본 발급 결과다.

| 파일 | 입력 SHA-256 | 라이브러리 | 제품의 첫 차단 원인 |
| --- | --- | --- | --- |
| `tests/test_files/FormulaEvalTestData_Copy.xlsx` | `01b21647d53501e8ec10f4eb522945d41ea3c8d1fdd57f8b0142ec34884c33eb` | 패키지·수식 제한 | 지원 밖 패키지 부품 |
| `tests/test_files/aaa_2.xlsx` | `942ce61fac1b3ce7051d695b2aad4fabba72350738a4c1e43e49f05ccd7df29a` | 프린터 설정 | 기본 프린터 설정 차단 |
| `tests/test_files/aaa_large_string.xlsx` | `b468f523b2176df62fc18676e0298c6cdb393e5486c7ab4ec4290eb806903775` | 패키지·수식 제한 | 확장 크기 한도 |
| `tests/test_files/aaa_theme.xlsx` | `ed24cb9de44194895f5d47ad595ee21fd53b7e4a5635e9c1270386b530ff7c68` | 통과 | `fileVersion@rupBuild` NER 오탐 |
| `tests/test_files/book_lock.xlsx` | `393ed8358a0524bac43bb169d53a387987292e330e9a4306d5a6f616533b442a` | 통과 | `fileVersion@rupBuild` NER 오탐 |
| `tests/test_files/functions-excel-2010.xlsx` | `16a2f714110e538e505d566ff4fdf8267c49ac80b11f87b2b671bac894537b25` | 패키지·수식 제한 | `fileVersion@rupBuild` NER 오탐 |
| `tests/test_files/issue_162.xlsx` | `dd2a88ec4dae0dbf00b412db246154d948be8a07cd78b0f169f1aac6af3f2a26` | 통과 | `fileVersion@rupBuild` NER 오탐 |
| `tests/test_files/issue_178.xlsx` | `bf7a5e5509176ba2181c16959f9dbe24eb54b2f62b2bec8f4dc4cb5617b32c02` | 통과 | `fileVersion@rupBuild` NER 오탐 |
| `tests/test_files/issue_178_2.xlsx` | `1fd87c6407b4bbac0423f8a85f1eb5110a3772d150802a22c6e78e3649c6d7da` | 통과 | `fileVersion@rupBuild` NER 오탐 |
| `tests/test_files/issue_181.xlsx` | `58b74d9939a2c32305d8ffa86ca8e3d9f3b36ebc4bbb9ba918df81dac7bbb89a` | 통과 | `fileVersion@rupBuild` NER 오탐 |
| `tests/test_files/issue_181_2.xlsx` | `010e785ea1f104718480f5ed4b008b84f424fe88147fa6a56a06928ef6a4cdd2` | 통과 | `fileVersion@rupBuild` NER 오탐 |
| `tests/test_files/issue_184_2.xlsx` | `339648d94decc4ac6ee1c532b6534a158bf5e18d03fa4b0d649288c25cd26b14` | 통과 | `fileVersion@rupBuild` NER 오탐 |
| `tests/test_files/issue_185.xlsx` | `ee9f72808d62f16acaf3d171ff58a49d30ec698605fb237b5031da33875ad86e` | 통과 | `fileVersion@rupBuild` NER 오탐 |
| `tests/test_files/issue_188_3.xlsx` | `1c0fe025abb7fe1c750646ca57c358e89776e695fadaa42f2dc724db5b2f4683` | 패키지·수식 제한 | 지원 밖 패키지 부품 |
| `tests/test_files/issue_194.xlsx` | `b1c0293c1e778f2a7a807c13f54e275b0645615f3549b256c67646ae86862f3e` | 패키지·수식 제한 | 지원 밖 패키지 부품 |
| `tests/test_files/issue_194_2.xlsx` | `401ea5aa4ecd8ea6f329655c2041752bad387368e433bfc676a5d882d879f997` | 패키지·수식 제한 | 지원 밖 패키지 부품 |
| `tests/test_files/issue_206.xlsx` | `5d7103a32e5327588dadba1f5e0f5fced791bfe4626e800675eeaf17c932f557` | 패키지·수식 제한 | 지원 밖 패키지 부품 |
| `tests/test_files/issue_208.xlsx` | `4e7eb582eec866173e0612ec544763644d51f4659cf86a25f70955c1d88d09e0` | 패키지·수식 제한 | 지원 밖 패키지 부품 |
| `tests/test_files/issue_215.xlsx` | `a5a7be28d650c276f3be786d7becd40d2c7add8ee200ce8846289d364ac0eff6` | 패키지·수식 제한 | 지원 밖 패키지 부품 |
| `tests/test_files/issue_220.xlsx` | `e3abf9161d2bbc2fa2cd16719b6df8069ac3b35c8836c86fe31c498df2cdaefd` | 패키지·수식 제한 | 지원 밖 패키지 부품 |
| `tests/test_files/issue_222.xlsx` | `00e2e0e29c67557d32c36d07fddb183f59f6324373fed62978af55aaebe3591f` | 통과 | `fileVersion@rupBuild` NER 오탐 |
| `tests/test_files/issue_225.xlsx` | `e62d2e6019c89223d9a942e270e98a2276301fcd2eebe4119d2498e7d7bc0e59` | 패키지·수식 제한 | `fileVersion@rupBuild` NER 오탐 |
| `tests/test_files/issue_233.xlsx` | `66e7e6c6095bee32476bcfd95cfeb723bef0cab008cedb7d8faa60c1be07b263` | 텍스트 검사 한도 | `fileVersion@rupBuild` NER 오탐 |
| `tests/test_files/issue_268.xlsx` | `4719b36022814a3605688cc0be750c82cc2477fb1a38fd69040bc61947ed50b1` | 패키지·수식 제한 | `fileVersion@rupBuild` NER 오탐 |
| `tests/test_files/issue_281.xlsx` | `08fcdb8fc6b8eefc304476dcbaa6d333f306d15df7497c882fd1ba34fa54febc` | 패키지·수식 제한 | 지원 밖 패키지 부품 |
| `tests/test_files/issue_296.xlsx` | `197e3f0a7f95d97988ecaeb3133fbc32cfa0d3f96501464781ac7662c97a6479` | 패키지·수식 제한 | 지원 밖 패키지 부품 |
| `tests/test_files/issue_297.xlsx` | `7dd6e8a9cecbf87851c5fe3fdf5989aedc6cd12eae3602da126c0a8c244120db` | 패키지·수식 제한 | 지원 밖 패키지 부품 |
| `tests/test_files/issue_343.xlsx` | `a6a1ac1ed4a2ff67fdcd6a9df9d26b17e92260d829b97f4c3bceecaecf42a008` | 패키지·수식 제한 | 지원 밖 패키지 부품 |
| `tests/test_files/pr_204.xlsx` | `8c42460efae7300ae7cd90b10a4d4d5ab6a15c2402e1686ebfcb7953ab451190` | 패키지·수식 제한 | 지원 밖 패키지 부품 |
| `tests/test_files/sheet_lock.xlsx` | `0eb97582937aada72e1eaaa8559a04d6943c0038c4cddd2462fe63c2543d7e20` | 통과 | `fileVersion@rupBuild` NER 오탐 |
| `tests/test_files/table.xlsx` | `1d452177b7283dae197920a015c63a8acec243018cffce35ae290ee4c187f880` | 패키지·수식 제한 | 지원 밖 패키지 부품 |
| `tests/test_files/wb_with_shared_strings.xlsx` | `432c66320096809f0651d37e14d5c0c08b08586b74725578855b33537f11a4be` | 패키지·수식 제한 | `fileVersion@rupBuild` NER 오탐 |

## 지원 밖 부품이 있는 14개 파일

독립 리뷰 2라운드에서 확인한 분류다. 한 파일에 여러 부품이 있을 수 있다.

| 부품 | 파일 | 내용 |
| --- | --- | --- |
| `docProps/thumbnail.wmf`·`thumbnail.emf` | `issue_194.xlsx`, `issue_194_2.xlsx`, `issue_206.xlsx`, `issue_220.xlsx`, `issue_343.xlsx`, `issue_188_3.xlsx` | 시트 렌더를 담는 불투명 이미지 |
| `xl/metadata.xml` | `issue_206.xlsx`, `pr_204.xlsx` | 동적 배열 메타데이터 |
| `docMetadata/LabelInfo.xml` | `issue_281.xlsx` | MIP 레이블 식별자 |
| `xl/tables/` | `issue_215.xlsx`, `table.xlsx` | 열 이름을 포함한 표 구조 |
| 메모·VML | `FormulaEvalTestData_Copy.xlsx` | 메모 본문·작성자 |
| 그림·차트·이미지·컨트롤 | `issue_188_3.xlsx`, `issue_208.xlsx`, `issue_281.xlsx` | 렌더 데이터와 차트 캐시 텍스트 |
| `customXml` | `issue_296.xlsx` | 임의 XML |
| `externalLinks` | `issue_297.xlsx` | 외부 경로·통합 문서 이름 |

`aaa_large_string.xlsx`는 ZIP의 확장 크기가 약 26 MB로, 16 MiB 한도에서 차단됐다. `issue_268.xlsx`는 배열 계산 체인 부품 검증을 통과했다. 제품은 Excel 빌드 번호에서 먼저 차단했고, 빈 탐지기의 라이브러리 시험은 후속 수식 검사에서 차단했다.

## Office 보호 통합 후 재검증

같은 해시의 표본 32개에서 저장 경로가 제거됐다. 라이브러리 왕복은 10개, 고정 NER을 적용한 제품 왕복은 0개였다. 병합 전 라이브러리에서 통과한 `issue_185.xlsx`는 핵심 속성 작성자가 한 글자여서 사본 발급이 차단됐다. 짧은 경로 계정은 전체 경로로 가리는 규칙을 유지하고, 핵심 속성에 기록된 작성자는 반복을 안전하게 가릴 수 있어야 발급한다.

[검증 범위와 실기기 인수](xlsx-editor-parts.md)
