# Word·한컴 재저장 문서의 제품 경로 측정

1단계까지의 가명 사본 발급은 DOCX **0/10**, HWPX **0/10**으로 각각 목표 8/10에 미달했습니다. 두 형식에서 각각 발급을 예상한 8건이 차단됐고 보호 차단 대조 2건씩은 계속 차단됐습니다. Word에서 `cols@space` 구조 오탐 3건을 해소한 뒤 스타일 관련 값의 후속 차단을 확인했습니다. 한컴 10건의 첫 차단은 ZIP 부품 검사였습니다. 뒤이어 만나는 구조 속성·본문·미리보기의 차단 위치는 아래 독립 진단에 기록했습니다. 공개 표본의 기존 성공 회귀는 0건이며 기준선 성공 분모도 0건입니다.

## 자료와 실행 조건

- DOCX는 Apache POI `52401ba0d834014c098a60873f24022ee401df3f`의 `test-data/document/`에서 구역·단·스타일·필드·그림·임베딩을 선택했습니다. 문서의 응용 프로그램 속성은 Microsoft Office Word 12·14·15입니다. [공개 저장본](https://github.com/apache/poi/tree/52401ba0d834014c098a60873f24022ee401df3f/test-data/document) · [배포 고지](https://poi.apache.org/legal.html)
- HWPX는 rhwp `bc38ff55a7e8acb65aebebe237dca0542480d381`의 `samples/hwpx/`에서 빈 문서·표·각주·문단·가로 용지·수식·그림을 선택했습니다. 버전 부품은 Hancom Office Hangul 11·12와 XML 1.2·1.4·1.5를 표시합니다. 버전은 파일에 기록된 값입니다. 각 편집기를 직접 실행한 재저장 인수는 별도로 남아 있습니다. [공개 저장본](https://github.com/edwardkim/rhwp/tree/bc38ff55a7e8acb65aebebe237dca0542480d381/samples/hwpx) · [저장소 라이선스](https://github.com/edwardkim/rhwp/blob/bc38ff55a7e8acb65aebebe237dca0542480d381/LICENSE)
- 개별 문서의 재배포 권리와 메타데이터 반입을 승인할 근거가 없어 원본을 커밋하지 않았습니다. 형식별 파일 경로·SHA-256·기대 판정을 첫 실행 전에 고정했습니다. 자동 회귀에는 프로젝트의 합성 문서와 기존 테스트 픽스처를 사용합니다. [20개 입력 매니페스트](word-hwpx-corpus.json)
- 비교 대상은 P2 Office 1단계 통합 `7caf9de`, P3-a·b 작업 기준 `e226f69`, P3-c 구현 `21f3eb1`입니다. 앞의 두 버전은 20건 모두 같은 첫 위치에서 멈췄습니다. 각 제품 요청은 임시 HOME, macOS Seatbelt 네트워크 차단, `ORT_DISABLE_TELEMETRY=1`, NER 매니페스트 SHA-256 `61b55b92854ab1742bb3770ba47caf073ec20db1e2177020d09e9c809544a2c0`, 빈 방 사전을 사용했습니다. 파일별로 새 금고를 생성해 순차 실행했습니다.

## 파일별 첫 차단

| 공개 파일 | 기대 | P2 및 P3-a·b 기준 | P3-c 및 1단계 최종 코드 `a304efb` |
| --- | --- | --- | --- |
| `EmptyDocumentWithHeaderFooter.docx` | 발급 | `word/document.xml`의 `cols@space` | `word/header3.xml`의 `pStyle@val` |
| `DiffFirstPageHeadFoot.docx` | 발급 | `word/document.xml`의 `cols@space` | `word/footer2.xml`의 `pStyle@val` |
| `ComplexNumberedLists.docx` | 발급 | 미지원 부품 `word/stylesWithEffects.xml` | 미지원 부품 `word/stylesWithEffects.xml` |
| `NoHeadFoot.docx` | 발급 | `word/document.xml`의 `cols@space` | `word/styles.xml`의 `lsdException@name` |
| `WithTabs.docx` | 발급 | 미지원 부품 `word/stylesWithEffects.xml` | 미지원 부품 `word/stylesWithEffects.xml` |
| `Numbering.docx` | 발급 | `word/document.xml`의 `bookmarkStart@name` | `word/document.xml`의 `bookmarkStart@name` |
| `Styles.docx` | 발급 | `word/document.xml`의 `pStyle@val` | `word/document.xml`의 `pStyle@val` |
| `FldSimple.docx` | 발급 | 미지원 부품 `word/stylesWithEffects.xml` | 미지원 부품 `word/stylesWithEffects.xml` |
| `VariousPictures.docx` | 차단 | 미지원 부품 `word/media/image1.wmf` | 미지원 부품 `word/media/image1.wmf` |
| `EmbeddedDocument.docx` | 차단 | 미지원 내장 워크북 | 미지원 내장 워크북 |
| `blank_hwpx.hwpx` | 발급 | 미지원 부품 `META-INF/container.rdf` | 미지원 부품 `META-INF/container.rdf` |
| `basic-table-01.hwpx` | 발급 | 미지원 부품 `META-INF/container.rdf` | 미지원 부품 `META-INF/container.rdf` |
| `footnote-01.hwpx` | 발급 | 미지원 부품 `META-INF/container.rdf` | 미지원 부품 `META-INF/container.rdf` |
| `para-001.hwpx` | 발급 | 미지원 부품 `META-INF/container.rdf` | 미지원 부품 `META-INF/container.rdf` |
| `para-unit-01.hwpx` | 발급 | 미지원 부품 `META-INF/container.rdf` | 미지원 부품 `META-INF/container.rdf` |
| `landscape-001.hwpx` | 발급 | 미지원 부품 `META-INF/container.rdf` | 미지원 부품 `META-INF/container.rdf` |
| `table-text.hwpx` | 발급 | 미지원 부품 `Scripts/headerScripts.js` | 미지원 부품 `Scripts/headerScripts.js` |
| `eq-002.hwpx` | 발급 | 미지원 부품 `META-INF/container.rdf` | 미지원 부품 `META-INF/container.rdf` |
| `tb-img-03.hwpx` | 차단 | 미지원 부품 `BinData/image1.png` | 미지원 부품 `BinData/image1.png` |
| `ta-pic-001-r.hwpx` | 차단 | 미지원 부품 `BinData/image1.bmp` | 미지원 부품 `BinData/image1.bmp` |

r1 대상 `fa26a6b`에서는 `NoHeadFoot.docx`가 `word/fontTable.xml`의 `panose1@val`에서 먼저 막혔습니다. r2 후보에서 이 글꼴 표를 통과했고, 20건 모두 위 표의 P3-c 첫 차단 위치와 일치했습니다.

머리말·바닥말의 `pStyle@val`은 이름으로 연결하는 스타일 참조이며, `lsdException@name`과 책갈피명도 사용자가 바꿀 수 있습니다. DOCX에 추가된 스타일 부품과 HWPX의 RDF·스크립트·이미지에 새 허용이나 제거 동작을 도입하지 않았습니다. 이 결과로 공개 저장본의 본문·표 복원이나 사본의 잔존을 측정할 수 없습니다.

## 파일별 전체 차단 사슬과 본문 검사

P3-c 독립 리뷰는 같은 20개 입력과 고정 NER로 `3a07104`의 결과를 재현했습니다. 아래 표는 별도의 진단 사본에서 부품·속성·노드의 차단을 기록한 뒤 계속 진행해 확인한 경로입니다. 단계별 수치는 해당 범주를 임시로 통과시킨 실험의 발급 수입니다. 제품 경로에서 측정한 발급 수는 첫 표의 0/10씩입니다.

- P-1. `docProps/app.xml`의 Company에 작성자 이름의 일부가 겹치면 검증 단계의 구성요소 검사에서 막힙니다. 마스킹 단계에서는 이 중복을 처리하지 못했습니다.
- P-2. 검증 때 가명 토큰 사이의 조각에 NER을 다시 적용하면서 원문을 통째로 검사할 때와 결과가 달라집니다. 조사, 숫자 접두부, 단일 영문 글자에서 재현됐습니다.
- P-3. Word 바닥말의 NER 스팬이 위치 탭 `w:ptab`을 가로지르면 문단 치환이 중단됩니다.

### DOCX

| 파일 | 기대 | 차단 사슬 (순서는 대략적인 처리 순) | 남는 원인 |
| --- | --- | --- | --- |
| EmptyDocumentWithHeaderFooter | 발급 | header/footer `pStyle@val`(독일어 ID `Kopfzeile`/`Fuzeile`) → theme `theme/clrScheme/fontScheme/fmtScheme@name=Larissa(-Design)` → settings `hyphenationZone` → styles `lsdException@name`, `style@styleId`, `w:name@val`(`Kopfzeile Zchn`), `basedOn`/`link`, `rsid@val`, `tblInd\|top\|left\|bottom\|right@type=dxa`, `tab@pos` → **app `Company` 작성자 구성요소 잔존(P-1)** | W1+W2+WC에서 발급 |
| DiffFirstPageHeadFoot | 발급 | footer `pStyle@val=Footer` → `ptab@relativeTo` → **footer1 본문 NER 스팬의 ptab 횡단(P-3)** → settings `drawingGridHorizontalSpacing`, `spidmax` → styles 계열 → app `Characters`/`CharactersWithSpaces` | P-3 수정 후 발급 예상 |
| ComplexNumberedLists | 발급 | 부품 `stylesWithEffects.xml`(+Override·관계) → `bookmarkStart@name=_GoBack` → `spidmax` → styles 계열 → numbering `tmpl`/`lvl@tplc`/`numFmt@val` → app `CharactersWithSpaces` → **본문 `J` 잔존(P-2)** | P-2 수정 후 발급 예상 |
| NoHeadFoot | 발급 | styles `lsdException@name`, `rsid`, `color@themeShade`, `dxa`, `w:name`(`Heading 1 Char`), `basedOn` | W1+W2에서 발급 |
| WithTabs | 발급 | `stylesWithEffects.xml` + `customXml/item1.xml`·`itemProps1.xml`·rels(빈 참고문헌 Sources) → `_GoBack` → theme `srgbClr`의 `mc`·`a14` 네임스페이스 → settings·styles 계열 | W1+W2+W3에서 발급 |
| Numbering | 발급 | `_GoBack` → theme 이름 → settings → styles → numbering `tmpl`/`tplc`/`rFonts=Symbol`/`numFmt`/`mc:AlternateContent(Requires=w14, numFmt format="α, β, γ, ...")` → fontTable `font@name`·`altName` → app `AppVersion=15.0000` → **app Company(P-1)** | W1+W2+WC+W4에서 발급 |
| Styles | 발급 | document `pStyle@val=berschrift1`(독일어) → theme 이름 → settings → styles → **app Company(P-1)** | W1+W2+WC에서 발급 |
| FldSimple | 발급 | `stylesWithEffects.xml` → `fldSimple`(instr ` FILENAME \* MERGEFORMAT `) → `_GoBack` → theme `mc`/`a14` → settings·styles | W1+W2+W3+W4에서 발급 |
| VariousPictures | 차단 | `word/media/*.wmf\|png\|jpeg\|emf` → `w:drawing`/`pic`, 개체 EMU 치수 → **app Company** | 계속 차단(대조) |
| EmbeddedDocument | 차단 | `embeddings/*.xls`, `media/image1.emf` → VML `shapetype`·`OLEObject` | 계속 차단(대조) |

### HWPX

| 파일 | 기대 | 차단 사슬 | 남는 원인 |
| --- | --- | --- | --- |
| blank_hwpx | 발급 | `META-INF/container.rdf`(rdf·pkg# 네임스페이스, `about`/`resource`) → `container.xml rootfile@media-type=application/rdf+xml` → `content.hpf opf:language=ko` → `version.xml HCFVersion@application/appVersion` → header `style@name/engName`, `typeInfo@familyType`, `hc:intent\|left\|prev\|next@value`, `lineSpacing@value`(switch 안), `underline\|strikeout\|outline\|shadow@type/shape`, `shadow@color`, `compatibleDocument@targetProgram=HWP201X`, `font@face=한컴바탕` → section `lineseg@*`, `p@id`, `pagePr` 하위 `offset@*` | H1에서 발급 |
| basic-table-01 | 발급 | blank 사슬 + `cellMargin`/`outMargin`, `tbl@pageBreak`, `sz@*`, `pos@*` | H1에서 발급 |
| eq-002 | 발급 | blank 사슬 + `hp:equation@font/id/dropcapstyle` + `hp:script` 수식 텍스트(위험 태그) + `tab@width` | H1+H3에서 발급 |
| footnote-01 | 발급 | blank 사슬 + `footNote@instId`, `autoNumFormat@prefixChar` → **본문 `이란` 재탐지(P-2)** | P-2 |
| landscape-001 | 발급 | blank 사슬 + 가로 용지 → **본문 `(△37…` 주변 재탐지(P-2)** | P-2 |
| para-001 | 발급 | blank 사슬 → **본문 고전 문장 재탐지(P-2)** | P-2 |
| para-unit-01 | 발급 | blank 사슬 + `opf:title`(사용자 제목, 반복 한글) → **PrvText 재탐지(P-2)** | P-2(+제목 마스킹·제거) |
| table-text | 발급 | `Scripts/headerScripts.js`·`sourceScripts.js`(기본 템플릿 스텁) + `content.hpf item@href/media-type` → blank 사슬 → **본문 `87,804,` 재탐지(P-2)** | H2+P-2 |
| tb-img-03 | 차단 | `BinData/image1.png` → `hp:pic`, 행렬·클립 치수, `shapeComment`(원본 그림 파일명) | 계속 차단(대조) |
| ta-pic-001-r | 차단 | `BinData/image1.bmp`·`image2.bmp` → 위와 같음 | 계속 차단(대조) |

### 단계별 측정 발급 수 (고정 NER, 대조 차단 유지)

| 단계 | DOCX | HWPX |
| --- | ---: | ---: |
| 리뷰 기준 3a07104 | 0 | 0 |
| W1 Word 구조 값(설정·표 여백 형식·탭·테마 이름·번호·글꼴·app 통계·`_GoBack`·테마 mc/a14) | 0 | – |
| W1+W2 스타일 이름·ID·참조 | 1 | – |
| W1+W2+WC 회사명 처리(P-1) | 3 | – |
| W1+W2+WC+W3 `stylesWithEffects`·customXml 제거 | 4 | – |
| W1+W2+WC+W4 `fldSimple`·번호 `AlternateContent` | 4 | – |
| W1~W4+WC | **6** | – |
| + P-2·P-3 본문 스팬 수정 | **8 (예상, 미측정)** | – |
| H1 container.rdf 문법, rdf media-type, 약 65개 속성 쌍(switch 경로 포함), language/title | – | 3 |
| H1+H3 수식 스크립트·`tab@width` | – | 3 |
| H1+H2+H3 Scripts 제거와 매니페스트 정리 | – | 3 |
| + P-2 본문·PrvText 재탐지 수정 | – | **8 (예상, 미측정)** |

본문과 미리보기의 P-2, 위치 탭의 P-3를 처리했을 때의 8/10은 예상치입니다. 이미지·임베딩 대조는 계속 차단 대상으로 둡니다.

## 합성 대조와 회귀

- `test_file_pseudonyms.py` **987개 통과**. 새 Word·한컴 제품 왕복 2건은 문맥 안의 NER 인명과 정형 전화번호를 가리고, 발급·검증·같은 방 복원을 통과했습니다. 사본의 ZIP 엔트리명·바이트와 디코딩한 본문에서 정해 둔 전체·부분 표식 잔존은 **0건**이었습니다. UTF-8, UTF-16 LE·BE로 대조하고 Word 문단과 한컴 표가 들어 있는 섹션의 복원 XML, 한컴 미리보기의 복원 바이트를 비교했습니다. 기존 P2 시험은 주석 위치, 강제 작성자 용어, 다른 방과 변조 토큰도 확인합니다.
- 8자리 16진수 문법 안의 달력 날짜·국내 전화 후보, 잘못된 rsid·paraId, 숫자 치수에 넣은 전화·주민번호·카드, 계좌 라벨, 글꼴명 안의 인명, 누락·중복 참조에 대한 차단을 확인했습니다. `cols@space`의 부품 안 위치·속성 URI·미등록 속성 대조는 일반 탐지가 유지되는지 검사합니다.
- 같은 고정 NER 조건에서 공개 XLSX 32개를 제품 경로로 다시 측정했습니다. 기준 `e226f69`와 후보 `21f3eb1`은 모두 **16/32**, 신규 차단과 신규 발급은 각각 0건입니다. [XLSX 측정 도구](../../scripts/measure-xlsx-protection.py)
- 변경 파일의 Ruff 검사와 포맷 검사를 통과했습니다. 런타임 모듈의 ty 검사에는 기존 설정 규칙 이름 변경 경고 4개가 있었습니다. 오프라인 wheel의 구조 목록·형식 처리·테마 모듈 바이트가 후보 소스와 일치했습니다.
- 서명 설치본의 Word·한컴 버전별 열기·재저장, 복구 경고, 실제 편집 결과는 인수 대기입니다.

## 통합 후속 보호 회귀

통합 기준 `f7df660`에 포함된 P3-c 변경의 독립 리뷰에서 한컴 본문에 계좌 라벨을 두고 헤더 줄 간격에 10자리 값을 넣자 24건 중 15건이 발급됐습니다. 후속 시험은 리뷰에 공개된 값 3개와 별도로 고정한 값 21개를 사용합니다.

| 후속 시험 | 결과 |
| --- | --- |
| 고정 NER 발급 경로, 본문 Account + 한컴 헤더 줄 간격 / Word 스타일 문단 간격 | 형식별 24건 모두 차단. 같은 라벨과 간격 160은 두 형식 모두 발급 |
| 정형 탐지 대조, 리뷰 값 3개 × 2개 형식 | 본문이 ‘문서’이면 발급·검증, ‘계좌번호’이면 발급 차단. 이미 발급한 사본의 본문만 ‘계좌번호’로 변경해도 검증 차단 |
| 라벨 수집을 끈 변이 | 정형 탐지 대조 6건 모두 실패. 고정 NER는 라벨이 없어도 이 값 3개를 검출하므로 라벨 검사는 정형 경로에서도 독립적으로 확인 |
| Word 저장 ID·수정 ID | 설정에서 두 docId 제거, 본문에 반복한 값 가림, 설정에 ID를 다시 넣은 사본 검증 거절. 표 행·콘텐츠 컨트롤 안 문단의 정상 rsid 발급, 잘못된 8자리 문법 차단 |
| XLSX 숫자 대체 검사의 세 변이 | 대체값 보호 검사 생략, 저장값 1 확인 생략, 같은 시트 SUM 위치 확인 생략 시 각각 해당 하위 경로 시험 1건 실패 |

네트워크를 차단한 임시 HOME에서 고정 NER와 함께 파일 가명 사본·문서 워크플로·파이프라인 계약·Office 가드·Office 에이전트 시험을 실행해 1,323건이 통과했습니다. RapidOCR 2건, 네이티브 Claude와 리스닝 소켓 1건, 번들 kordoc 1건, OfficeCLI 9건은 실행 조건을 충족하지 않아 건너뛰었습니다. `fa26a6b`의 최초 개발 시험은 공개 저장본 20건의 발급률을 재측정하지 않았습니다. 위의 전체 차단 사슬은 P3-c 독립 리뷰 기준입니다.

## r1 지적 수정 후 재측정

- **제품 회귀.** 임시 HOME에서 네트워크를 차단하고 고정 NER로 파일 가명 사본·문서 워크플로·파이프라인 계약·Office 가드·Office 에이전트를 실행해 **1,365건 통과, 13건 건너뜀**을 확인했습니다. 건너뛴 실행 조건은 위 최초 후속판과 같습니다.
- **16진 ID와 글꼴 표.** 고정 NER 제품 경로에서 난수 시드 20261130으로 문서 100개를 만들었습니다. 각 문서의 빈 문단 100개에 순서대로 1 이상 2³¹ 미만의 paraId·textId와 0 이상 2³² 미만의 rsidR을 하나씩 뽑아 8자리 16진수로 저장했습니다. 같은 입력에서 최초 후속판 `fa26a6b`는 **61/100 차단**, r2 후보는 **0/100 차단**이었습니다. Times New Roman과 Cambria의 20자리 PANOSE, 중첩 표·콘텐츠 컨트롤과 머리말의 문단 ID도 각각 발급됐습니다. 방 사전에 넣은 ID는 차단됐습니다.
- **10진 구조 속성.** 용지 코드·언어 ID·문단 번호 글자 참조·표 ID 네 위치에서 전화형, 계좌 라벨이 붙은 값과 날짜형을 검사했습니다. 다른 섹션에 `1001`과 `01001`로 저장한 중복 표 ID는 차단됐습니다. 본문 들여쓰기와 한컴 표 바깥 여백에서 구조 숫자 검사 분기를 제거한 변이는 새 대조 시험 두 건 모두에서 검출됐습니다.
- **공개 저장본.** 고정 해시의 POI·rhwp 자료로 측정한 r2 후보 발급률은 DOCX **0/10**, HWPX **0/10**입니다. 새로 해소된 PANOSE 회귀는 첫 차단 위치와 독립 글꼴 표본에서 확인했습니다. 해시를 대조한 umya XLSX 32건은 `fa26a6b`와 `c80496f` 모두 **16/32 발급**이었고 파일별 결과도 모두 같았습니다. 8/10 목표에 남아 있는 파일별 차단 사슬은 위에 기록했습니다.

## r2 표 ID 수정과 1단계 최종 결과

공개 rhwp 한컴 문서 10건에서 표 ID 9개를 확인했습니다. 각 ID를 발급 가능한 합성 HWPX 한 건의 표에 넣고 본문에 ‘계좌번호’를 적은 뒤, 같은 고정 NER 제품 경로에서 확인했습니다. 무작위 대조는 시드 20261130으로 10억 이상 2³¹ 미만에서 중복 없이 30개를 추출했습니다.

| HWPX 표 ID 대조 | r2 대상 `7fade50` | 수정 코드 `a304efb` |
| --- | ---: | ---: |
| 공개 한컴 저장본에서 추출한 ID를 넣은 합성 파일 | 0/9 발급 | 9/9 발급 |
| 무작위 ID를 넣은 합성 파일 | 0/30 발급 | 30/30 발급 |

사본의 표 ID는 앞자리 0까지 보존됐습니다. 다른 섹션에서 정규 표기가 같은 두 ID는 차단됐습니다. 앞자리 0을 제거한 표기가 방 사전 또는 문서 작성자 강제 용어와 일치하는 두 경우도 차단됐습니다. 11자리, 비숫자, 부호가 있는 값과 32비트 부호 없는 정수 상한 초과를 거절했습니다.

임시 HOME·네트워크 차단·고정 NER로 실행한 파일 가명 사본, 문서 워크플로, 파이프라인 계약, Office 가드, Office 에이전트 회귀는 **1,365건 통과, 13건 환경 조건으로 건너뜀**이었습니다. 전체 공개 저장본에서는 DOCX **0/10**, HWPX **0/10**으로 파일별 첫 차단이 직전 측정과 같았습니다. 공개 한컴 표본은 표 ID 검사에 앞서 부품 검사에서 중단됩니다. XLSX는 **16/32**를 발급했고 `7fade50`과 32개 파일 각각의 결과가 일치했습니다.

## 재현

위 두 저장소의 고정 버전을 같은 자료 폴더의 `poi/`와 `rhwp/`에 준비합니다. P2와 P3-a·b의 소스는 각각 별도의 빈 디렉터리에 `git archive <SHA> backend`로 추출합니다. 프로젝트와 동일한 Python 의존성 및 `korean-ner` 추가 패키지가 설치된 인터프리터로 다음 스크립트를 버전마다 실행합니다. 스크립트는 모델과 입력 해시, 차단 후 빈 금고, 발급본의 재검사와 복원 시 문단·표의 위치·내용을 확인합니다.

```sh
python scripts/measure-word-hwpx-protection.py \
  --backend "$REVISION_BACKEND" --corpus "$CORPUS_ROOT" --ner-manifest "$NER_MANIFEST"
```

## 2단계 중간 측정

기준 커밋은 `1b25cbc`입니다. 입력 20개의 SHA-256을 모두 대조했습니다. 발급한 문서는 같은 방에서 다시 검증하고 복원했습니다. 측정 스크립트가 본문·표·머리말·바닥말의 지정 요소 경로·속성·텍스트와 미해결 토큰 수를 대조합니다. 편집기를 직접 실행한 시험과 전체·부분 보호값의 인코딩별 잔존 측정은 이 표의 범위 밖입니다.

| 적용 단계 | DOCX | HWPX | XLSX | 기존 발급에서 차단으로 변경 |
| --- | ---: | ---: | ---: | ---: |
| 토큰 사이 재탐지 `a1df03d` | 0/10 | 0/10 | 16/32 | 0 |
| 한컴 패키지·구조·스크립트·수식 | 0/10 | 8/10 | 16/32 | 0 |
| Word 구조·스타일·작성자 메타데이터 | 3/10 | 8/10 | 16/32 | 0 |

| 입력 | 재탐지 적용 | 한컴 경로 적용 | Word 경로 적용 |
| --- | --- | --- | --- |
| `EmptyDocumentWithHeaderFooter.docx` | `word/header3.xml / pStyle@val` | `word/header3.xml / pStyle@val` | 발급 |
| `DiffFirstPageHeadFoot.docx` | `word/footer2.xml / pStyle@val` | `word/footer2.xml / pStyle@val` | `word/footer1.xml / p` |
| `ComplexNumberedLists.docx` | `word/stylesWithEffects.xml` | `word/stylesWithEffects.xml` | `word/stylesWithEffects.xml` |
| `NoHeadFoot.docx` | `word/styles.xml / lsdException@name` | `word/styles.xml / lsdException@name` | 발급 |
| `WithTabs.docx` | `word/stylesWithEffects.xml` | `word/stylesWithEffects.xml` | `word/stylesWithEffects.xml` |
| `Numbering.docx` | `word/document.xml / bookmarkStart@name` | `word/document.xml / bookmarkStart@name` | `word/numbering.xml / AlternateContent` |
| `Styles.docx` | `word/document.xml / pStyle@val` | `word/document.xml / pStyle@val` | 발급 |
| `FldSimple.docx` | `word/stylesWithEffects.xml` | `word/stylesWithEffects.xml` | `word/stylesWithEffects.xml` |
| `VariousPictures.docx` | `word/media/image1.wmf` | `word/media/image1.wmf` | `word/media/image1.wmf` |
| `EmbeddedDocument.docx` | `word/embeddings/Microsoft_Office_Excel_97-2003_Worksheet1.xls` | `word/embeddings/Microsoft_Office_Excel_97-2003_Worksheet1.xls` | `word/embeddings/Microsoft_Office_Excel_97-2003_Worksheet1.xls` |
| `blank_hwpx.hwpx` | `META-INF/container.rdf` | 발급 | 발급 |
| `basic-table-01.hwpx` | `META-INF/container.rdf` | 발급 | 발급 |
| `footnote-01.hwpx` | `META-INF/container.rdf` | 발급 | 발급 |
| `para-001.hwpx` | `META-INF/container.rdf` | 발급 | 발급 |
| `para-unit-01.hwpx` | `META-INF/container.rdf` | 발급 | 발급 |
| `landscape-001.hwpx` | `META-INF/container.rdf` | 발급 | 발급 |
| `table-text.hwpx` | `Scripts/headerScripts.js` | 발급 | 발급 |
| `eq-002.hwpx` | `META-INF/container.rdf` | 발급 | 발급 |
| `tb-img-03.hwpx` | `BinData/image1.png` | `BinData/image1.png` | `BinData/image1.png` |
| `ta-pic-001-r.hwpx` | `BinData/image1.bmp` | `BinData/image1.bmp` | `BinData/image1.bmp` |


## 2단계 후속 발급과 가림 범위

모델 매니페스트 SHA-256은 `61b55b92854ab1742bb3770ba47caf073ec20db1e2177020d09e9c809544a2c0`입니다. 고정 NER와 네트워크가 차단된 임시 HOME에서 POI·rhwp 원본 20건의 SHA-256을 처리 전후 대조했습니다. 아래 발급 건은 원본에서 만든 가명 사본의 검증과 같은 방 복원을 통과했습니다. 미해결 토큰은 0개이며 측정 대상 본문·표·머리말·바닥말 요소의 위치, 속성, 텍스트가 원본과 일치했습니다.

| 적용 단계 | DOCX | HWPX |
| --- | ---: | ---: |
| ① 재탐지 `a1df03d` | 0/10 | 0/10 |
| ② 한컴 재저장 `78bd2b0` | 0/10 | 8/10 |
| ③ Word 구조·스타일 `663499c` | 3/10 | 8/10 |
| 회사명과 변경 이력 스타일 `063be20` | 3/10 | 8/10 |
| ④ Word 선택 부품·필드·위치 탭 `86d84fd` | 8/10 | 8/10 |
| ⑤ 한컴 표 ID·ZIP 복원 오류와 최종 후보 `77e34df` | **8/10** | **8/10** |

아래의 ‘최초 발급’부터 최종 후보까지 해당 파일의 가린 글자 수가 같았습니다. 분모는 선택한 이야기 부품의 `w:t`·`hp:t` 원문 글자 수이며, 분자는 그 위치에 삽입한 토큰들이 복원하는 원문 길이의 합입니다. 스타일 속성, ZIP 주석, 한컴 미리보기와 추가 표식을 넣은 별도 입력은 이 비율에서 제외했습니다. ①~③의 파일별 첫 차단은 위 중간 측정 표와 같았으며 회사명 수정 단계에서도 같았습니다.

| 파일 | 최초 발급 | 가린 글자 / 전체 | 가린 비율 | 최종 첫 차단 부품 |
| --- | --- | ---: | ---: | --- |
| `EmptyDocumentWithHeaderFooter.docx` | ③ | 0 / 12 | 0.0% | — |
| `DiffFirstPageHeadFoot.docx` | ④ | 31 / 413 | 7.5% | — |
| `ComplexNumberedLists.docx` | ④ | 61 / 226 | 27.0% | — |
| `NoHeadFoot.docx` | ③ | 0 / 169 | 0.0% | — |
| `WithTabs.docx` | ④ | 0 / 2 | 0.0% | — |
| `Numbering.docx` | ④ | 0 / 95 | 0.0% | — |
| `Styles.docx` | ③ | 0 / 32 | 0.0% | — |
| `FldSimple.docx` | ④ | 14 / 14 | 100.0% | — |
| `VariousPictures.docx` | — | — | — | `word/media/image1.wmf` |
| `EmbeddedDocument.docx` | — | — | — | `word/embeddings/Microsoft_Office_Excel_97-2003_Worksheet1.xls` |
| `blank_hwpx.hwpx` | ② | 0 / 0 | 본문 없음 | — |
| `basic-table-01.hwpx` | ② | 0 / 15 | 0.0% | — |
| `footnote-01.hwpx` | ② | 15 / 1,854 | 0.8% | — |
| `para-001.hwpx` | ② | 404 / 3,950 | 10.2% | — |
| `para-unit-01.hwpx` | ② | 1,472 / 1,472 | 100.0% | — |
| `landscape-001.hwpx` | ② | 2 / 153 | 1.3% | — |
| `table-text.hwpx` | ② | 43 / 150 | 28.7% | — |
| `eq-002.hwpx` | ② | 0 / 32 | 0.0% | — |
| `tb-img-03.hwpx` | — | — | — | `BinData/image1.png` |
| `ta-pic-001-r.hwpx` | — | — | — | `BinData/image1.bmp` |


`para-unit-01`은 반복 문자열 전체를 NER가 가려 사본에서 본문을 읽을 수 없습니다. `FldSimple`의 본문 14자는 저장된 파일명 필드 결과이며 전부 가렸습니다. 두 파일 모두 같은 방에서 원문을 복원했습니다.

### 발급본의 문자열 잔존

발급한 원본 16건 각각에서 첫 문단에 이름과 전화번호를 삽입한 별도 입력을 메모리에서 만들었습니다. 고정 NER로 이 16건을 발급·검증·복원하고 원래 문단을 대조했습니다. 사본의 압축을 푼 부품, 엔트리 이름·추가 필드·주석, 아카이브 주석에서 이름·전화번호 전체 2개와 부분 표식 2개를 각각 찾아보았습니다.

| 인코딩 | 전체 표식이 남은 파일·표식 쌍 | 부분 표식이 남은 파일·표식 쌍 |
| --- | ---: | ---: |
| UTF-8 | 0/32 | 0/32 |
| UTF-16 LE | 0/32 | 0/32 |
| UTF-16 BE | 0/32 | 0/32 |

추가 표식을 넣기 전 원본 16건에서는 가명 금고에 실제로 들어간 문자열 전체와, 네 글자 이상인 값의 앞뒤 세 글자를 위와 같은 위치에서 바이트로 대조했습니다. 파일마다 같은 검색어를 한 번 집계했고 발급된 가명 토큰 바이트는 검색 대상에서 제외했습니다. 분자는 한 곳 이상 일치한 파일·검색어 쌍, 분모는 검색한 쌍입니다.

| 형식 | 인코딩 | 전체값 일치 | 세 글자 부분 일치 |
| --- | --- | ---: | ---: |
| DOCX | UTF-8 | 13/87 | 49/121 |
| DOCX | UTF-16 LE | 0/87 | 0/121 |
| DOCX | UTF-16 BE | 0/87 | 0/121 |
| HWPX | UTF-8 | 67/256 | 17/104 |
| HWPX | UTF-16 LE | 1/256 | 0/104 |
| HWPX | UTF-16 BE | 2/256 | 0/104 |


이 집계에는 DOCX 테마의 숫자열 안에 있는 `12`, 속성 이름 `Characters`의 `Char`, 본문과 스타일에 함께 쓰인 `Standard`, 한컴 본문·미리보기에 다시 나온 ‘정부’, ‘가로되’ 등이 들어 있습니다. 결과는 문맥에 따라 같은 문자열의 다른 출현 위치가 평문으로 남을 수 있음을 보여줍니다. 이 공개 자료에는 모든 개인정보 위치에 대한 정답 주석이 없어 일치 건수만으로 개인정보 누출률이나 탐지 재현율을 산출할 수 없습니다.

### 대조 및 회귀

- 고정한 umya XLSX 32건을 기준 `663499c`와 최종 후보에서 각각 검사했습니다. 양쪽 모두 16/32 발급했고 새 차단·새 발급은 각각 0건입니다.
- 한컴 기본 스크립트 SHA-256 검사 제거(Z3), 사용자 스타일 ID 검증의 토큰 강제 제거(Z5) 변이는 각각 해당 시험 한 건에서 검출됐습니다. 원래 회사명의 전체·구성 단어, 법인 표지어, 회사 기본값, 변경 이력 스타일 참조, 비어 있지 않은 참고문헌, 잘못된 번호 폴백, ID 주석 유실·용량 초과도 회귀 시험에 포함했습니다.
- Word 수정 ID 재생성은 적용하지 않았습니다. 호환 부품이나 편집 필드를 실제 Word·한컴에서 열고 재저장할 때의 동작은 실기기 인수 대상입니다.
- 최종 런타임 `77e34df`에서 파일 가명 사본·문서 워크플로·파이프라인 계약·Office 가드·Office 에이전트 5개 묶음은 1,385건 통과, 13건 건너뜀입니다. RapidOCR 2건, 네이티브 Claude와 리스닝 소켓 1건, 번들 kordoc 1건, OfficeCLI 9건은 실행 조건을 충족하지 않았습니다. 이후 추가한 기본 스타일 유무 대조 2건도 통과했습니다. 변경 파일의 Ruff 검사·포맷을 통과했고 런타임 모듈의 ty 검사는 기존 설정의 규칙 이름 변경 경고 4건을 표시했습니다.

## 3라운드 필드 검사와 알려진 한계

런타임 `0eff492`에서 고정 NER·임시 HOME·네트워크 차단 조건을 유지해 재측정했습니다. DOCX **8/10**, HWPX **8/10**을 발급·검증·복원했습니다. 20개 파일 각각의 발급 여부, 첫 차단 위치, 본문 가림 글자 수와 분모가 위 표와 같았습니다. XLSX는 `b67fc77`과 후보 모두 **16/32**였고 파일별 발급 변화는 0건입니다.

| 고정 NER 재현 | 결과 |
| --- | --- |
| Word 쪽번호 명령 `PAGE`, `NUMPAGES`, `PAGE \* MERGEFORMAT` | 세 경우 모두 발급됐고 저장된 명령이 유지됐습니다. 변경 전에는 같은 세 시험이 모두 차단됐습니다. |
| DOCX 두 문단, HWPX 본문·UTF-16 LE 미리보기, XLSX 두 셀 | ‘담당자 정하늘에게 연락하세요.’에서 이름이 금고에 등록됐고, ‘결재 정하늘’의 같은 이름은 평문으로 남았습니다. 세 형식 모두 사본 검증과 같은 방 복원을 통과했습니다. |

두 번째 행은 안정판 경로의 개인정보 보호 한계입니다. 안정판의 세 재현 시험을 `xfail(strict=True)`로 유지합니다. 재현된 이름 잔존만 기대 실패로 분류하므로 다른 발급·검증·복원 오류는 시험 실패로 드러납니다. 별도 VeilKit 후보 경로의 결과는 후속 검증에 기록했습니다. [Office 반복 원문 검증 후보](office-repeat-values.md)

공개 발급본 16건에서 별도로 삽입한 이름·전화번호의 전체·부분 표식은 UTF-8, UTF-16 LE·BE 각각 0/32였습니다. 이 표식 시험은 위의 문맥 의존 사례와 입력이 다릅니다. 실제 금고 문자열의 바이트 일치는 DOCX UTF-8 전체 13/75·부분 31/97, UTF-16 LE·BE 각각 전체 0/75·부분 0/97이었습니다. `TableNormal`·`NoList`는 내장 ID로 유지하며 금고 항목에서도 빠졌습니다. HWPX의 인코딩별 금고 문자열 일치 수와 분모는 앞 표와 같았습니다.

같은 조건에서 파일 가명 사본·문서 워크플로·파이프라인 계약·Office 가드·Office 에이전트 회귀 **1,394건 통과, 13건 환경 조건으로 건너뜀, 3건 기대 실패**였습니다. 기대 실패는 위의 세 형식에 각각 한 건입니다.
