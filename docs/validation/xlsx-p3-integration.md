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
  --baseline 11bd505 --candidate e869806 \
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
