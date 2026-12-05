# Office 반복 원문 검증 후보

로컬 `na-qualification`에서 문맥 의존 이름의 DOCX·HWPX·XLSX 회귀 세 건이 통과했습니다. 구조 검사 후속 후보의 공개 자료군 발급 결과는 Word 8/10, 한컴 5/10, Excel 14/32입니다. 발급한 한컴 사본의 금고 원문 바이트 일치는 0건이었고 Word와 Excel에는 일치가 남았습니다. [최근 측정](#등록-구조-값-검사-후속) · [제품 사양](../specs/protected-runtime.md#office-반복-원문-검증-후보)

## 입력과 환경

- 기준은 POOKA `b2702af`와 안정판 VeilKit `7b319f1` wheel입니다. 초기 후보는 POOKA `8def33a`, 구조 검사 후속은 `6d5c511`입니다. 두 후보 모두 VeilKit `8dd79a7` wheel을 사용했습니다. 안정판과 후보 wheel의 버전 표기는 모두 `0.1.0`이며 Git 커밋과 빌드한 wheel의 SHA-256으로 구분했습니다. [후보 잠금 파일](../../desktop/veilkit-na-qualification-lock.json)
- macOS arm64의 Python 3.12.7, 임시 HOME, `ORT_DISABLE_TELEMETRY=1`, Seatbelt `deny network*`를 사용했습니다. 양쪽 모두 스테이징한 VeilKit 정형 탐지기를 사용했습니다. NER manifest의 SHA-256은 `61b55b92854ab1742bb3770ba47caf073ec20db1e2177020d09e9c809544a2c0`입니다.
- 공개 DOCX·HWPX 20개, umya 3.1.1 XLSX 32개와 별도 기술 대조 1개의 입력 SHA-256을 대조했습니다. 테스트는 원본을 읽고 가명 사본·복원본을 메모리에서 검사했습니다. [Word·한컴 입력 해시](word-hwpx-corpus.json) · [Excel 입력 해시](xlsx-editor-parts-umya.md)

## 초기 후보 발급과 처리 시간

가린 토큰 자체를 제외하고 ZIP 항목 이름과 메타데이터, 압축 해제한 부품에서 금고 원문의 UTF-8 및 UTF-16 LE·BE 부분문자열을 찾았습니다. 표의 일치 수는 파일·인코딩별로 일치한 서로 다른 금고 값의 합계입니다. 시간은 한 차례 측정의 `mask` 중앙값이며, 발급 후 별도로 수행한 검증과 복원은 제외합니다. 시간 비교에는 양쪽에서 발급한 동일 파일만 사용했습니다.

| 형식 | 기준 → 후보 발급 | 한 건 이상 일치한 발급본 | 원문 바이트 일치 수 | 공통 발급본의 처리 시간 |
| --- | ---: | ---: | ---: | ---: |
| DOCX | 8/10 → 7/10 | 6/8 → 3/7 | 13 → 7 | 173 → 186 ms |
| HWPX | 8/10 → 5/10 | 6/8 → 0/5 | 70 → 0 | 255 → 244 ms |
| XLSX | 16/32 → 14/32 | 4/16 → 2/14 | 20 → 2 | 77 → 107 ms |

입력 전체의 발급 시도 시간 중앙값은 Word 162 → 164 ms, 한컴 278 → 222 ms, Excel 61 → 80 ms였습니다. 발급 거절이 늘어난 형식은 발급 시도 시간에 차단 시점의 영향도 받습니다.

- 후보 발급본 12개에 각각 추가한 합성 이름과 전화번호는 기준 발급본 16개와 마찬가지로 세 인코딩에서 전체·부분 표식 일치가 0건이었고, 같은 방에서 복원했습니다. 이 표식과 문맥 의존 이름 회귀에는 서로 다른 입력을 사용했습니다.

### 발급본에서 남은 바이트 일치

고정 입력 52건의 SHA-256을 다시 대조한 뒤 후보의 발급과 별도 검증을 재실행했습니다. Word의 7건은 발급본 7개 중 3개, Excel의 2건은 발급본 14개 중 2개에서 관찰했습니다. 두 수치 모두 **발급·별도 검증이 끝난 사본**만의 결과입니다. 아래 각 행은 사본에서 하나 이상의 위치에 일치한 서로 다른 금고 값 한 개입니다. 전부 UTF-8 일치였습니다. 유형은 보호값이 최초로 만들어질 때의 탐지 라벨이나 토큰 분할 출처입니다.

| 발급본 | 최초 유형·길이 | 사본 내 일치 위치 | 검증을 통과한 이유 |
| --- | --- | --- | --- |
| `ComplexNumberedLists.docx` | 이메일 토큰에서 분리된 숫자 2자 | 번호 매기기 식별자 `nsid@val`, 테마 회전 속성 `rot@rev` 내부 | 한 이메일을 XML 런별로 복원하기 위한 숫자 조각입니다. 조각은 독립 탐지되지 않아 사본별 원문 범위에 없었고, 속성에서도 더 긴 구조 값의 일부와 겹쳤습니다. |
| `ComplexNumberedLists.docx` | 인명(PER) 라벨, 영문 1자 | 번호 매기기·설정의 XML 이름, 호환 설정명, 테마 글꼴 스크립트 코드 | XML 이름은 원문 대조 대상이 되는 논리 값이 아닙니다. 속성의 짧은 부분문자열은 단어 경계 조건에 맞지 않았습니다. |
| `ComplexNumberedLists.docx` | 인명(PER) 라벨, 영문 2자 | 본문 단어 내부, 스타일 속성, OOXML 관계 대상·유형, 콘텐츠 타입, XML 이름·네임스페이스, ZIP 부품명 | 본문과 속성에서 긴 단어의 일부라 단문 경계 조건에 맞지 않았습니다. 관계의 패키지 구조 표기와 XML·ZIP 이름은 원문 대조 범위와 다릅니다. |
| `NoHeadFoot.docx` | 인명(PER) 라벨, 영문 4자 | `docProps/app.xml`의 XML 요소명 | 직렬화된 요소명 내부의 일치입니다. 검사하는 논리 필드 값에 일치가 없었습니다. |
| `Numbering.docx` | 인명(PER) 라벨, 영문 1자 | 패키지 ZIP 주석의 사본 참조와 부품명, XML 이름·네임스페이스, 관계, 스타일·테마·문서 속성의 문자열 내부 | ZIP 주석은 사본 참조이며 문자열 값은 단문 경계 조건에 맞지 않았습니다. XML·ZIP 이름은 논리 값의 원문 대조 범위 밖입니다. |
| `Numbering.docx` | 식별자(ID) 라벨, 영문 3자 | 앱 이름, 호환 설정 URI, 잠재 스타일명, 테마 글꼴명, XML 네임스페이스 내부 | 논리 값 안에서는 단어 경계 조건에 맞지 않았고 XML 네임스페이스에서는 직렬화 문자열이 겹쳤습니다. |
| `Numbering.docx` | 인명(PER) 라벨, 영문 4자 | 링크 색 지정 속성, 앱·테마 XML 요소명 | 속성에서는 긴 단어의 일부라 단어 경계 조건에 맞지 않았습니다. 요소명은 논리 값의 원문 대조 범위 밖입니다. |
| `aaa_theme.xlsx` | 면허번호(LICENSE) 라벨, 영문 1자 | 공유 문자열 셀 내부, 생성·수정 메타데이터, 기본 스타일·테마·통합 문서 기능 속성, XML 이름·관계 부품·ZIP 부품명 | 논리 셀과 속성에서는 단문 경계 조건에 맞지 않았습니다. 나머지는 관계 부품 등의 XML 직렬화 또는 부품명과 겹쳤습니다. |
| `issue_181_2.xlsx` | 인명(PER) 라벨, 영문 4자 | 공유 문자열 셀 내부, 콘텐츠 타입 및 통합 문서 XML 직렬화 | 두 논리 셀 출현은 더 긴 단어의 일부라 단어 경계 조건에 맞지 않았습니다. 다른 출현은 XML 구조 문자열과 겹쳤습니다. |

**바이트 일치 ≠ 논리 누출.** 개인정보 잔류를 판정할 때는 논리 텍스트의 단어 경계, 금고 값의 범위, 일치한 구조의 의미를 확인합니다. 위 9건은 1~4자 조각이 XML 이름·구조 문자열·긴 단어 내부와 겹친 경우입니다. 논리 값에서 VeilKit 매처로 성립한 원문 일치는 0건이었고, 조직명·방 강제 용어 및 문서 주석·미리보기·내장 패키지의 일치도 0건이었습니다. 이 9건은 누출로 분류하지 않았습니다.

### 후보에서 새로 거절한 여섯 파일

추가 거절 6건에 모두 알려진 원문 잔류 오류가 발생했습니다. 오류가 발생한 위치와 탐지 출처를 대조해 **과거절 4건, 판정 유보 2건, 정당한 개인정보 잔류 거절로 확인한 건 0건**으로 분류했습니다. 판정 유보는 같은 문자열을 찾았으나 두 위치가 동일한 개인정보를 뜻하는지 확정할 근거가 부족한 경우입니다.

| 형식·파일 | 최초 탐지 → 차단 위치 | 판정 |
| --- | --- | --- |
| Word `DiffFirstPageHeadFoot.docx` | 첫 바닥글 문단의 영문 6자 PER → 다른 바닥글의 `pStyle@val`과 전체 일치 | 과거절. 차단된 값은 런타임이 인식하는 Word 기본 스타일입니다. |
| 한컴 `para-001.hwpx` | 본문의 1음절 PER → 후보 사본 재검증에서 토큰 사이 문단 조각의 첫 독립 한글 음절과 일치 | 유보. 해당 조각에서 NER은 인명을 탐지하지 않았고, 두 출현의 의미상 동일성은 확인되지 않았습니다. |
| 한컴 `landscape-001.hwpx` | 본문의 비영숫자 1자 IP 라벨 → `version.xml`의 `HCFVersion@xmlVersion` 구분 위치 | 과거절. 3자 버전 표기의 가운데 문자에 충돌했습니다. |
| 한컴 `table-text.hwpx` | 본문의 숫자 1자 CARD 라벨 → `version.xml`의 `HCFVersion@buildNumber` | 과거절. 1자리 빌드 번호와 충돌했습니다. |
| Excel `issue_181.xlsx` | 공유 문자열의 영문 3자 PER → `xl/workbook.xml`의 `sheet@name`과 대소문자 정규화 후 전체 일치 | 유보. 시트명 자체의 NER은 인명을 탐지하지 않았으며 동일 인물 지칭 여부는 확인되지 않았습니다. |
| Excel `issue_206.xlsx` | 셀 스타일명의 숫자 1자 CARD/IP 라벨 → 루트 `_rels/.rels`의 `Relationship@Id` 끝 숫자 | 과거절. 4자 패키지 관계 식별자의 번호 부분과 충돌했습니다. |

기준에서 거절했던 파일은 후보에서도 발급되지 않았습니다. 별도 `issue_200.xlsx`의 빈 탐지기 구조 대조는 양쪽에서 발급됐습니다.

## 등록 구조 값 검사 후속

`6d5c511`은 등록 위치와 전체 값의 문법·범위·참조 검증을 통과한 구조 값에 대해 사본별 원문 전파 대조를 생략합니다. 정형 탐지, 방 사전, 작성자·경로 용어, 기존 일반 탐지 경로는 유지합니다. 한컴 버전 부품의 등록 조건에는 루트 QName과 프로그램 표기가 포함됩니다. 자유 텍스트의 한 글자 값에는 기존 VeilKit 경계를 적용합니다.

| 형식 | 발급 수 안정판 → 후속 후보 | 일치가 있는 발급본 | 바이트 일치 수 안정판 → 후속 후보 | 공통 발급본 시간 중앙값 | 전체 시도 시간 중앙값 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Word | 8/10 → 8/10 | 6/8 → 4/8 | 13 → 12 | 194 → 209 ms | 172 → 160 ms |
| 한컴 | 8/10 → 5/10 | 6/8 → 0/5 | 70 → 0 | 251 → 232 ms | 284 → 226 ms |
| Excel | 16/32 → 14/32 | 4/16 → 2/14 | 20 → 2 | 78 → 92 ms | 65 → 75 ms |

- 초기 후보 대비 회복한 공개 발급본은 `DiffFirstPageHeadFoot.docx` 1건입니다. 증가한 바이트 일치 5건은 XML 요소명, 검증된 내장 스타일과 관계·타입 표기, 분할 런의 조각에서 나왔습니다. 머리말의 5자 조각은 한 런에서 단독 대조 시 일치했으나 문단을 논리 순서로 합쳐 대조하면 단어 경계에 맞지 않았습니다.
- 다른 세 파일은 이전 과거절 지점을 지나 다음 미등록 속성에서 중단됐습니다. `landscape-001.hwpx`는 `Contents/header.xml`의 `head@version`, `table-text.hwpx`는 같은 부품의 `fontface@fontCnt`, `issue_206.xlsx`는 `xl/workbook.xml`의 `definedName@hidden`입니다. 이 위치는 구조 예외를 적용할 등록 검증을 통과한 범위에 포함되지 않습니다.
- 유보한 `para-001.hwpx`의 한 음절 PER은 같은 문단의 토큰 사이에서, `issue_181.xlsx`의 세 글자 PER은 같은 시트명에서 다시 차단했습니다. 두 위치의 문자열이 실제 개인정보를 뜻하는지 확인되지 않아 보수적인 거절을 유지했습니다.
- 합성 회귀에서는 내장 Word 스타일, 한컴 `xmlVersion`과 `buildNumber`, Excel 루트 관계 ID의 정상 입력 네 건을 발급하고 별도 검증했습니다. 같은 위치의 형식 밖 값과 별도 탐지기가 직접 잡은 정상 모양의 값은 발급·단독 검증에서 모두 거절했습니다. 후보 관련 13건, 안정판 파일 가명 회귀 1,088건과 `make lint`를 통과했습니다. 문맥 의존 안정판 strict xfail 세 건을 재현했습니다.

## 합성·환경 회귀

- Office 후보 검증 9건 통과에 문맥 의존 이름 3건, 사본 잔류 거절과 다른 방 인가, 이전 사본과 방 금고 왕복, 한국어 결합과 무관한 라틴 부분문자열, DOCX·XLSX 링크 복원, XLSX 저장 경로 검증이 포함됩니다. 안정판 문맥 의존 재현 세 건의 strict xfail을 유지합니다.
- 후속 실행에서도 같은 매개변수의 안정판 DOCX·HWPX·XLSX 세 건은 strict xfail, 후보 세 건은 개별 통과였습니다. 스테이징 두 시험도 다시 통과했습니다. 버전 표기가 같은 후보 wheel SHA를 안정판 스테이징에 넘겼을 때 설치 전에 실패했고, 기본 선택은 안정판 커밋을 가리켰습니다.
- 스테이징 시험은 기본 pin 선택, 같은 버전의 후보 SHA를 안정판 빌드에 넘겼을 때의 거절, 후보 SHA 불일치 거절, 정상 후보 설치를 확인했습니다. `make lint`를 통과했습니다. 전체 백엔드 시험은 2,484건 통과, 95건 건너뜀, 3건 기대 실패, 2건 실패였습니다. Seatbelt 프로파일을 다시 적용하는 네이티브 송신과 ONNX 텔레메트리 검사가 종료 코드 71로 실패했습니다. 기준 커밋에서도 같은 두 실패를 재현했습니다.
- 기존 사본과의 호환을 위해 사본 참조와 토큰이 모두 없는 입력에는 기존 검사를 적용합니다. 사본 참조를 삭제하고 후보 토큰이 남아 있으면 거절합니다. 실제 Word·한컴·Excel에서 후보 사본을 열고 재저장하는 인수 시험은 남아 있습니다.
- 2026-12-06 공개 조건 결정 이후 매처 없는 경로는 Office 사본을 발급하지 않습니다. 고정 NER와 VeilKit `0.1.1` 번들을 지정한 실행에서 문맥 의존 이름 매개변수 여섯 건이 모두 통과해 strict xfail을 제거했습니다. 매처가 있는 세 건은 이름을 모두 가리고, 매처가 없는 세 건은 `FILE_OFFICE_VERIFIER_REQUIRED`로 거절합니다. 같은 번들에서 매처가 필요한 시험 43건(위 세 건 포함)이 통과했습니다. [결정](../adr/0008-file-pseudonym-copies.md#2026-12-06-word한컴-사본-공개-조건)

## 오프라인 재현

이미 해당 Git 객체가 있는 로컬 저장소를 `POOKA_VEILKIT_SOURCE`로 내보냅니다. 네트워크 차단 환경의 uv 캐시에 잠금 파일에 기록된 setuptools와 백엔드 의존성을 준비합니다. `PYTHON`은 `korean-ner` 의존성이 설치된 백엔드 Python, `NA_STAGE`와 `RELEASE_STAGE`는 아직 없는 임시 디렉터리입니다. `BASELINE_ROOT`는 비어 있는 임시 디렉터리입니다.

```sh
node desktop/qualify-veilkit-na.cjs "$PYTHON" "$NA_STAGE"
mkdir "$RELEASE_STAGE"
UV_OFFLINE=1 node -e '
  const [python, out] = process.argv.slice(1);
  require("./desktop/stage-veilkit.cjs")(out, python, out, require("./desktop/veilkit-lock.json"));
' "$PYTHON" "$RELEASE_STAGE"

git archive b2702af backend | tar -xf - -C "$BASELINE_ROOT"
"$PYTHON" scripts/measure-word-hwpx-protection.py \
  --backend "$BASELINE_ROOT/backend" --release-veilkit-stage "$RELEASE_STAGE" \
  --corpus "$CORPUS_ROOT" --ner-manifest "$NER_MANIFEST"
"$PYTHON" scripts/measure-word-hwpx-protection.py \
  --veilkit-stage "$NA_STAGE" --corpus "$CORPUS_ROOT" --ner-manifest "$NER_MANIFEST"
"$PYTHON" scripts/measure-xlsx-protection.py \
  --baseline b2702af --candidate 6d5c511 --release-veilkit-stage "$RELEASE_STAGE" \
  --candidate-veilkit-stage "$NA_STAGE" --corpus "$UMYA_TEST_FILES" --ner-manifest "$NER_MANIFEST"
```

후보 회귀를 실행할 때는 `PYTHONPATH`에 스테이징 디렉터리를 추가하고 `POOKA_FILE_PSEUDONYMS_VEILKIT_MANIFEST`에 그 디렉터리의 `veilkit-bundle.json`을 지정합니다. 고정 모델은 `POOKA_PINNED_NER_TEST_MANIFEST`로 지정합니다. `POOKA_VEILKIT_TEST_PYTHON`에 동일 Python을 지정하면 `node --test desktop/veilkit-pin.test.cjs`가 실제 Git 객체의 빌드와 SHA 대조도 수행합니다.
