# XLSX 구조 속성의 개인정보 검사

가명 사본 생성과 사후 검증은 Transitional SpreadsheetML의 통합 문서·스타일·워크시트, DrawingML 테마 및 일부 패키지 메타데이터를 부품별로 검사합니다. 타입 목록을 사용하려면 부품 경로와 루트부터 대상까지의 요소 QName 및 속성 QName이 일치해야 합니다. 접두사는 선언한 네임스페이스 URI로 해석합니다. 등록 값은 전체 문법·범위·참조를 확인하고 정형 규칙과 방 사전으로 검사합니다. 문법과 참조에 실패하거나 치환할 수 없는 위치에서 보호값이 탐지되면 사본 발급을 중단합니다. [SpreadsheetML 코드 목록](../../backend/pipeline/file_pseudonyms/excel_catalogue.py) · [테마와 메타데이터 코드 목록](../../backend/pipeline/file_pseudonyms/excel_theme.py) · [ECMA-376 Part 1, Part 4](https://ecma-international.org/publications-and-standards/standards/ecma-376/)

| 부품과 루트에서 시작하는 요소 경로 | 등록한 값 | 규격 |
| --- | --- | --- |
| `workbook/fileVersion` | `rupBuild`는 ASCII 숫자 1~5자리의 Excel 빌드 문자열 | Part 1 §18.2.13, Annex A.2 |
| `workbook/workbookPr` | `defaultThemeVersion`은 32비트 부호 없는 정수 | Part 1 §18.2.28 |
| `workbook/bookViews/workbookView` | `windowWidth`·`windowHeight`는 0~2,147,483,647, `xWindow`·`yWindow`는 부호 있는 32비트 정수, `tabRatio`는 0~1000 | Part 1 §18.2.1·§18.2.30 · [MS-OI29500 §2.1.587](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-oi29500/6cdbff1e-167a-4316-bdfe-387b87fc6e58) |
| `workbook/calcPr` | `calcId`는 32비트 부호 없는 정수, `calcMode`는 `auto`·`manual`·`autoNoTable`, `refMode`는 `A1`·`R1C1`, `fullCalcOnLoad`는 XML Schema 불리언 | Part 1 §18.2.2 및 Annex A.2 |
| `styleSheet/numFmts/numFmt`, `styleSheet/{cellXfs,cellStyleXfs}/xf` | `numFmtId`는 32비트 부호 없는 정수. 선언 ID의 중복을 차단합니다. XF는 0~163 예약 범위 또는 정확히 한 개의 사용자 정의 ID를 참조해야 합니다. | Part 1 §18.8.30·§18.8.45 |
| `styleSheet/fonts/font/color`, `styleSheet/fills/fill/patternFill/{fgColor,bgColor}`, `worksheet/sheetPr/tabColor` | `rgb`는 8자리 ARGB, `theme`은 0~11, `indexed`는 0~65, `auto`는 XML Schema 불리언, `tint`는 −1~1의 유한 소수 | Part 1 §18.3.1.15·§18.3.1.93·§18.8.3·§18.8.19 |
| `styleSheet/tableStyles` | `defaultPivotStyle`의 등록 내장 이름 `PivotStyleLight16` | Part 1 §18.8.42 |
| `worksheet/dimension`, `worksheet/sheetViews/sheetView/selection` | `ref`는 정방향 A1 범위 또는 단일 주소, `activeCell`은 단일 주소. XFD 열과 1,048,576 행까지 검사합니다. | Part 1 §18.3.1.35·§18.3.1.78·§18.18.7·§18.18.62 |
| `worksheet/cols/col`, `worksheet/sheetFormatPr`, `worksheet/sheetData/row` | `min`·`max`는 1~16,384이고 `min ≤ max`입니다. `width`는 0~255, `baseColWidth`는 0~255, `defaultColWidth`는 0 이상 65,536 미만, `defaultRowHeight`·`ht`는 0~409.5입니다. | Part 1 §18.3.1.13·§18.3.1.73·§18.3.1.81 · [MS-OI29500 §2.1.598](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-oi29500/727f4736-6cba-40e3-b4d3-ce319885780e) · [MS-OI29500 §2.1.650](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-oi29500/1d47296a-5b00-4fc2-b4d7-c7efc8fff0fc) |
| `worksheet/sheetData/row/c` | `r`은 포함 행과 일치하는 A1 주소, `s`는 0~65,490 범위에서 실제 `cellXfs` 위치, `t`는 `b`·`d`·`e`·`inlineStr`·`n`·`s`·`str` | Part 1 §18.3.1.4·§18.18.7·§18.18.11 · [MS-OI29500 §2.1.590](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-oi29500/2fd4e47f-0965-4c60-95bd-cff980b6c325) |
| `workbook/extLst/ext`, `styleSheet/extLst/ext`, `worksheet/extLst/ext` | 등록된 `uri`는 고정 확장 GUID와 정확히 한 개의 지정된 자식 QName으로 검사합니다. MS-XLSX 내장 슬라이서 이름, 계산 기능 이름, `x15:workbookPr@chartTrackingRefBase` 불리언과 `x14:dataValidation@xr:uid`를 등록합니다. 계산 기능 이름은 §2.6.199와 고정 Excel 표본에서 확인한 코드 상수입니다. | Part 1 §18.2.7·§18.2.10·§22.9.2.4 · [MS-XLSX §2.2.4.9](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-xlsx/d8afb021-974d-403a-84de-21af334d3d1d) · [§2.2.4.11](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-xlsx/e29966e2-5baa-4fcf-84c9-082025e1be13) · [§2.2.4.12](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-xlsx/07d607af-5618-4ca2-b683-6a78dc0d9627) · [§2.6.199](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-xlsx/d158be0b-3e69-4226-a78c-a96d3fcee017) |
| `workbook/sheets/sheet`, `worksheet/sheetData/row`, `sheetViews/sheetView/selection` | 등록한 `sheetId`·`r`의 정수 범위, 행의 열 범위 `spans`, 셀 범위 배열 `sqref`를 검사합니다. `sheetView@zoomScale`은 10~400, `tabSelected`와 `col@customWidth`는 XML Schema 불리언입니다. | Part 1 §18.2.19·§18.3.1.13·§18.3.1.73·§18.3.1.78·§18.3.1.87 |
| `styleSheet/cellXfs/xf`, `styleSheet/cellStyleXfs/xf`, `styleSheet/fonts`, `styleSheet/borders/border/{left,right,top,bottom}` | `fillId`는 실제 채우기 인덱스, `count`는 실제 글꼴 수를 대조합니다. 테두리 `style`은 표준 열거에 한합니다. | Part 1 §18.8.4·§18.8.23·§18.8.45·§18.18.3 |
| `workbook/workbookProtection`, `worksheet/sheetProtection` | 해시와 솔트는 정규 base64로 검사하고 해시 길이는 선언된 SHA 알고리즘과 대조합니다. `spinCount` 계열은 상한을 둔 부호 없는 정수입니다. 디코딩 결과의 읽을 수 있는 문자열에도 탐지를 적용합니다. | Part 1 §18.2.29·§18.3.1.85 |

테마는 `xl/theme/themeN.xml`의 정해진 DrawingML 요소 경로에서 색 변환 비율, 각도·위치·거리, 정렬, 불리언, PANOSE를 확인합니다. 테마 이름과 스타일·테마의 글꼴명은 등록한 Excel 기본 이름과 P1에서 확인한 표준 글꼴에 한합니다. Microsoft 테마 패밀리 확장은 지정된 `uri`와 자식 QName, 해당 GUID와 알려진 접두사를 확인합니다. 패키지 `docProps/app.xml`에서는 알려진 Excel 응용 프로그램 이름, 올바른 `HeadingPairs` 안의 분류 머리글, 실제 시트와 일치하는 기본 시트 제목에 정형 규칙과 방 사전을 적용합니다. 사용자가 지정한 제목과 시트 이름은 전체 탐지를 받습니다. [ECMA-376 Part 1 §20.1, §22.2](https://ecma-international.org/publications-and-standards/standards/ecma-376/)

### 워크시트 배치와 조건부 서식

수식의 `ref`는 유효 A1 범위입니다. 배열·데이터 표의 범위는 해당 수식 셀로 시작하고, 공유 수식 범위는 수식 셀을 포함하며 부호 없는 공유 인덱스 `si`가 있어야 합니다. 병합 범위는 정방향 주소에 한하고 `mergeCells@count`가 있으면 실제 범위 수와 비교합니다. 보기 확대율, 행·열의 윤곽·불리언 속성, 여백과 인쇄 설정은 등록한 문법 및 수치 범위를 검사합니다. `pageSetup@scale`은 10~400과 Excel의 자동 설정 0을 허용합니다. 스타일 레코드의 개수와 채우기·글꼴·테두리·기본 스타일 참조를 실제 표에 대조합니다. 테두리와 조건부 서식의 글꼴·채우기 색상, 지정된 테마 개체 기본값의 선·본문 속성에도 해당 구조 검사를 적용합니다. [공유 수식 범위](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.spreadsheet.cellformula?view=openxml-3.0.1) · [Excel 인쇄 설정](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-oi29500/7d79dcce-d8fb-43da-a189-f0e46658da62)

`conditionalFormatting/cfRule/formula`는 확인한 시트의 `expression` 및 `cellIs` 규칙과 정확한 자식 위치를 확인한 뒤 기존 통합 문서 수식 파서로 검사합니다. 수식 수가 연산자와 맞아야 하고, `dxfId`는 실제 차등 서식을 가리켜야 합니다. 문자열 리터럴과 시트·정의 이름에는 전체 탐지를 유지하고 숫자 리터럴에는 정형 규칙과 방 사전을 적용합니다. `top10` 규칙은 순위와 플래그를 검증합니다.

공유·인라인 문자열의 발음 주석은 본문과 합친 표현, 본문 표현, 주석을 합친 표현과 개별 주석을 모두 검사합니다. 가림 구간이 발음 주석 사이에 걸치면 주석마다 토큰을 나눠 같은 방에서 복원할 때 각 노드의 원래 문자열과 범위 속성을 유지합니다.

등록한 `builtinId`와 정확히 대응하는 내장 셀 스타일 이름은 원래 이름을 유지합니다. 사용자 정의 이름과 대응하지 않는 이름에는 원문과 Excel 이스케이프를 푼 표현에 전체 탐지를 적용합니다. 탐지된 이름은 한 개의 토큰으로 가리고 실제 스타일을 가리키는 `xfId`를 유지합니다. 같은 방에서 가림 전의 이름 표기를 복원합니다. [셀 스타일 이름과 참조](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.spreadsheet.cellstyle?view=openxml-3.0.1)

`styleSheet/cellStyles/cellStyle@xr:uid`의 구조 GUID는 중괄호와 16진수 그룹을 검사합니다. 해당 문법에 맞는 셀 스타일 UID에는 방 사전과 경로·작성자 강제 용어를 적용합니다. 검사 대상은 원문과 하이픈 없는 표현, 등록한 Excel 순번형의 순번입니다. 문법에 맞지 않는 셀 스타일 UID는 차단합니다. 기존 워크시트 UID 등 다른 속성에는 해당 위치의 검사 규칙을 적용합니다.

### 숫자 셀과 표시 서식

숫자 셀은 `worksheet/sheetData/row/c/v`에서 `t="n"` 또는 타입이 생략된 경우입니다. 저장 문자열과 유한한 무손실 정규 표현, 지원하는 표시 문자열에 정형 규칙과 방 사전을 적용합니다. Luhn 검사를 통과하는 카드 후보와 13자리 주민·외국인등록번호도 검사합니다. 등록된 숫자 속성에는 각 값의 구조 규칙과 방 사전을 적용합니다. 색조의 긴 소수 표기는 정수부, 명시적 전화·주민번호 형태 및 전체 방 사전 일치를 검사합니다. [Part 1 §18.3.1.4·§18.3.1.96](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.spreadsheet.cellvalue)

선행 0이 생략된 10~12자리 정수는 13자리로 채운 뒤 생년월일과 구분 숫자 3·4·7·8을 확인합니다. 전화번호는 선행 0과 국가번호 변형을 국내 표기로 바꿔 접두와 길이를 대조합니다. 국내 표기에서 휴대전화 010은 11자리, 011·016~019는 10~11자리, 서울 02는 9~10자리, 그 밖의 유효 지역번호는 10~11자리이며 지역번호 다음 숫자는 1~9입니다. 070은 11자리, 080은 가입자 번호 7자리를 포함한 10자리, 등록된 개인번호 0502~0508은 11~12자리입니다. 운전면허 후보는 12자리 형태에서 지역 코드 11~28과 발급 연도·일련번호를 확인합니다. [전기통신번호관리세칙 제7조·제8조](https://www.law.go.kr/LSW/admRulLsInfoP.do?admRulId=35486&efYd=0) · [도로교통법 시행규칙 제76조](https://law.go.kr/lsInfoP.do?ancYnChk=0&efYd=20260402&lsiSeq=285317)

숫자 셀의 머리글이나 가까운 라벨이 해당 식별자를 가리키면 후보 범위를 넓힙니다. 주민번호 라벨은 더 짧은 숫자에서도 채운 생년월일과 구분 숫자 1~8을 검사합니다. 전화 라벨은 기존의 넓은 접두·길이 조합을 사용하고, 운전면허 라벨은 12자리 숫자를 검사합니다. 계좌·통장번호·입금·account·A/C·bank 등의 라벨은 10~14자리 후보를 검사합니다. 병합 머리글은 포함된 열에 적용합니다. 같은 열에서는 머리글 이후의 행을 검사하고, 같은 행에서는 숫자 좌우로 여덟 열까지의 라벨을 확인합니다. 텍스트의 공백과 표기 차이, 문자열 수식의 저장된 라벨도 확인합니다.

자리표시자 `0`·`#`와 제한된 구분자로 이루어진 사용자 지정 정수 서식은 표시 문자열을 계산합니다. 그 외의 수치 서식은 원시값을 검사하며, 식별자와 비슷한 표시를 만들 수 있는데 해석할 수 없으면 차단합니다. 서식 코드에서는 자리표시자·날짜·시간 문법과 인용·이스케이프된 리터럴을 분리하고, 리터럴에 전체 탐지를 적용합니다. [Part 1 §18.8.30](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-oi29500/17d11129-219b-4e2c-88db-45844d21e528)

탐지된 일반 숫자 셀은 전체 값을 문자열 토큰으로 바꿉니다. 같은 방에서 생성 위치가 유지된 토큰은 저장 숫자 문자열과 명시적·생략 숫자 타입으로 복원합니다. 공유 문자열·인라인 문자열로 재저장되거나 MD·TXT·CSV로 옮겨진 토큰도 같은 방에서 텍스트로 복원할 수 있습니다. 가명 사본 검증은 숫자 토큰의 원래 위치를 요구합니다. 보호값이 들어 있는 불변 속성은 차단합니다.

같은 시트의 단순 `SUM(A1:B2)` 또는 `SUM(A1,B2)`의 직접 입력에서는 가린 숫자 한 개가 합계에 **1**을 기여합니다. 셀에는 방 토큰 하나를 인수로 받는 `COUNTA` 수식과 숫자 결과 1이 저장됩니다. 예를 들어 가린 숫자 두 개의 합계는 재계산 후 2입니다. 원래 금액의 합계는 같은 방에서 입력을 복원한 뒤 재계산합니다. 사본에서 수식을 값으로만 내보내면 1만 남아 복원할 토큰이 사라집니다.

숫자 대체는 새로 가리는 단독 값 셀 중 원래 값이 1과 다르고, 대체값이 보호 검사를 통과하며, 사용자 지정 서식이 모두 지원하는 일반 수치 표시인 경우에 적용합니다. 시트당 참조를 최대 4,096칸까지 확인하며, 한 수식의 길이 한도는 2,048자입니다. 그 밖의 입력은 문자열 토큰으로 가립니다. 통화 서식이나 합계 참조는 식별자 검사에 영향을 주지 않습니다. 사본 검증은 숫자 대체 수식의 방 토큰, 셀 구조, 참조 위치와 저장값 1을 확인합니다. 같은 방에서 복원하면 원래 숫자와 타입을 되돌리고, 숫자 대체값을 하나라도 복원하면 통합 문서의 모든 수식 캐시를 비웁니다. [검증 결과](../validation/xlsx-structure-catalogue.md#숫자-규칙별-기여와-sum)

수식 캐시에서 보호값을 찾은 경우 먼저 수식의 입력을 추적합니다. 현재 통합 문서 안에서 실제 시트 관계, 셀과 유한 범위를 확인합니다. 하나의 셀을 그대로 참조하는 수식은 입력으로 사용한 가명 셀을 그대로 참조합니다. 그 밖의 수식은 추적한 최종 입력이 모두 가명으로 치환된 경우에 통과합니다. 가려지지 않은 입력, 순환, 동적 참조 또는 확인할 수 없는 참조가 있으면 사본 발급을 차단합니다.

보호된 입력을 확인했거나 숫자 셀을 가렸으면, 파생 값이 사본에 섞이지 않도록 원본 통합 문서의 수식 캐시를 제거하고 `calcPr@fullCalcOnLoad="1"`을 지정합니다. 원래 수식은 유지합니다. 가명 사본의 재계산 결과는 가린 셀에 따라 바뀔 수 있으며, 제거한 캐시는 복원 대상에서 제외됩니다.

분할된 주민번호 앞·뒷자리처럼 개별 셀에서는 식별자 구조가 없는 값은 결합한 보호값이 저장 캐시에 없으면 남을 수 있습니다. 숫자 검사에서 인식하지 못하는 라벨 오탈자도 있습니다. [대조 사례](../validation/xlsx-structure-catalogue.md#r4-후속-숫자-과탐)

수식은 확인된 내부 시트·셀 참조, 연산자와 허용된 함수 및 해당 함수의 `_xlfn.` 형식을 받습니다. 수식의 문자열 리터럴에는 전체 탐지를, 숫자 리터럴에는 정형 규칙과 방 사전을 적용합니다. 외부 통합 문서 참조나 허용되지 않은 함수 및 안전하게 바꿀 수 없는 리터럴은 차단합니다. `Sheet1`·`시트1`·`Feuil1` 같은 기본 이름과 정확한 `_xlnm.` 내장 이름 목록은 정형 검사 대상으로 봅니다. 사용자 정의 이름의 속성과 본문은 기존 전체 검사를 받습니다. [ECMA-376 Part 1 §18.17, §18.2.5~§18.2.6](https://ecma-international.org/publications-and-standards/standards/ecma-376/)

리터럴 결합 표현은 `&`와 `CONCAT`·`CONCATENATE`·`TEXTJOIN`의 연결 범위에서만 검사합니다. 조건식에 따로 있는 리터럴은 각각 검사하고, 조건식의 반환값이 실제 연결에 쓰이면 파싱한 반환 후보를 연결 표현에도 반영합니다. 인식한 고정 통화 기호와 자릿수 구분으로 이루어진 숫자 서식은 일반 숫자 표시로 검사합니다.

### 등록 값의 근거

| 등록 범위 | 규격과 고정 표본 |
| --- | --- |
| `calcFeatures` | MS-XLSX §2.6.199의 RD·FV·Single·LET_WF와 `issue_178.xlsx`, `wb_with_shared_strings.xlsx`에서 관측한 CNMTM·소문자 LET_WF·LAMBDA_WF·ARRAYTEXT_WF |
| 테마와 글꼴 | ECMA-376 Part 1 §20.1의 형식과 P1 표준 글꼴. Office 2007–2010과 후속 Office 기본 이름, 테마 패밀리, CJK·라틴 글꼴의 실제 철자는 `aaa_theme.xlsx`, `book_lock.xlsx`, `issue_178.xlsx`와 고정 자료군의 다른 표본에서 대조 |
| 응용 프로그램과 분류 머리글 | ECMA-376 Part 1 §22.2의 위치. Microsoft Excel, Microsoft Macintosh Excel, Worksheets와 ワークシート의 철자는 `aaa_theme.xlsx`, `issue_178.xlsx`, `sheet_lock.xlsx` 등에서 대조 |
| 지역별 기본 시트 이름과 서식 | ECMA-376 Part 1 §18.2.19와 §18.8.30의 위치. `issue_225.xlsx`의 `Feuil1`과 `issue_181_2.xlsx`의 날짜 서식을 대조 |

문자열 셀, 공유 문자열, 시트명, 정의된 이름, 머리말, 사용자 지정 서식의 자유 문구 및 미등록 속성에는 기존 검사를 적용합니다. OPC 관계 `Id`와 `r:id`는 기존 관계 정책에서 다룹니다. [OPC 관계 ID](https://learn.microsoft.com/en-us/windows/win32/api/msopc/nn-msopc-iopcrelationship)

`workbook/xr:revisionPtr`의 문서 ID는 외부에서 연결 단서가 될 수 있습니다. MS-XLSX가 Excel 외 작성기에 저장하지 않도록 지정한 이 요소는 관측한 두 형식(`8_{…}`, `13_ncr:1_{…}` 뒤에 들어가는 중괄호 포함 GUID), 자식 없는 정확한 QName, 등록된 속성으로 확인한 뒤 가명 사본에서 제거합니다. `revIDLastSave`는 64비트 부호 없는 정수, `xr6:coauthVersionLast`와 `xr6:coauthVersionMax`는 32비트 부호 없는 정수입니다. 숫자 값은 정형 규칙과 방 사전을 통과해야 제거합니다. `xr10:uidLastSave`는 고정 nil GUID만 허용하고 방 사전을 확인합니다. 발급과 사후 검사에서 문서 ID의 전체·하이픈 없는 표현·첫 8자리와 마지막 12자리의 반복을 확인합니다. 이 메타데이터는 출력의 복원 대상에서 제외합니다. [MS-XLSX §2.4.72](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-xlsx/5082e3cf-b020-4599-b656-3b4207f0470d) · [§2.6.155](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-xlsx/7fc8862a-63f2-4263-8334-b9e72b480c8e) · [§2.5.13](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-xlsx/225430ce-eff8-464a-b667-0797f224ff54)

[고정 표본의 발급 결과](../validation/xlsx-structure-catalogue.md)
