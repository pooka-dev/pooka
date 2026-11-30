# XLSX P3-a·P3-b 병합 검증

고정 공개 표본 32개 중 **13개**가 발급·검증·복원을 통과했습니다. 이전 P3-a와 P2 경로 보완 조합의 11개가 모두 유지됐고, `issue_220.xlsx`와 `issue_343.xlsx`가 썸네일 제거 뒤 추가됐습니다. 누적 15건 목표에는 2건이 부족합니다. 프린터나 동적 배열 메타데이터의 처리를 통과한 복합 파일도 조건부 서식, 정의 이름, 배열 수식이나 수식 문법의 보호 검사에서 계속 차단됐습니다. [P3-a 기준 발급 목록](xlsx-structure-catalogue.md#파일별-첫-차단) · [P3-b 부품 처리](xlsx-optional-parts.md)

기준 `11bd505`는 P2 2단계와 core 작성자를 포함한 Office `f39d078` 위에 P3-b를 적용한 커밋입니다. 기준은 0/32, P3-a `bae0b04`를 합친 병합 커밋 `e869806`은 13/32였습니다. 이전 P3-a의 11/32는 P2 경로 보완을 적용했던 별도 측정입니다. 같은 SHA-256 고정 목록에서 파일 이름으로 대조했습니다. [32개 입력 해시](xlsx-editor-parts-umya.md)

## 파일별 첫 차단 사유

| 파일 | P3-b 기준 `11bd505` | P3-a·P3-b 결합 `e869806` |
| --- | --- | --- |
| `FormulaEvalTestData_Copy.xlsx` | 부품 `xl/drawings/vmlDrawing1.vml` | 부품 `xl/drawings/vmlDrawing1.vml` |
| `aaa_2.xlsx` | 구조 속성 `fileVersion@rupBuild` | 조건부 서식의 `formula` |
| `aaa_large_string.xlsx` | ZIP 확장 크기 한도 | ZIP 확장 크기 한도 |
| `aaa_theme.xlsx` | 구조 속성 `fileVersion@rupBuild` | 발급·검증·복원 |
| `book_lock.xlsx` | 구조 속성 `fileVersion@rupBuild` | 발급·검증·복원 |
| `functions-excel-2010.xlsx` | 구조 속성 `fileVersion@rupBuild` | 숫자 서식 `numFmt@formatCode`의 문자열 |
| `issue_162.xlsx` | 구조 속성 `fileVersion@rupBuild` | 시트 이름 `sheet@name` |
| `issue_178.xlsx` | 구조 속성 `fileVersion@rupBuild` | 발급·검증·복원 |
| `issue_178_2.xlsx` | 구조 속성 `fileVersion@rupBuild` | 발급·검증·복원 |
| `issue_181.xlsx` | 구조 속성 `fileVersion@rupBuild` | 발급·검증·복원 |
| `issue_181_2.xlsx` | 구조 속성 `fileVersion@rupBuild` | 발급·검증·복원 |
| `issue_184_2.xlsx` | 구조 속성 `fileVersion@rupBuild` | 발급·검증·복원 |
| `issue_185.xlsx` | 편집기 메타데이터의 보호값 형식 | 편집기 메타데이터의 보호값 형식 |
| `issue_188_3.xlsx` | 부품 `xl/drawings/drawing1.xml` | 부품 `xl/drawings/drawing1.xml` |
| `issue_194.xlsx` | 구조 속성 `fileVersion@rupBuild` | 사용자 정의 이름 `definedName@name` |
| `issue_194_2.xlsx` | 구조 속성 `fileVersion@rupBuild` | 사용자 정의 이름 `definedName@name` |
| `issue_206.xlsx` | 구조 속성 `fileVersion@rupBuild` | 배열 수식 범위 속성 `f@ref` |
| `issue_208.xlsx` | 부품 `xl/drawings/drawing1.xml` | 부품 `xl/drawings/drawing1.xml` |
| `issue_215.xlsx` | 부품 `xl/tables/table1.xml` | 부품 `xl/tables/table1.xml` |
| `issue_220.xlsx` | 구조 속성 `fileVersion@rupBuild` | 발급·검증·복원 · WMF 썸네일 제거 |
| `issue_222.xlsx` | 구조 속성 `fileVersion@rupBuild` | 발급·검증·복원 |
| `issue_225.xlsx` | 구조 속성 `fileVersion@rupBuild` | 발급·검증·복원 |
| `issue_233.xlsx` | 구조 속성 `fileVersion@rupBuild` | 파일당 검사 텍스트 한도 |
| `issue_268.xlsx` | 구조 속성 `fileVersion@rupBuild` | 수식 안의 보호값 후보 |
| `issue_281.xlsx` | 부품 `xl/drawings/drawing1.xml` | 부품 `xl/drawings/drawing1.xml` |
| `issue_296.xlsx` | 부품 `customXml/item1.xml` | 부품 `customXml/item1.xml` |
| `issue_297.xlsx` | 부품 `xl/externalLinks/externalLink1.xml` | 부품 `xl/externalLinks/externalLink1.xml` |
| `issue_343.xlsx` | 구조 속성 `fileVersion@rupBuild` | 발급·검증·복원 · EMF 썸네일 제거 |
| `pr_204.xlsx` | 구조 속성 `fileVersion@rupBuild` | 지원 범위 밖 수식 문법 |
| `sheet_lock.xlsx` | 구조 속성 `fileVersion@rupBuild` | 발급·검증·복원 |
| `table.xlsx` | 부품 `xl/tables/table1.xml` | 부품 `xl/tables/table1.xml` |
| `wb_with_shared_strings.xlsx` | 구조 속성 `fileVersion@rupBuild` | 발급·검증·복원 |

## 재현과 회귀

```sh
backend/.venv/bin/python scripts/measure-xlsx-protection.py \
  --baseline db550f3 --candidate 399e435 \
  --corpus "$UMYA_TEST_FILES" --ner-manifest "$PINNED_NER_MANIFEST"
```

macOS 네트워크 차단 샌드박스와 별도 HOME·TMPDIR에서 고정 한국어 CPU NER를 사용해 두 커밋을 순차 실행했습니다. 32개 원본의 SHA-256을 실행 전후 확인했습니다. 발급된 파일에서 같은 방 검증 및 복원, 셀 위치·값·타입·공유 문자열, 수식 7개의 일치를 확인했습니다. `wb_with_shared_strings.xlsx`의 수식 캐시 5개는 사본과 복원본에서 빠졌고 둘 다 `fullCalcOnLoad="1"`이 유지됐습니다. 측정 스크립트는 수식과 셀의 나머지 XML이 같고 두 출력에서 재계산이 설정된 경우에만 이 차이를 허용합니다. 두 썸네일은 사본·복원본의 ZIP 항목과 원본·Base64 바이트 대조에서 잔존하지 않았습니다. 32개 밖의 고아 이미지 선언 대조 `issue_200.xlsx`도 빈 탐지기로 두 커밋에서 발급·검증·복원을 통과했습니다. [숫자 및 캐시 계약](../specs/xlsx-structure-catalogue.md#숫자-셀과-표시-서식) · [측정 스크립트](../../scripts/measure-xlsx-protection.py)

병합은 공식 방 금고의 저장 경로 참조를 사용합니다. 같은 방 검증에 경로 원문에서 유도한 검사를 다시 적용하고 숫자 셀의 표준화한 표현도 검사합니다. 보호값 탐지 후 수식 캐시를 비우기 전에 의존 셀을 확인합니다. 프린터·썸네일 제거와 XLDAPR 검증은 같은 패키지 선언을 대상으로 수행합니다. [저장 경로와 부품 계약](../specs/protected-runtime.md#excel-재저장-부품)

| 독립 리뷰 대조의 재실행 | 결과 |
| --- | --- |
| P3-a r3·r4 `q1`–`q7`, `r1`–`r2` | 전화·주민번호·운전면허·계좌 라벨 등의 양성 대조를 가리고 복원. 보호값을 가려지지 않은 입력에서 재구성할 수 있는 경우 차단. 보호 캐시의 입력이 모두 가려진 양성 대조에서는 캐시 제거와 재계산 표식을 확인. 기존 오탈자·분할 값 한계 재현 |
| P3-b XLDAPR 위장 12종 | 구조가 바뀐 10종 차단. 주석·처리 명령 2종은 원본 검증에서 거절하며 발급·복원본 재구성 과정에서 표식 제거 |
| P2 2단계 계정 변형 | 24개 대조의 처리 결과와 잔존 표식이 `f39d078`과 일치 |
| core 작성자 위장 | 24개 통과 |
| P1 머리말·바닥말 누출 | 24개 모두 발급·검증 차단 |
| Office·파일 가명 사본·문서 작업 흐름·보호 실행 회귀 | 1,200개 통과. 로컬 OfficeCLI·kordoc·OCR·네이티브 Claude가 필요한 13개 건너뜀 |

지원 OS의 실제 Excel 개봉·재계산·재저장 및 서명 후보 인수는 별도입니다.

## 배치 및 조건부 서식 후속

병합 `e869806`과 후속 구현 `7536af2`를 같은 고정 NER와 32개 SHA-256으로 대조한 결과 **13/32 → 14/32**였습니다. 이전 발급 회귀는 0건입니다. 아래 두 파일의 결과가 바뀌었고 위 표의 나머지 30개 판정은 같았습니다.

| 파일 | 병합본 첫 차단 | 후속 판정 |
| --- | --- | --- |
| `aaa_2.xlsx` | 조건부 서식의 `formula` | 프린터 설정 제거 후 발급·검증·복원. 조건부 서식 수식 3개와 관련 속성, 복원 셀·공유 문자열 유지 |
| `issue_206.xlsx` | 배열 수식 범위 `f@ref` | 배열 범위·인쇄 배치 및 구조 스타일 검사 통과 뒤 사용자 정의 `cellStyle@name`에서 차단 |

누적 목표 15건에는 한 건이 부족합니다. `issue_206.xlsx`의 사용자 정의 스타일 이름에 전체 탐지를 유지했습니다. 발급된 14개에서 원본의 셀 수식 7개, 조건부 서식 수식 3개 및 조건부 규칙 속성을 대조했습니다. 원본 SHA-256 및 같은 방 복원 결과를 확인했습니다.

```sh
backend/.venv/bin/python scripts/measure-xlsx-protection.py \
  --baseline 399e435 --candidate 88cad8f \
  --corpus "$UMYA_TEST_FILES" --ner-manifest "$PINNED_NER_MANIFEST"
backend/.venv/bin/python scripts/probe-xlsx-p3.py --ner-manifest "$PINNED_NER_MANIFEST"
```

저장소의 실행기는 백엔드 모듈의 실제 로드 경로를 확인하고 임시 HOME·TMPDIR, 고정 NER 및 네트워크 차단 아래 실행합니다. P3-a q/r 대조 119개와 P2 계정 대조 24개를 재실행했고, P2 결과는 `f39d078`과 일치했습니다. XLDAPR 12개, core 작성자 위장 24개, P1 머리말·바닥말 24개가 통과했습니다. Office 회귀는 1,271건 통과, 실행 환경 의존 13건 건너뜀이었습니다. [보호 프로브 실행기](../../scripts/probe-xlsx-p3.py)

## 공유 수식과 셀 스타일 후속

같은 고정 NER와 SHA-256 고정 표본에서 이전 구현의 **14/32**가 후속 구현의 **16/32**로 늘었습니다. `develop`을 포함한 원격 기준 `b92469b`와 그 위에 후속 작업을 적용한 `7a8618a`에서도 같은 결과를 확인했습니다. 기존 발급 회귀는 0건이고 나머지 30개 파일의 판정과 첫 차단 사유는 같습니다. 셀 수식 13개와 조건부 서식 수식 3개, 공유 문자열 및 복원된 셀 스타일 이름과 참조를 원본과 대조했습니다.

| 파일 | 이전 첫 차단 | 후속 판정 |
| --- | --- | --- |
| `issue_206.xlsx` | 사용자 정의 `cellStyle@name` | 셀 스타일 이름 가림과 WMF 썸네일·프린터 설정 제거 후 발급·검증·복원. 원본의 셀 스타일 레코드 827개와 배열 수식·캐시 유지 |
| `issue_268.xlsx` | 수식 안의 보호값 후보 | 조건식의 분기를 개별 검사한 뒤 발급·검증·복원. 공유·배열 수식 5개 유지 |

`functions-excel-2010.xlsx`는 `numFmt@formatCode`의 리터럴 검사에서 계속 차단됩니다. 별도 대조에서는 공유 범위 `C17:N19`의 마스터 `D17`과 자동 인쇄 배율을 허용했고, 범위 밖 마스터와 유효하지 않은 배율은 차단했습니다. 숫자 규칙을 적용하지 않는 구조 GUID의 예외는 이 변경에서 추가한 셀 스타일 UID에 한합니다. [구조 검증 사양](../specs/xlsx-structure-catalogue.md#워크시트-배치와-조건부-서식)

```sh
backend/.venv/bin/python scripts/measure-xlsx-protection.py \
  --baseline b92469b --candidate 7a8618a \
  --corpus "$UMYA_TEST_FILES" --ner-manifest "$PINNED_NER_MANIFEST"
```

저장소 보호 프로브를 같은 오프라인 환경에서 다시 실행했습니다. P3-a q/r 119개, P2 계정 24개 및 XLDAPR·core 작성자·P1 60개가 기대 결과와 일치했습니다. Office 회귀는 1,300건 통과, 실행 환경 의존 13건 건너뜀이었습니다.
