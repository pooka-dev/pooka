# 0008 파일 가명 사본과 방 단위 대응표 저장

- 날짜 2026-11-26
- 상태 채택 · 파일 가명 사본과 방별 저장 구현([보호 실행 사양](../specs/protected-runtime.md))
- 대체 [0004](0004-outbound-privacy-boundary.md) 결정 1(대응표는 RAM에만)을 **파일 가명 사본에 한해** 대체한다. 채팅과 보호 문서 실행의 금고는 0004대로 RAM에 둔다.

## 맥락

사용자는 파일을 그대로 AI에 올리는 경우가 많다. 텍스트만 가려 보내는 지금의 경로로는 이 습관을 바꿀 수 없다. 사용자는 같은 형식의 파일을 맡기고 같은 형식으로 돌려받기를 원한다([보호 실행 사양](../specs/protected-runtime.md)). 파일은 몇 시간이나 며칠 뒤에 돌아올 수 있다. 그런데 0004는 대응표를 실행이 끝나면 비우고, “금고를 이어 쓰는 재개는 요구가 확인되면 다시 결정한다”고 했다. 2026-11-26 사용자가 이 요구를 확인했다.

## 결정

1. **파일 사본용 대응표는 방 단위로 기기에 암호화 저장한다(F1).** 앱 키로 암호화하고, 원본 파일과 같은 앱 데이터 경계에 둔다. 방을 지우면 함께 지운다. 같은 방의 같은 값은 같은 토큰을 받는다. 채팅·보호 문서 실행 금고와는 섞지 않는다.
2. **가명 사본은 pooka 밖으로 내보낼 수 있다(F2).** 사본에는 원래 값이 없다. 파일 이름과 검사 보고서에 “가명 사본”을 표시한다. 원래 값은 같은 방에서만 되돌릴 수 있다.
3. **보내거나 내보내기 전에 사본 전체를 다시 검사한다.** 같은 탐지기와 방 사전으로 다시 검사해 남은 값이 0건이어야 한다. 검사할 수 없는 부위(미지원 이미지, 삽입 개체, 스캔 페이지)는 제거하거나 발신을 차단한다. 사용자는 보내지 않기를 고를 수 있다.
4. **에이전트는 방 작업 폴더의 가명 사본만 다룬다(F3).** 실행기별로 폴더 밖 읽기를 막는 설정이 시험을 통과한 경우에만 파일 도구를 켠다. 통과하지 못한 실행기에는 사본을 텍스트로만 보낸다. 2026-11-26 시험에서 Claude `auto`와 Codex `read-only`는 폴더 밖을 읽었다. `manual` + 승인 자동 거절은 막았다. 그래서 Claude는 `manual`로 두고 권한 확인을 pooka에 넘긴다. pooka가 경로로 판단해 폴더 안은 허용, 밖은 거부한다. Codex는 텍스트로만 보낸다.
5. **복원은 정확히 일치하는 토큰만 바꾼다.** 이 방 금고에 없거나 모양이 바뀐 토큰은 바꾸지 않고 위치를 보고한다.
6. **엔진은 앱과 분리한 `packages/mask-everything/` 패키지로 만든다.** 앱 코드를 import하지 않고, API(`mask`·`verify`·`restore`)와 CLI를 제공한다.

## 선택지

| 선택지 | 판단 |
| --- | --- |
| 0004처럼 RAM 금고만 사용 | 파일이 돌아올 때 복원할 수 없다. 사본 왕복의 가치가 사라진다. |
| 사본마다 별도 금고 | 같은 방의 여러 파일에서 같은 사람이 다른 토큰을 받아, 에이전트가 문서를 엮어 읽지 못한다. |
| 사본 내보내기 금지(pooka 안에서만 사용) | 다른 서비스에 파일을 올리는 습관을 바꾸지 못한다. |

## 영향

- 원문과 가명의 연결이 방이 지워질 때까지 기기에 남는다. 기기 접근 권한이 있는 사람은 앱을 통해 복원할 수 있다. 앱 데이터 보호와 같은 수준이다.
- 내보낸 사본이 남의 손에 들어가도 원래 값은 없다. 다만 토큰 길이로 원래 값의 대략적인 길이와 유형이 드러난다(0004와 같음).
- **열린 질문:** 0004 결정 4는 검증된 NER이 없으면 외부로 가는 자유 텍스트를 막는다. 파일 사본은 문서 전체를 담으므로, 규칙과 사전이 놓친 이름·주소가 남을 수 있다. 사본을 내보내기 전에 미리보기 검토를 필수로 할지, NER을 요구할지 023 구현 전에 정한다.

