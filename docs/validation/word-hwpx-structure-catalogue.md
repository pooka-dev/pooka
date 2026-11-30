# Word·한컴 재저장 문서의 제품 경로 측정

가명 사본 발급은 DOCX **0/10**, HWPX **0/10**으로 각각 목표 8/10에 미달했습니다. 두 형식에서 각각 발급을 예상한 8건이 차단됐고 보호 차단 대조 2건씩은 계속 차단됐습니다. Word에서 `cols@space` 구조 오탐 3건을 해소한 뒤 스타일 관련 값의 후속 차단을 확인했습니다. 한컴 10건은 모두 속성 검사 전에 ZIP 부품 정책에서 차단됐습니다. 공개 표본의 기존 성공 회귀는 0건이며 기준선 성공 분모도 0건입니다.

## 자료와 실행 조건

- DOCX는 Apache POI `52401ba0d834014c098a60873f24022ee401df3f`의 `test-data/document/`에서 구역·단·스타일·필드·그림·임베딩을 선택했습니다. 문서의 응용 프로그램 속성은 Microsoft Office Word 12·14·15입니다. [공개 저장본](https://github.com/apache/poi/tree/52401ba0d834014c098a60873f24022ee401df3f/test-data/document) · [배포 고지](https://poi.apache.org/legal.html)
- HWPX는 rhwp `bc38ff55a7e8acb65aebebe237dca0542480d381`의 `samples/hwpx/`에서 빈 문서·표·각주·문단·가로 용지·수식·그림을 선택했습니다. 버전 부품은 Hancom Office Hangul 11·12와 XML 1.2·1.4·1.5를 표시합니다. 버전은 파일에 기록된 값입니다. 각 편집기를 직접 실행한 재저장 인수는 별도로 남아 있습니다. [공개 저장본](https://github.com/edwardkim/rhwp/tree/bc38ff55a7e8acb65aebebe237dca0542480d381/samples/hwpx) · [저장소 라이선스](https://github.com/edwardkim/rhwp/blob/bc38ff55a7e8acb65aebebe237dca0542480d381/LICENSE)
- 개별 문서의 재배포 권리와 메타데이터 반입을 승인할 근거가 없어 원본을 커밋하지 않았습니다. 형식별 파일 경로·SHA-256·기대 판정을 첫 실행 전에 고정했습니다. 자동 회귀에는 프로젝트의 합성 문서와 기존 테스트 픽스처를 사용합니다. [20개 입력 매니페스트](word-hwpx-corpus.json)
- 비교 대상은 P2 Office 1단계 통합 `7caf9de`, P3-a·b 작업 기준 `e226f69`, P3-c 구현 `21f3eb1`입니다. 앞의 두 버전은 20건 모두 같은 첫 위치에서 멈췄습니다. 각 제품 요청은 임시 HOME, macOS Seatbelt 네트워크 차단, `ORT_DISABLE_TELEMETRY=1`, NER 매니페스트 SHA-256 `61b55b92854ab1742bb3770ba47caf073ec20db1e2177020d09e9c809544a2c0`, 빈 방 사전을 사용했습니다. 파일별로 새 금고를 생성해 순차 실행했습니다.

## 파일별 첫 차단

| 공개 파일 | 기대 | P2 및 P3-a·b 기준 | P3-c |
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

머리말·바닥말의 `pStyle@val`은 이름으로 연결하는 스타일 참조이며, `lsdException@name`과 책갈피명도 사용자가 바꿀 수 있습니다. DOCX에 추가된 스타일 부품과 HWPX의 RDF·스크립트·이미지에 새 허용이나 제거 동작을 도입하지 않았습니다. 이 결과로 공개 저장본의 본문·표 복원이나 사본의 잔존을 측정할 수 없습니다.

## 합성 대조와 회귀

- `test_file_pseudonyms.py` **987개 통과**. 새 Word·한컴 제품 왕복 2건은 문맥 안의 NER 인명과 정형 전화번호를 가리고, 발급·검증·같은 방 복원을 통과했습니다. 사본의 ZIP 엔트리명·바이트와 디코딩한 본문에서 정해 둔 전체·부분 표식 잔존은 **0건**이었습니다. UTF-8, UTF-16 LE·BE로 대조하고 Word 문단과 한컴 표가 들어 있는 섹션의 복원 XML, 한컴 미리보기의 복원 바이트를 비교했습니다. 기존 P2 시험은 주석 위치, 강제 작성자 용어, 다른 방과 변조 토큰도 확인합니다.
- 8자리 16진수 문법 안의 달력 날짜·국내 전화 후보, 잘못된 rsid·paraId, 숫자 치수에 넣은 전화·주민번호·카드, 계좌 라벨, 글꼴명 안의 인명, 누락·중복 참조에 대한 차단을 확인했습니다. `cols@space`의 부품 안 위치·속성 URI·미등록 속성 대조는 일반 탐지가 유지되는지 검사합니다.
- 같은 고정 NER 조건에서 공개 XLSX 32개를 제품 경로로 다시 측정했습니다. 기준 `e226f69`와 후보 `21f3eb1`은 모두 **16/32**, 신규 차단과 신규 발급은 각각 0건입니다. [XLSX 측정 도구](../../scripts/measure-xlsx-protection.py)
- 변경 파일의 Ruff 검사와 포맷 검사를 통과했습니다. 런타임 모듈의 ty 검사에는 기존 설정 규칙 이름 변경 경고 4개가 있었습니다. 오프라인 wheel의 구조 목록·형식 처리·테마 모듈 바이트가 후보 소스와 일치했습니다.
- 서명 설치본의 Word·한컴 버전별 열기·재저장, 복구 경고, 실제 편집 결과와 독립 리뷰는 인수 대기입니다.

## 재현

위 두 저장소의 고정 버전을 같은 자료 폴더의 `poi/`와 `rhwp/`에 준비합니다. P2와 P3-a·b의 소스는 각각 별도의 빈 디렉터리에 `git archive <SHA> backend`로 추출합니다. 프로젝트와 동일한 Python 의존성 및 `korean-ner` 추가 패키지가 설치된 인터프리터로 다음 스크립트를 버전마다 실행합니다. 스크립트는 모델과 입력 해시, 차단 후 빈 금고, 발급본의 재검사와 복원 시 문단·표의 위치·내용을 확인합니다.

```sh
python scripts/measure-word-hwpx-protection.py \
  --backend "$REVISION_BACKEND" --corpus "$CORPUS_ROOT" --ner-manifest "$NER_MANIFEST"
```