[보호 실행 사양](../specs/protected-runtime.md) · [0004 기기 밖 자료의 가명처리](0004-outbound-privacy-boundary.md) · [0002 CLI 권한 결정](0002-subscription-cli-chat.md#결정)

## 2026-11-27 이미지 보호 결정

검증한 지원 이미지에서는 원래 픽셀을 기기에 두고, 내보낼 픽셀에는 복원할 수 없는 영구 가림을 적용한다. 가린 영역이 추론에 필요할 때는 승인한 범위의 가명 치환자를 요청 본문에 쓴다. 컨테이너·삽입 이미지·다중 페이지 지원은 검증한 조합별로 확정한다. [현재 이미지 동작](../specs/document-review.md#이미지-공지) · [보호 실행 사양](../specs/protected-runtime.md)

## 2026-11-28 VeilKit 연동

VeilKit의 정형 탐지와 Word 인라인 하이픈 처리를 POOKA 보호 경로에 도입한다. 미릴리스 소스의 필요한 부분을 고정해 제품과 독립 파이프라인 wheel을 같은 소스로 빌드한다. 기존 규칙과 겹치는 후보는 구간을 합치고 기존 유형을 우선한다.

VeilKit의 문서 어댑터는 각각 처리 영역을 선언한다. POOKA는 방별 암호화 SQLite, 기존 토큰, 패키지 전 부위 검사와 출력 바이트 재검사를 사용한다. PDF, PPTX, 바이너리 HWP, 새 OCR과 RocksDB를 채택하려면 각각 파일 전 부위와 배포 환경에서 적용 조건을 확인한다.

### 파일 대응표의 키셋 암호화

VeilKit `7e82d64b344460efac7c894a2d7fdf891f56e9f6`의 키셋 암호화 모듈을 소스에 고정한다. 기존 SQLite 행의 암호문에 이를 적용하고, POOKA 전용 키와 인증 데이터에 포함된 방 ID·리비전으로 복원 범위를 확인한다. 기존 Fernet 대응표는 읽을 수 있으며 같은 방에서 새 토큰이 추가될 때 갱신한다. 기존 토큰만 쓰는 작업에서도 저장 한도에 가까운 대응표를 다시 쓰는 부담을 피한다. 파일 토큰과 데이터베이스 스키마는 기존 계약을 유지한다.

VeilKit의 독립 SQLite 저장소는 전용 파일과 변경 불가능한 키셋을 사용한다. 현재 인터페이스에서 두 저장소를 사용하면 POOKA 리비전 실패나 방 삭제 때 같은 트랜잭션으로 대응표를 정리할 수 없다. 기존 방 행에 암호화 결과를 저장해 리비전 확인, 파일 용량 제한, 방 삭제를 앱 SQLite가 처리하도록 한다. [현재 사양](../specs/protected-runtime.md#파일-가명-사본과-복원) · [MIT 고지](../../backend/pipeline/privacy/VEILKIT-LICENSE.txt)

데스크톱과 백엔드 wheel은 도입한 소스의 원본 MIT 고지를 함께 배포한다. 독립 privacy와 mask-everything wheel도 각각 자체 배포 파일에 고지를 담는다. 원본 파일과 스냅샷은 제3자 고지에서 확인한다. [VeilKit 출처](../../THIRD_PARTY_NOTICES.md#veilkit--mit)

백엔드 소스 배포본은 제품 코드와 마이그레이션, 빌드 설정, 고지를 포함한다. 로컬 도구 설치본과 개발 평가 자료는 체크아웃에 둔다. [배포 파일 목록](../../backend/pyproject.toml)

## 2026-11-30 Office 구조와 개인정보 검사

Office XML의 부품 경로, 관계 URI, 네임스페이스 접두부를 사용자 텍스트와 함께 NER에 입력하면서 고정 모델이 파일 형식에 공통인 문자열을 개인정보로 분류했다. 그 결과 정상 XLSX·DOCX·HWPX도 고칠 수 없는 위치에서 값이 탐지됐다는 이유로 거절됐다.

허용된 구조는 패키지 검사, 정형 규칙과 방 사전으로 확인한다. 본문과 셀의 논리 텍스트, 사용자 메타데이터 및 구조로 확인되지 않은 값은 현재 로컬 NER까지 적용한다. 편집 가능한 메타데이터는 가리고, 나머지에서 값이 탐지되면 처리를 중단한다. XLSX가 명시적으로 기본 천 단위 정수 서식을 적용한 셀은 기기에서 표시 문자열을 만들어 NER로 검사하고, 저장된 숫자를 규칙과 방 사전으로 별도 검사한다. 생성과 검증이 동일한 분류를 사용한다. [현재 사양](../specs/protected-runtime.md#파일-가명-사본과-복원)

### Office 365와 한컴 HWPX 합성 표본

- Excel은 MS-XLSX 30.0의 Transitional 스키마를 참조한다. 검증 표본에는 `x14ac`·`xr`·`xr2`·`xr3`와 `mc:Ignorable`, 워크시트의 `xr:uid` 및 행 높이 보정 속성 `x14ac:dyDescent`가 있다. GUID는 지정된 XML 요소·속성과 표준 형태를 모두 확인한다. Excel 순번형 GUID에 한해 고정 0 패딩을 규칙 검사 입력에서 빼며 전체 GUID는 방 사전으로 검사한다. 그 밖의 GUID는 원문에 정형 규칙을 적용하며, 셀·본문·사용자 메타데이터는 기존 검사를 적용한다. [MS-XLSX 30.0](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-xlsx/2c5dee00-eff2-4b22-92b6-0738acd4475e) · [Excel 확장 스키마](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-xlsx/6624db33-496c-47f7-a562-a54cb01b133f) · [행과 시트 속성](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-xlsx/07d607af-5618-4ca2-b683-6a78dc0d9627)
- Word는 MS-DOCX 23.0의 확장 선언을 참조한다. 표본은 `w14`·`w15`·`w16se`·`w16cid`·`w16`·`w16cex`·`w16sdtdh`와 DrawingML 테마의 `宋体`, `Malgun Gothic`, `Arial Unicode MS`를 포함한다. 글꼴 값은 등록한 글꼴 관련 요소와 속성에만 적용한다. 작성자·본문·사용자 정의 글꼴은 전체 검사를 받는다. [MS-DOCX 23.0](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-docx/b839fe1f-e1ca-4fa6-8c26-5954d0abbccd) · [Word 확장 스키마](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-docx/d0a2e301-0ff7-4e9e-9bb7-ff47070dce0a) · [DrawingML 글꼴 속성](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.drawing.minorfont?view=openxml-3.0.1) · [Microsoft 글꼴 목록](https://learn.microsoft.com/en-us/typography/font-list/)
- 한컴은 KS X 6101의 2024년 개정과 한컴이 공개한 `header.xml` 예제를 참조한다. 합성 표본에는 한컴 2011·2016 네임스페이스 선언과 `함초롬바탕`이 있다. 패키지 부품 허용 범위와 메타데이터 검사 기준은 그대로 적용한다. [KS X 6101](https://www.standard.go.kr/KSCI/standardIntro/getStandardSearchView.do?ksNo=KSX6101&menuId=503&tmprKsNo=KSX6101&topMenuId=502) · [한컴 HWPX 예제](https://tech.hancom.com/python-hwpx-parsing-1/)

합성 표본의 생성·검증·복원을 두 macOS 번들 VeilKit 환경에서 확인했다. 새 Office·한컴 프로그램으로 저장한 실제 파일과 선택적 확장 부품은 별도 인수 범위다.

### 편집기 메타데이터 제거 1단계

DOCX의 `word/people.xml`은 본문에 직접 연결하지 않는 작성자 목록이다. 해당 부품과 표준 내부 관계, 콘텐츠 유형이 일치할 때 세 항목을 함께 제거한다. 문서에 해당 관계 ID를 직접 사용하는 위치가 있으면 차단한다. 주석과 변경 이력의 작성자 값은 기존 가명 대응표로 복원한다.

HWPX는 패키지의 직접 메타데이터에서 확인한 `creator`와 `lastsaveby`를 제거한다. 첫 페이지 미리보기 PNG와 확인한 선언을 제거하고, 남아 있는 경로나 부품 ID 참조가 있으면 차단한다. 미리보기 텍스트에는 본문과 같은 탐지기를 적용하고 원래 인코딩과 BOM을 유지한다. 제거된 부품과 메타데이터는 방의 복원 대응표에 저장하지 않는다.

삭제한 작성자와 계정의 값은 방 사전의 매칭 구현에 파일 단위로 추가한다. 공급자 코드는 허용한 열거값인지 확인한다. 한글 두 음절이나 라틴 문자 세 자 이상이 포함된 전체 값은 조사나 굴절이 붙어도 가리고 같은 기준으로 잔존을 검사한다. 구성 토큰은 왼쪽 경계와 오른쪽 경계 또는 등록된 접미를 대조한다. 복원에는 실제로 가린 위치의 토큰을 사용한다. API에는 제거 항목 이름을 제공한다. 이미 가린 사본을 별도로 검증할 때는 현재의 방 사전과 탐지기가 적용된다. `mask-everything` wheel은 이 매칭을 공유하는 `pooka-pipeline-privacy` 0.1.2 이상을 사용한다.

BOM 없는 미리보기는 NUL 없는 엄격한 UTF-8을 우선하고, UTF-16은 바이트 순서에 대한 근거를 확인한다. 출력은 UTF-8과 UTF-16 양쪽 바이트 순서로 검사한 뒤에 사본을 발급한다. UTF-32는 차단한다. [합성 검증과 재현](../validation/office-editor-parts.md)

관계의 `TargetMode`는 세 형식 모두 `Internal`만 허용한다. DOCX·HWPX에서는 이 값에도 제거한 편집기 값의 잔존 검사를 적용한다. XLSX 머리말과 사용자 지정 보기의 예외는 지정된 워크시트 XML 위치에 한정한다.

첫 안정판 지원 범위는 결정 대기 중이다. 실기기 인수에서는 합성 편집기 사용자명으로 `.docx`와 `.hwpx`를 다시 저장해 새 부품과 인코딩을 기록한다. 지원하는 구조에서는 Word·한컴이 가명 사본과 복원본을 복구 안내 없이 열고, 주석·변경 이력 및 본문·표를 보존하는지 확인한다. 확장 주석이나 RDF처럼 차단되는 부품도 재저장본에서 기록한다. [처리 항목](../specs/protected-runtime.md#편집기가-저장한-개인정보-메타데이터)

## 2026-11-30 XLSX 머리말과 바닥말

인수 합성 파일의 `&C excel-header@example.test`에서 고정 NER이 `C`를 개인정보로 분류했다. 이메일은 가려졌으나 가명 사본의 정렬 코드가 손상됐다. 여섯 머리말·바닥말 요소는 Excel 코드를 먼저 확인하고 구역별 표시 텍스트에 탐지기를 적용한다. `김&B민수`처럼 서식으로 나뉜 값은 구역 안에서 하나로 탐지하고 런마다 원래 위치에 토큰을 놓는다. 이 방식은 기존 대응표로 각 런을 개별 복원할 수 있다. [Excel 구역과 글꼴 문법](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-oi29500/c167a243-45ad-4def-816e-7032fb1adf5c)

독립 리뷰에서 페이지 오프셋과 뒤 텍스트에 걸친 전화번호·주민번호가 원시 XML에 남는 것을 재현했다. 생성과 검증은 코드 포함 원시 문자열에 정형 규칙과 방 사전을 적용하고, 구역별 텍스트와 개별 런에는 NER도 적용한다. 원시 문자열에서 찾은 보호값이 편집 가능한 런 하나에 들어가면 다른 검출 결과와 합쳐 가리며 코드와 겹치면 파일을 차단한다. [현재 사양과 제한](../specs/protected-runtime.md#파일-가명-사본과-복원)

워크시트의 사용자 지정 보기는 일반 머리말·바닥말과 동일하게 처리한다. 글꼴 크기는 1~3자리 정수로 된 1~409포인트를 허용한다. 색상은 6자리 RGB 또는 두 자리 테마 ID와 부호가 붙은 색조를 지원한다. Open XML의 두 자리 색조와 Excel VBA가 문서화한 세 자리 백분율을 처리한다. [사용자 지정 보기](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.spreadsheet.customsheetview?view=openxml-3.0.1) · [Open XML 서식 코드](https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.spreadsheet.evenheader?view=openxml-3.0.1) · [VBA 서식 코드](https://learn.microsoft.com/en-us/office/vba/excel/concepts/workbooks-and-worksheets/formatting-and-vba-codes-for-headers-and-footers) · [Excel 글꼴 크기](https://support.microsoft.com/en-us/office/fonts/change-the-font-size)

두 번째 리뷰에서 고정 NER이 Calibri·나눔고딕과 사용자 지정 보기의 GUID를 보호값으로 분류해 정상 머리말을 차단하는 것을 확인했다. 정규화 후 허용목록에 정확히 일치하는 글꼴명과 스타일명은 정형 규칙과 방 사전을 적용한다. 그 밖의 글꼴 인수는 각각 전체 검사를 받는다. 지정한 XML 위치에서 GUID 형식과 일치하는 사용자 지정 보기 식별자는 방 사전으로 확인하고 형식이 잘못된 값은 차단한다. [허용목록과 위치](../specs/protected-runtime.md#파일-가명-사본과-복원)

## 2026-11-30 Excel 구조 속성의 타입 확인

고정 한국어 NER이 공개 Excel 저장본 15개에서 `fileVersion@rupBuild`를 처음 가릴 값으로 분류했다. 정확한 부품과 QName 경로에 등록된 값의 문법·범위·참조를 확인하고 정형 규칙과 방 사전을 적용한다. 숫자 셀에는 원문과 무손실 정규 표현을 검사하고 기본 천 단위 정수 표시의 기존 NER을 적용한다. 사용자 정의 서식과 통합 문서의 자유 입력 위치는 전체 검사를 받는다. [등록 목록](../specs/xlsx-structure-catalogue.md)

Excel 저장 식별자를 가명 사본에 보존하면 다른 곳의 동일 문서와 연결할 수 있다. Excel 외 작성기가 이 런타임 요소를 제외하도록 명시한 MS-XLSX에 따라, 검증한 `xr:revisionPtr`를 사본에서 제거하고 사본의 반복 식별자를 검사한다. Excel 지원 범위는 같은 입력의 제품 발급률과 실편집기 재저장 인수 결과로 결정한다. [MS-XLSX §2.4.72](https://learn.microsoft.com/en-us/openspecs/office_standards/ms-xlsx/5082e3cf-b020-4599-b656-3b4207f0470d) · [고정 표본 결과](../validation/xlsx-structure-catalogue.md)

독립 리뷰에서 Excel이 전화번호의 앞자리 0을 생략해 숫자로 저장한 경우를 재현했다. 숫자의 원시·정규·지원 표시 형태에 정형 규칙을 적용하고, 기존 NER이 보호하던 긴 정수와 기본 천 단위 표시를 계속 검사한다. 탐지된 일반 숫자 셀은 숫자 전용 가명 토큰을 사용해 복원 시 원래 값과 타입으로 돌아온다. 보호값이 있는 수식 캐시와 불변 속성은 차단한다. [숫자 셀 규칙과 검증](../specs/xlsx-structure-catalogue.md#숫자-셀과-표시-서식)

두 번째 독립 리뷰는 긴 정수 NER이 일반 견적 금액과 계산 결과를 차단함을 확인했다. 숫자 셀과 숫자 캐시는 정형 규칙과 방 사전으로 검사하고, 계좌 번호에는 가까운 라벨이나 열 머리글을 확인한다. 숫자 셀을 가렸거나 수식 캐시에 보호값이 있으면 통합 문서의 수식 캐시를 제거하고 다시 계산하도록 지정한다. 다른 텍스트 표현으로 재저장된 숫자 토큰은 같은 방에서 문자열로 복원한다. 표시 서식과 수식은 확인한 문법 안에서 리터럴을 따로 검사한다. [적용 후 고정 표본 결과](../validation/xlsx-structure-catalogue.md)

세 번째 독립 리뷰에서 선행 0이 없어진 주민번호와 분할된 셀 값으로부터 재계산되는 주민번호를 재현했다. 주민번호 후보에서 생략된 0을 채워 날짜와 구분 숫자를 확인한다. 수식 캐시의 보호값을 제거하려면 참조한 최종 입력이 가려졌는지 먼저 확인한다. 단일 직접 참조는 입력에 적용된 가명 문자열을 그대로 반환하므로 일부가 가려진 문자열도 사용할 수 있다. 확인할 수 없는 수식 입력이나 가려지지 않은 합성 입력이 있으면 사본을 차단한다. 계좌 머리글 탐지는 병합 범위와 헤더 이후의 전체 열에 적용한다. [현재 규칙과 재측정](../specs/xlsx-structure-catalogue.md#숫자-셀과-표시-서식)
