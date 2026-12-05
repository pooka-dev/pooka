# 002 Office 3형식 설치본 재인수

같은 태그의 macOS arm64 DMG와 Windows x64 NSIS EXE를 각각 설치해 XLSX·DOCX·HWPX 가명 사본을 확인한다. 결과와 설치본 SHA-256을 002와 001에 연결한다. [파일 가명 사본 사양](specs/protected-runtime.md#파일-가명-사본과-복원) · [설치와 서명 절차](desktop-release.md)

## 표본과 판정

XLSX는 OfficeCLI로 만든 `master.xlsx`, HWPX는 kordoc으로 만든 `notice.hwpx`, DOCX는 저장소의 합성 XML 패키지를 기반으로 한다. Office 365·한컴 구문 표본은 Excel의 `x14ac`·`xr`과 순번 UID, Word의 `w16` 계열과 테마 글꼴, 한컴의 2011·2016 확장과 함초롬 글꼴 선언을 재현한다. 재현 범위는 네임스페이스·UID·글꼴 선언이다. 앱이 저장하면서 추가하는 부품은 실편집기 재저장에서 조사한다. [표본 생성기](../test-fixtures/office-reacceptance/generate.py) · [표식·부분 표식·기대 사유 매니페스트](../test-fixtures/office-reacceptance/manifest.json)

| 판정 | 기준 |
| --- | --- |
| 통과 | 구조 대조군에서 치환 0건, 같은 방의 사본 검사·복원 성공, 원본 SHA-256 불변 |
| 가림 | 치환 1건 이상, ZIP 내 전체·부분 표식 잔존 0건, 같은 방의 검사·복원 성공, 사양상 제거 항목을 뺀 전체 논리 텍스트와 속성 복원, 원본 SHA-256 불변, 지정 구조 유지 |
| 차단 | HTTP 400 `FILE_PROTECTION_REJECTED`, 매니페스트의 구체적 사유와 일치, 사본 0건 |
| 편집기 부품 기대 차단 | 사본 0건이며 제품 거절 상세에 단일 기본 부품의 정확한 ZIP 경로나 필드 경로가 들어 있다. 함께 거절될 만한 다른 부품과 XML 구문이 없어야 한다. 통과·실패 집계에서 제외한다. |
| 과가림 | 공개값이 사본에서 가려졌거나 치환 건수가 원문의 표식 발생 수를 초과하면 `over-mask`를 기록한다. 공개값은 복원 후 원래대로 돌아와야 한다. 머리말 정렬처럼 지정된 구조가 손상되면 실패로 기록한다. |
| 관찰 | `header-name-format.xlsx`의 `김&B민수` 가림과 서식 변화를 기록한다. 원문이나 부분 표식이 남으면 실패다. |

설치본은 사본에서 HWPX 미리보기 텍스트 `Preview/PrvText.txt`, HWPX `Contents/content.hpf`의 작성자·마지막 저장자, DOCX `docProps/app.xml`의 `Company`·`Manager`를 제거하고 복원본에서도 되살리지 않는다. 숫자 셀을 가린 통합 문서는 수식 캐시를 비우고 복원한 뒤에도 비워 둔다. 매니페스트의 `removed`에 표본별로 제거되는 부품이나 XML 노드와 API의 `removed_parts` 값을 기록한다. 하네스는 입력에서 이 항목만 뺀 기준으로 사본의 ZIP 구성과 지정 구조, 복원본의 논리 텍스트·속성과 표식 위치를 대조한다. 결과의 `removedParts`가 기대와 다르거나 제거 항목이 사본·복원본에 남아 있으면 실패다. 재저장본에는 생성 표본의 제거 목록 중 입력에 있는 항목만 적용한다. 편집기가 추가한 작성자·회사 정보를 제품이 제거하거나, 미리보기 텍스트를 지우면서 `META-INF/container.xml`·`content.hpf`의 선언도 함께 지우거나, 숫자 셀을 가리면서 `calcPr@fullCalcOnLoad`를 지정하면 자동 판정은 실패로 기록한다. 이 경우 차이가 사양상 제거·변경뿐인지 직접 확인한다. [메타데이터 처리](specs/protected-runtime.md#편집기가-저장한-개인정보-메타데이터) · [Office 반복 원문 검증](specs/protected-runtime.md#office-반복-원문-검증) · [숫자 셀과 수식 캐시](specs/xlsx-structure-catalogue.md#숫자-셀과-표시-서식)

구조 HWPX의 원래 견적액 `15000`을 유지하고 보호용 연락처만 제거했다. 합성 사용자 표본에는 인명 U+FFA0, 전화 U+200B, 주민번호 U+2060, 이메일 U+034F와 주소가 들어 있다. 머리말·바닥말·공유 문자열·각주·미주·주석·이력·속성은 아래 표와 매니페스트의 ZIP 위치를 따른다.

| 파일 | 생성 기대 | 사용자 위치 또는 확인 구조 | 원본 SHA-256 |
| --- | --- | --- | --- |
| `structure.xlsx` | 통과 | 수식 · 병합 · 공개 수치 12000 | `f12adf272434490573358bfe235d91ec45d15f78b27002c88214b416f857e6e2` |
| `structure.docx` | 통과 | 공개 본문 | `7148091d5ef81b26b7860568043384b1a6985cf1be2b7cfa2de3f16124b3b4f6` |
| `structure.hwpx` | 통과 | 표 · 공개 수치 15000 · 공개 미리보기 15000(제거) | `0ea8bb41fd97c53be63e7c92e9a75569cf96ad1f67aa75d7ee9bc45e2a547b08` |
| `user-fields.xlsx` | 가림 | 인명·U+FFA0 · 전화·U+200B · 주민번호·U+2060 · 주소 · 이메일·U+034F · 작성자 · oddHeader · oddFooter · evenHeader · evenFooter · firstHeader · firstFooter · 수식 · 병합 · 공개 수치 12000 | `033ecfb4247c7a9d360f8ff22c129662d25e2ca1294752e296d5887e9278caa9` |
| `shared-strings.xlsx` | 가림 | 공유 문자열 분할 이메일 · 수식 · 병합 · 공개 수치 12000 | `64040b9adf1f4964d3138bddc3bb21c787a006aca382348694f4b49550ab6be8` |
| `header-control.xlsx` | 가림 | 인명·U+FFA0 · 전화·U+200B · 주민번호·U+2060 · 주소 · 이메일·U+034F · 작성자 · oddHeader · oddFooter · evenHeader · evenFooter · firstHeader · firstFooter · 수식 · 병합 · 공개 수치 12000 · 머리말 가운데 정렬 | `6de065076153de948ca2e2da7f504b1a230d8b8e32e25b0b2e9cb914ae8a924d` |
| `header-name-format.xlsx` | 관찰 | 서식 문자로 분절된 인명 · 수식 · 병합 · 공개 수치 12000 | `3935f8b479a9df7605fa9ae5afbede929741cd8a81726912bc4e772428f735e9` |
| `user-fields.docx` | 가림 | 인명·U+FFA0 · 전화·U+200B · 주민번호·U+2060 · 주소 · 작성자 · 주석 작성자 · 주석 본문 · 머리말 · 변경 이력 작성자 · 삽입 이력 · 삭제 이력 · 내부 하이퍼링크 표시 이메일·U+034F · 바닥말 · 각주 · 미주 · 핵심 속성 title · 핵심 속성 subject · 핵심 속성 keywords · 핵심 속성 lastModifiedBy · 앱 속성 Company(제거) · 앱 속성 Manager(제거) · 내부 링크 · 공개 본문 | `eb4fce40e467b61269c962fdee1567e1ebbed76bcb82e60b399ebfc4227ea2ba` |
| `user-fields.hwpx` | 가림 | 인명·U+FFA0 · 전화·U+200B · 주민번호·U+2060 · 주소 · 표 셀·미리보기 · 이메일·U+034F·미리보기 · 머리말 · 표 · 공개 수치 15000 · 공개 미리보기 15000(제거) | `8aadb593a465563344458f3a25aa748c6b8145142532537f5f00f848f9619b50` |
| `excel-365.xlsx` | 가림 | 전화 · 일반 셀 · 수식 · 병합 · 공개 수치 12000 · 편집기 구문 | `4eca0adb2d2da907781333948fdd6e508e9aab9e408aed71bb8f2704477844f0` |
| `word-365.docx` | 가림 | 분할 전화 · 이력 작성자 · 공개 본문 · 편집기 구문 | `5acb0158e260e448c11756b84a10ee0a089ae1411f4e634d3616abb8c6c9aec0` |
| `hancom-2016.hwpx` | 가림 | 표 셀·미리보기 · 표 · 공개 수치 15000 · 공개 미리보기 15000(제거) · 편집기 구문 | `1ebf161e226fc342c5652495e9c572582014929b164ee04774f3ad30ae684310` |
| `custom-properties-block.xlsx` | 차단 | 사용자 속성 | `ad7e33508098812d9fecd9e9e6624d8d04e1467ceb0f6af76060aafe0b2de69b` |
| `custom-properties-block.docx` | 차단 | 사용자 속성 | `ee700e14cf695058511f56f3d58d7d82e3901e1cb5a6ecbd9faad4d3d6687889` |
| `hyperlink-display-block.xlsx` | 차단 | 링크 표시 속성 | `36e609194c14b4bf3b99229d2550b6f428179512ff1c493bef4e02aecbe1f14e` |
| `hyperlink-display-structure.xlsx` | 통과 | 수식 · 병합 · 공개 수치 12000 · 공개 링크 표시 | `9d7d4d9de64fba37aa17256827dac97354b0120a3bd9b761061fd5c43c82415d` |
| `numeric-id-block.xlsx` | 가림 | 숫자 셀 주민번호 · 수식 캐시(제거) | `ade3537a89a630c40d07127424d940db4a3e1a24cd38b426772016b7b73cc2ec` |
| `note-block.xlsx` | 차단 | 셀 메모 | `3f7c53e4a72aade6011dd86b4dca7c22ebb42cce278bb57633bd3bbb3b0aa190` |
| `revision-block.xlsx` | 차단 | 변경 이력 작성자 | `56c11d2ec49e927145d95dc7c169ba8f43f22ce26064d96e364a1002af20576e` |
| `creator-block.hwpx` | 통과 | 작성자(제거) | `fb1fb19d13bd79282c8b4ac0e17460c32ceb4646df7b4e9af96e7bd15b1fbd9e` |
| `creator-structure.hwpx` | 통과 | 표 · 공개 수치 15000 · 공개 미리보기 15000(제거) · 작성자(제거) | `75abc0c25a0a994c5d34cecdd2cad8e1f13394f0f29e72233ad27dd7d464ce70` |
| `review-block.hwpx` | 차단 | 사용자 속성 | `e8f6f80058b7b2b0e926ab8aa43a0a4a57fdd77f90acb34832259f379a445e87` |
| `review-structure.hwpx` | 통과 | 표 · 공개 수치 15000 · 공개 미리보기 15000(제거) · 사용자 속성 | `cd784dd652c0b2e427506e5c3f9d9aacf5cde1b139b68a5a51eb6e1dc11b3d00` |
| `settings-block.hwpx` | 차단 | 앱 설정 속성 | `890063a225e25b85ce3c174a9db423803f662f44853dda5e14529cc8e11a2a0c` |
| `font-block.hwpx` | 차단 | 문서 헤더 글꼴 | `abb0f271ae8d8e559cdc8912d3d8977fc282ae0505657046c1c192da9d32ecea` |
| `note-block.hwpx` | 차단 | 메모 | `83c6e81dd74b8bb1a630d443bbf647948d17c2b0fe0c0a70e4ef54730ae5326f` |
| `hyperlink-block.hwpx` | 차단 | 하이퍼링크 이름 | `dcb796a3b9a4bb415c9aeafbe0f23809c95bf2b2d59edbbe85a429f4ef8f2fae` |
| `history-block.hwpx` | 차단 | 변경 이력 | `78e4dfc3059425978487cb8a2635e2c029bec3959d4fce843dbaf43a5f677a11` |
| `comments-extended-block.docx` | 차단 | 선택 부품 | `722e768039fbb31276c78bb4fb2e8ce7a1840da1a28f5c908c5af1e472089beb` |
| `people-block.docx` | 차단 | 사람 목록 · 선택 부품 | `f39eac39e5ad4fade5b035805f572b5fe273f6eaf8d13ba742fa2e6a8817be3f` |
| `custom-xml-block.docx` | 차단 | 임의 XML · 선택 부품 | `27d993e82947ee72cb1e9347eba7ea4dcdd7cdcd50a8616764efbcafc62c8f6a` |

## 후보 설치와 증거 연결

- [ ] 검증용 저장소에 Python 3.11 이상과 Node 24를 준비한다. 온라인일 때 `npm ci --prefix frontend`로 Playwright, `npm ci --prefix desktop`으로 설치된 앱의 ASAR를 읽는 의존성을 설치한다.
- [ ] 세션·모델 키·개인 Office 계정이 없는 임시 OS 사용자 또는 VM에서 서명 후보를 클린 설치한다. 태그·전체 소스 커밋·OS 빌드·설치본 SHA-256·서명자·공증 또는 Authenticode 로그를 보관한다. B1과 privacy 통합 변경이 들어간 후보를 사용한다.
- [ ] Mac은 DMG에서 설치한 앱과 마운트된 DMG의 앱에서 실행 파일과 `Contents/Resources/runtime/desktop-release.json`의 SHA-256을 각각 대조한다. Windows는 서명·해시를 확인한 NSIS를 실행해 깨끗한 설치 경로에 설치하고, 완료 로그·설치 경로·`pooka.exe`·`resources\runtime\desktop-release.json`의 해시를 기록한다.
- [ ] 아래 키로 설치 기록 JSON을 작성한다. Mac은 설치에 사용한 DMG를 읽기 전용으로 마운트한 채 `mountedExecutable`에 DMG 안의 앱 실행 파일 절대 경로를 넣는다. 스크립트가 `hdiutil`의 마운트 정보로 파일이 해당 DMG에 속하는지 확인하고 실행 파일·매니페스트 해시를 설치본과 대조한다. Windows는 검증한 NSIS를 실행한 PowerShell 기록에 명령, 종료 코드, 설치 경로, 파일 해시를 남기고 `installTranscript`와 `installTranscriptSha256`을 추가한다. `method`에는 설치·대조 방법을 적는다.

```json
{
  "installerSha256": "<설치 파일 SHA-256>",
  "executableSha256": "<설치된 실행 파일 SHA-256>",
  "releaseManifestSha256": "<설치된 desktop-release.json SHA-256>",
  "sourceCommit": "<전체 소스 커밋>",
  "installedPath": "<설치된 실행 파일의 절대 경로>",
  "method": "<설치 및 대조 방법과 로그 경로>"
}
```

## 설치본과 번들 런타임 검증

- [ ] Wi-Fi·유선 또는 VM 외부 어댑터를 끊고 기본 Electron 샌드박스로 실행한다. 앱은 임시 HOME과 Electron 프로필을 사용한다. Windows Known Folder API는 환경변수 리디렉션을 따르지 않을 수 있으므로 실제 임시 OS 사용자 또는 VM에서 검증한다.
- [ ] 인수용 Mac에서 네트워크를 분리한 직후 아래 명령을 한 번 실행한다. 종료 코드가 0이고 `network-preflight.txt`의 `activeNonLoopback`과 `defaultRoutePresent`가 모두 거짓인지 확인한 뒤 실제 앱 검증을 시작한다. 이 파일을 후보 증거에 포함한다.

```sh
python3 -B desktop/office-runtime-evidence.py "$EVIDENCE/mac-network-preflight"
```

- [ ] Windows 임시 VM에서 방화벽 프로필의 차단 로깅을 켜고 외부 연결을 차단한다. 예를 들어 관리자 PowerShell에서 `Set-NetFirewallProfile -Profile Domain,Private,Public -LogBlocked True`를 실행하고 `Get-NetFirewallProfile | Select-Object Name,LogBlocked,LogFileName`으로 위치와 설정을 기록한다. 루프백 동작, 시험 시간대의 방화벽 로그·ETW·인터페이스와 라우트 증거를 함께 보관한다.
- [ ] 출력 경로를 실행마다 새로 지정한다. `--installed-from`은 설치 기록 JSON이다. 서명 설치본 검증에는 아래에서 설명하는 비공개 표식 파일을 `--audit-markers-file`에 지정한다.

```sh
python3 -B desktop/office-reacceptance.py \
  --executable "/Applications/pooka.app/Contents/MacOS/pooka" \
  --installer "$DMG" --installed-from "$MAC_INSTALL_RECORD" --audit-markers-file "$PRIVATE_MARKERS" \
  --source-commit "$COMMIT" --output "$EVIDENCE/mac-generated"
```

```powershell
py -3 -B desktop/office-reacceptance.py --executable $PookaExe --installer $NsisExe --installed-from $WinInstallRecord --audit-markers-file $PrivateMarkers --source-commit $Commit --output "$Evidence\windows-generated"
```

- [ ] `result.json`에서 `cases[].issues`, `overMask`, `caseVerdict`, `gateIssues`, 번들 신원과 `homeMarkerScan`을 확인한다. `mask-*`·`restore-*`와 실행 JSON을 같은 증거 폴더에 보관한다. 스크립트는 종료 전 임시 HOME 파일에서 시험 표식의 UTF-8/UTF-16 바이트, 텍스트와 ZIP을 검색한다. 계정·파일 구조 일반 감사와 별개인 합성 표식 관찰이다.
- [ ] **B1 런처 설정 재현.** `--no-env-inject --case user-fields.docx`로 새 프로필에서 실행한다. macOS 사이드카 모드는 번들 런처의 `ORT_DISABLE_TELEMETRY=1`을 재현한다. Seatbelt는 실제 사용자 `~/Library`의 읽기·쓰기와 지정 Mach 조회를 거부하고 IPv4 루프백 TCP를 허용한다. Electron 자체 샌드박스는 외부 Seatbelt와 중첩 시작에 실패했다. 기본 Electron 앱 실행 결과도 함께 보관한다.
- [ ] **macOS Python 가드 단독 검증.** 같은 DMG의 사이드카를 `--case user-fields.docx --sidecar-ort-env unset`과 `--case user-fields.docx --sidecar-ort-env 0`으로 각각 실행한다. 두 실행은 같은 Seatbelt 정책과 새 임시 HOME을 사용한다. `ortStorage.mode=python-guard`와 `application.runtime.ortDisablePassedToSidecar`의 `present`·`value`를 확인한다.
- [ ] 각 결과에서 `detectorExercised`가 참, `newCount`가 0, `bundle.onnxruntimeTestFiles`가 빈 배열인지 확인한다. NER 실행 근거는 NER 전용 인명이 가려지고 검사·복원된 건이다. `PII_MODE`는 Electron의 패키징된 시작 코드 선언 또는 사이드카 실행 설정을 기록한다. `ortStorage.mode=injected`는 하네스가 `ORT_DISABLE_TELEMETRY=1`을 추가한 경우다.
- [ ] `network-before.txt`·`network-after.txt`에는 인터페이스 식별자·활성 여부와 기본 라우트 유무만 저장된다. 기본 앱 모드는 두 시점 중 하나라도 활성 비루프백 인터페이스 또는 기본 라우트가 있으면 실패한다. macOS에서는 비링크로컬 주소가 있는 비루프백 인터페이스와 비링크로컬 게이트웨이가 있는 기본 라우트를 센다. 링크로컬 주소만 있는 시스템 `utun`은 제외되며 VPN `utun`에 비링크로컬 주소가 있으면 실패한다. macOS는 어댑터가 분리된 상태와 Electron 프로세스 트리의 시험 시간대 방화벽 차단 기록을 수집한다. Windows도 방화벽·ETW로 같은 시간대를 기록한다. 인계할 때는 주소를 뺀 건수와 차단 상태만 넣는다. [Windows IP 인터페이스](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-netipinterface) · [Windows 라우팅 테이블](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-netroute)
- [ ] Seatbelt의 비루프백 소켓 차단 범위는 하네스 Node와 번들 Python 사이드카 프로세스 트리다. Electron 메인·렌더러·Next.js, 다른 XPC 경로·루프백 프록시의 발신은 이 실행의 측정 범위 밖이다. 차단 이벤트나 실제 발신 시도 횟수는 002의 B1 증거에 별도로 첨부한다. 승인 발신·HTTPS 수신·확정본 보존도 같은 후보 해시에 연결한다.

## Excel 365·Word 365·한컴 재저장

- [ ] OS별 실제 편집기 제품명·빌드·채널을 기록한다. 임시 OS 사용자 폴더에서 Excel·Word·한컴의 사용자 이름과 이니셜을 합성값으로 바꾸고 자동 저장·클라우드 동기화를 끈다. LibreOffice와 Windows 한컴의 네이티브 재저장은 이번 범위 밖이다. Windows 설치본에서도 생성 HWPX의 사본 검사는 수행한다.
- [ ] 표본을 임시 폴더에 **먼저 복사**한다. 복사본을 열고 **다른 이름으로 저장**으로 별도 폴더에 같은 파일명을 저장한다. Excel·Word·한컴마다 한 건을 먼저 저장해 ZIP 부품과 복구 안내 유무를 확인한다. 편집기가 복구한 경우, 사라진 부품을 기록하고 해당 편집기의 같은 기능을 사용해 새 합성 입력을 준비한다.
- [ ] 생성본 표식의 사용자 위치를 대조한다. Office가 작성자나 제외 문자를 바꿨으면 매니페스트의 표식 값으로 되돌린 뒤 저장한다. 보이지 않는 문자는 아래 명령에서 파일명과 `markers`의 0부터 시작하는 순번을 골라 문자열 전체를 클립보드로 복사한다. 해당 편집기에서 원래 표식을 보존할 수 없으면 미실행 사유를 기록한다.

```sh
python3 -X utf8 -c 'import json,sys; m=json.load(open("test-fixtures/office-reacceptance/manifest.json", encoding="utf-8")); s=next(x for x in m["samples"] if x["file"]==sys.argv[1]); print(s["markers"][int(sys.argv[2])]["text"], end="")' user-fields.docx 0 | pbcopy
```

PowerShell에서는 같은 Python 코드에 `py -3 -X utf8`을 사용하고 출력은 `Set-Clipboard`에 전달한다.

- [ ] Word의 주석·회신·변경 이력과 선택 부품 `commentsExtended`, `commentsIds`, `commentsExtensible`, `people`, `customXml`의 ZIP 위치를 기록한다. Excel의 계산·인쇄 관련 부품과, 한컴의 미리보기·컨테이너·작성자 부품도 확인한다.
- [ ] 동일 명령에 `--resaved --inputs <재저장 폴더> --case <파일명>`을 붙인다. 같은 폴더의 여러 파일은 `--case`를 반복한다. 증거 출력 폴더를 새로 지정한다.

```sh
python3 -B desktop/office-reacceptance.py \
  --executable "/Applications/pooka.app/Contents/MacOS/pooka" \
  --installer "$DMG" --installed-from "$MAC_INSTALL_RECORD" --audit-markers-file "$PRIVATE_MARKERS" \
  --source-commit "$COMMIT" --output "$EVIDENCE/mac-excel-resaved" \
  --resaved --inputs "$EXCEL_RESAVED" --case user-fields.xlsx --case excel-365.xlsx \
  --case header-control.xlsx --case header-name-format.xlsx
```

```powershell
py -3 -B desktop/office-reacceptance.py --executable $PookaExe --installer $NsisExe --installed-from $WinInstallRecord --audit-markers-file $PrivateMarkers --source-commit $Commit --output "$Evidence\windows-excel-resaved" --resaved --inputs $ExcelResaved --case user-fields.xlsx --case excel-365.xlsx --case header-control.xlsx --case header-name-format.xlsx
```

- [ ] 재저장은 매니페스트의 `nativeExpected`를 사용한다. 예를 들어 거절 상세 전체가 `지원하지 않거나 검사할 수 없는 파일 구성이 있습니다. [xl/calcChain.xml]`이고 해당 부품만 원인으로 특정되면 `editor-limitation`이다. 파일과 `editorLimitations`, `unexpectedParts`, `unexpectedXmlConstructs`를 함께 확인한다. 현 후보처럼 상세가 일반 문구로 끝나면 귀속되지 않은 실패다. 기대 차단 분류는 P2 제품 후속 작업에서 `[경로]` 상세를 제공한 후보부터 적용할 수 있다. 알려진 기본 부품의 차단과 다른 거절 사유가 섞여도 실패다. 이런 부품을 포함한 파일에서 사본이 만들어지면 잔존·구조·복원을 검사하고 `editor-compatibility-observation`으로 기록한다.
- [ ] `status=incomplete`(종료 코드 2)는 기대 차단만 관찰했거나 NER 전용 인명 검증이 성립하지 않은 경우다. 가림·통과 판정은 지원 부품으로 구성된 입력에서 따로 확보한다. 코드 1은 실패, 0은 실행한 자동 기준 충족이다.
- [ ] 결과 사본·복원본을 동일 편집기에서 열어 복구 안내와 배치를 확인한다. Excel은 B4 수치·C4 수식·A1:C1 병합과 머리말·바닥말 정렬, Word는 문단·머리말·링크·주석·이력·각주·미주, 한컴은 공개 견적·페이지·머리말·표를 확인한다. `nativeSyntaxAnchorsToReview`의 선언은 재저장본과 결과의 실제 값을 대조한다.
- [ ] 각 앱의 채팅 입력창에서 **파일 보호**를 열고 대표 형식의 **가명 사본 만들기 → 저장 → 검사 → 복원 → 저장**을 직접 실행한다. 저장 경로와 차단 시 내보내기 여부, 기존 확정본·원본 SHA-256을 기록한다.
- [ ] 실행 전에 실명·계정 ID·이메일·홈 경로를 각각 한 줄씩 넣은 비공개 UTF-8 파일을 만든다. Word 속성에 자동 기록되는 이니셜은 `initials:AB`처럼 한 줄에 기록한다. 파일은 입력·인계 폴더 밖에 둔다. 자동 검증의 `operatorAudit`가 입력과 출력에서 표식·검사 오류를 찾으면 게이트가 실패한다. 편집기·서명·방화벽 로그를 더한 뒤 인계 직전에 최종 폴더를 다시 감사한다.

```sh
python3 -B desktop/office-evidence-audit.py --markers-file "$PRIVATE_MARKERS" "$RESAVED" "$EVIDENCE"
```

Windows에서는 같은 인수로 `py -3 -B desktop/office-evidence-audit.py`를 실행한다. 보고에는 찾은 표식의 줄 번호와 건수만 남긴다.

## 출시 노트용 지원 범위 초안

가명 사본은 앱이 검사할 수 있는 XLSX·DOCX·HWPX XML 구성에서 생성됩니다. 편집기에서 추가한 일부 부품은 사본 생성을 중단시킵니다. Excel 계산 체인 `calcChain`, 인쇄 설정, `absPath`가 포함된 `AlternateContent`, Word 확장 주석·사용자 목록과 사용자 XML, 한컴 미리보기 이미지·일부 미리보기 텍스트 인코딩·`container.rdf`가 이에 해당할 수 있습니다. 한컴 작성자·마지막 저장자와 미리보기 텍스트, Word 문서 속성의 회사·관리자는 사본에서 제거되며 복원해도 되살아나지 않습니다. 실제 지원 범위는 출시 후보에서 편집기 빌드별로 확인합니다.

## 결과 기록 양식

| 태그·전체 커밋 | OS·빌드 | 설치본·실행 파일·매니페스트 SHA-256·서명 | 편집기·빌드·채널 | 인수자·시각 | 증거 |
| --- | --- | --- | --- | --- | --- |
|  |  |  |  |  |  |

| 파일·생성/재저장 | 생성 SHA → 입력 SHA → 종료 SHA | 기대·관찰·판정 | 사본·복원 SHA, 원문·부분 잔존 | 부품·차단 사유·과가림 | 편집기 열기·구조·복구·미실행 사유 |
| --- | --- | --- | --- | --- | --- |
|  |  |  |  |  |  |

| 후보 | B1 주입·비주입/파일·레지스트리·ETW·네트워크 | 인계 전 실명·계정·경로 감사 | 원본·확정본, NER 및 HTTPS | 001 전달 근거 |
| --- | --- | --- | --- | --- |
|  |  |  |  |  |

## 비서명 arm64 개발 실행

macOS 26.5.2 (25F84)의 B1 전 개발 앱 `afee4de1792576c819685d140a1f9b25b75d7b01`에서 생성 표본 31건을 검사했다. 기준 충족 24건, 과가림 5건, 지정 구조 실패 1건, 관찰 1건이었다. 입력 SHA-256을 모두 보존했고, 사본에서 전체·부분 표식 0건, 복원 후 논리 텍스트·속성 차이 0건이었다. HWPX 5건은 공개 수치 `15000`을 추가로 가렸다가 복원했다. `header-control.xlsx`는 사본에서 가운데 정렬 코드 `&C`가 가려졌고 복원 후 돌아왔다. `header-name-format.xlsx`는 인명 두 구간이 가려져 전체·부분 잔존이 0건이었고, 굵게 코드 `&B`의 `B`도 치환에 흡수됐다. 두 서식 손실은 머리말·바닥말 제어 코드를 다루는 P1 제품 후속 범위에 남아 있다.

기본 Electron과 Seatbelt 백엔드 모두 주입 모드에서 ORT 저장소 0건이었다. 동일 번들의 Seatbelt 백엔드를 비주입으로 실행하자 임시 HOME에 저장소 1개가 생겼고 `deviceid`와 `ProcessInfo`를 확인했다. 세 실행의 임시 HOME 감사에서 문서 표식은 0건이었다. 개발 번들의 ORT 테스트 파일 2개와 비주입 양성 대조는 자동 판정에서 실패로 남는다. 서명 후보, Windows, 실제 편집기 재저장 판정은 실기기 절차에 남아 있다.

기본 앱 실행은 활성 비루프백 인터페이스와 기본 라우트를 기록해 네트워크 게이트에서도 실패했다. 합성 재저장 모드에서 `xl/calcChain.xml`만 넣은 통합문서는 API가 일반 문구를 반환해 귀속되지 않은 차단으로 실패했다. `xl/calcChain.xml`에 그림 부품을 추가한 입력은 두 번째 원인도 기록했고 실패했다. 하네스 13건이 통과했으며 정확한 경로가 있는 거절의 중립 분류, 다른 원인이 섞인 차단, 관찰 표식 잔존을 포함했다. 앞선 고정 NER 파일 보호 회귀 82건과 데스크톱 테스트 27건이 통과했고 Windows 전용 CIM 1건이 건너뛰었다.

로컬 JSON은 `.e2e-evidence/office-reacceptance/` 아래 `round3-electron-injected/result.json`, `round3-inject-final/result.json`, `round3-no-inject-final/result.json`, `round3-native-control/result.json`에 있다. 이전 실행의 네트워크 스냅샷에도 같은 주소 제거 형식을 적용했다.

macOS 네트워크 보정 후 하네스 14건이 통과했다. 합성 오프라인·시스템 `utun` 표본은 통과했고 Wi-Fi, 비링크로컬 주소를 가진 VPN 터널, IPv6 전용 연결, 비링크로컬 기본 게이트웨이 표본은 실패했다. 연결된 개발 Mac의 읽기 전용 선행 점검도 실패했다. 로그는 `.e2e-evidence/office-reacceptance/final-connected-preflight/network-preflight.txt`에 있다. 실제 오프라인 스냅샷은 인수용 Mac의 선행 단계에서 수집한다. 종료 오류가 났던 `round3-sidecar-injected`와 `round3-sidecar-no-inject` 중간 실행은 증거에서 제거했고 정상 종료한 최종 대조를 보관했다.

## B1 반영 arm64 DMG

macOS 26.5.2 (25F84)에서 `b9fd786a1070e9f197f443d71c218444a9cef529`의 arm64 DMG를 배포 서명과 공증 없이 한 번 빌드했다. DMG 검증 후 읽기 전용으로 마운트했고 임시 위치로 복사한 앱의 실행 파일, `app.asar`, 출시 매니페스트, 사이드카 및 NER 파일의 SHA-256을 마운트본과 대조했다. 번들에는 CPython 3.12.12, ONNX Runtime 1.32.0, VeilKit 0.1.0과 고정 CPU NER이 들어 있다.

| 빌드 산출물 | SHA-256 |
| --- | --- |
| `pooka-0.1.0-arm64.dmg` | `e06dfa49863a711463465fcd555379241d2be989c8b0b84b4ed3d85264da0710` |
| `Contents/MacOS/pooka` | `2d8c7df55d1cd0273761fee695e242689efa7c23fb753bed88e998a0a665ac90` |
| `Contents/Resources/app.asar` | `bde087c47149d94656bc1c579155b8a41b303280730a2cd51933b6d44580b41c` |
| `runtime/desktop-release.json` | `b9a2d508c0629564134beecce6a7c91d2b763a7fc5e4663e95fb8bfc7c001172` |

| 실행 | 사이드카에 전달한 값 | ORT 저장소 | 결과 |
| --- | --- | ---: | --- |
| B1 전 `afee4de`, Seatbelt, DOCX 1개 | 없음 | 1 | 임시 HOME에서 `deviceid`와 DB의 `ProcessInfo` 확인 |
| 런처 설정 재현, DOCX 1개 | `1` | 0 | NER 전용 인명 왕복, 하네스 종료 코드 0 |
| 런처 설정 재현, 31개 | `1` | 0 | 충족 24, 과가림 5, `&C` 실패 1, 관찰 1 |
| 런처 설정 재현과 하네스 추가 주입, 31개 | `1` | 0 | 충족 24, 과가림 5, `&C` 실패 1, 관찰 1 |
| Python 가드 단독, DOCX 1개 | 없음 | 0 | NER 전용 인명 왕복, 하네스 종료 코드 0 |
| Python 가드 단독, DOCX 1개 | `0` | 0 | NER 전용 인명 왕복, 하네스 종료 코드 0 |

B1 전 양성 대조는 `7addf18`에 기록한 `round3-no-inject-final/result.json`을 인용했다. 해당 JSON의 SHA-256은 `6879052b4abbbf4dba1b8c8967dbea58e286e1b15f4644aa5ae66ba301441099`다. B1 후보의 다섯 실행은 모두 고정 NER 전용 인명을 가리고 검사·복원했다. `deviceid`, `ProcessInfo`, 번들 ORT 벤치마크 파일과 임시 HOME의 시험 표식은 각각 0건이었다.

하네스는 실제 사용자 `~/Library` 읽기·쓰기와 지정 Mach 조회를 차단하고 사이드카에 IPv4 루프백 TCP만 허용했다. 기존 `not-injected`와 `injected` 결과는 모두 런처 설정 `1`을 전달한 실행이다. 후속 Python 가드 시험에서는 같은 복사본을 사용해 자식 프로세스에 실제로 넘긴 환경을 `ortDisablePassedToSidecar`에 기록했다. 두 JSON 모두 재현한 런처 리터럴은 `1`이고 실제 전달값은 각각 키 없음과 `0`이다.

보조 import 프로브는 변수 없이 번들 Python의 사이드카 초기화와 NER 직접 로드를 확인했다. 제품 코드가 import 전에 값을 `1`로 설정했고, 네트워크 전체를 차단한 Seatbelt에서 실제 `~/Library` 열기와 루프백 접속이 거부됐으며 저장소는 0건이었다.

환경 변수 제거 조건의 첫 실행은 DOCX 왕복과 저장소 0건을 관찰한 뒤 하네스의 5초 종료 기한을 넘겨 `SIGKILL`로 실패했다. 하네스의 종료 대기를 15초로 조정한 후 두 조건을 다시 실행해 정상 종료를 확인했다. 첫 결과는 `python-guard-unset-first-attempt/result.json`에 보관했다.

31개 표본의 파일별 판정·변경 건수·검사/복원 결과·원본 해시는 앞선 `round3-electron-injected/result.json`과 일치했다. HWPX 5건의 공개 수치 `15000` 과가림과 XLSX `header-control.xlsx`의 `&C` 손실도 재현됐다. 관찰 건의 `&B` 치환과 구조 실패 건에도 과가림 표지가 있어 전체 표지 수는 7건이다. `&C` 손실로 두 31개 실행의 종료 코드는 1이었다. 원본 해시 변경, 사본 전체·부분 표식, 복원 논리 텍스트·속성 차이는 각각 0건이었다.

`33b3adc`에서 B1 병합으로 충돌한 `ner.py`의 3항목 반환 계약과 탐지를 보존하고 ONNX Runtime import 직전에 환경 변수를 강제했다. `test_protected_runtime.py`에서는 가용성 확인에 `find_spec`를 사용하고 기존 CPU NER 픽스처에서 B1 시험을 실행했다. `protected-runtime.md`에는 제외 문자 검사와 B1 정책을 함께 기록했다. Office의 프로필 사전 확인과 본문·정규화 검사는 같은 `ner._load`를 거친다. OCR 부모는 자식에 `1`을 넘기고 OCR 작업자도 import 전에 같은 값을 강제한다. Python 사이드카, Electron의 `startSidecar`, WebKit의 `startAPI`에서도 값을 강제한다.

소스의 `.mjs`와 번들 `Resources/runtime` 전체를 포함한 감사에서 `site-packages/onnxruntime` 내부 import와 네이티브 라이브러리·Python 바인딩을 확인했다. 번들 `pydantic_ai_harness`의 ONNX Runtime 참조는 `find_spec` 가용성 확인이고, kordoc의 선택적 `onnxruntime-node` import는 설치한 Node 패키지에서 해당 모듈이 빠져 있어 로드되지 않는다. `b9fd786` 병합에는 Office의 번들 검사가 도입됐다. 이 검사는 B1이 이미 제외한 콘솔 스크립트와 같은 벤치마크 기능의 `onnxruntime/tools/onnxruntime_test.py`도 검사하므로 해당 모듈 제거를 그 병합에 포함했다. 병합 커밋의 메시지에 사유가 기록돼 있다.

백엔드 전체 1,393건 통과·36건 건너뜀, 관련 백엔드 회귀 334건 통과·2건 건너뜀, B1·CPU NER 선택 시험 15건 통과, Office 하네스 14건 통과, 데스크톱 29건 통과·Windows 전용 1건 건너뜀이다. B1 선택 시험은 임시 HOME·네트워크 금지 Seatbelt의 NER와 OCR을 각각 포함한다. 기존 OCR+NER 결합 시험(`test_document_workflow.py:952`)은 `DOCUMENT_NER_MANIFEST`의 설정이 필요하다. 이 실행에서는 파일 보호 픽스처용 `POOKA_PINNED_NER_TEST_MANIFEST`만 설정해 결합 시험을 건너뛰었다. 이번 DMG는 `korean-ner` 프로필로 빌드했다. 기본 Electron 앱의 오프라인 실행, 배포 서명·공증, Windows 및 실제 편집기 인수는 남아 있다.

로컬 증거는 `.e2e-evidence/b1-packaged/`에 있다. 원본 JSON은 `no-inject-docx/`, `no-inject-all/`, `inject-all/`, `python-guard-unset/`, `python-guard-0/`의 `result.json`이다. `comparison.json`은 다섯 실행과 기존 양성 대조를 대조한다. 같은 폴더에 `commands.md`, `artifact-sha256.json`, `installation.json`, `import-audit.txt`와 `direct-bundled-ner.json`을 보관했다. `merge-resolution.diff`는 `git show --remerge-diff --format=fuller 33b3adc`의 출력이다.

## Windows x64 개발 실행

2026-12-04 Windows 11 Pro 26200 x64에서 `af62fe9`의 서명하지 않은 `desktop/dist/win-unpacked`를 검사했다. 사이드카에는 `140ad27`의 NER 네이티브 라이브러리 사전 로드를 적용했다. 출시 매니페스트의 소스 커밋은 `af62fe9`로 남아 있다. 생성 표본 31건 중 기준 충족 25건, 과가림 5건, 관찰 1건이었고 실패한 사례는 없었다. 과가림 5건은 HWPX의 공개 수치 `15000`이다. 고정 한국어 NER이 4~5자리 숫자를 우편번호로 분류해 가렸고 복원 후 돌아왔다. 사본의 전체·부분 표식, 사양상 제거 항목을 뺀 복원 논리 텍스트·속성 차이, 기대와 다른 `removedParts`는 각각 0건이었다. ORT 저장소 0건, NER 전용 인명 왕복 4건, 임시 HOME 시험 표식 0건이었다. 연결된 PC에서 실행해 네트워크 게이트는 실패했다.

사전 로드가 없는 `af62fe9` 사이드카로 실행하면 첫 NER 요청이 멈춰 31건 모두 요청 제한 시간 25초를 넘겼다. 다른 실행 한 번은 앱 종료 직후 임시 HOME의 `AppData\Local\Microsoft\Windows\INetCache\Content.IE5`를 검사하다 접근 거부로 중단돼 사례 결과를 남기지 못했다. 같은 조건의 다른 실행에서는 재현되지 않았다. 로컬 증거는 검증 PC의 `%LOCALAPPDATA%\pooka-e2e\20261203\evidence\office-generated-removed-3\result.json`에 있다.

## Windows x64 설치본 실행

2026-12-04 Windows 11 Pro 26200 x64에서 `42d1a3ed9e5ea522a53a37e883ef7ca281f0f443`으로 만든 서명하지 않은 NSIS 설치본을 검사했다. 설치본은 개발 사용자 계정의 새 경로에 `/S /D=`로 설치했고 종료 코드는 0이었다. 설치본·실행 파일·매니페스트 SHA-256은 `26609ade79b60a0befb5d88f6561d0a287aa15219d81cdc8b29f8a2d675036b5`, `08b274b040214f7c3bb3dbcd5245d31c722b328512bce42361a74a48fb8cf60d`, `0fe160eaf424d281c97127772c2eb7d3b6e94970d1ffa41bf8dd8559145c365c`이다. Authenticode 서명은 없다. 설치 기록 JSON과 설치 PowerShell 기록이 하네스의 설치본 연결 검사를 통과했다.

생성 표본 31건은 기준 충족 25건, 과가림 5건, 관찰 1건으로 개발 실행과 같았다. 과가림 5건은 HWPX 공개 수치 `15000`이고 관찰 1건은 `header-name-format.xlsx`의 인명 두 구간 치환이다. 사본의 전체·부분 표식, 사양상 제거 항목을 뺀 복원 논리 차이와 기대와 다른 `removedParts`는 각각 0건이었다. 주입 모드에서 ORT 저장소 0건, NER 전용 인명 왕복 4건, `bundle.onnxruntimeTestFiles` 빈 배열, 임시 HOME 시험 표식 0건이었다. B1 비주입 `user-fields.docx`도 기준을 충족했고 ORT 저장소 0건, NER 왕복 1건이었다. 패키징된 시작 코드의 `PII_MODE` 선언은 `rules`였다.

두 실행 모두 게이트에서 실패했다. 연결된 PC여서 네트워크 게이트가 실패했다. 비공개 표식 감사는 사용자 이름과 홈 경로를 찾았는데, 하네스 `result.json`에 기록된 설치본·실행 파일 경로였다. 가명 사본·복원본과 다른 증거 파일에서는 표식이 나오지 않았다. 임시 OS 사용자 또는 VM에 설치하면 해당 경로가 운영자 홈 밖에 있게 된다. 서명 후보, 오프라인 임시 VM과 방화벽·ETW 기록, Word·Excel 재저장은 이 PC에서 수행하지 않았다. 이 PC에는 Microsoft Office가 설치돼 있지 않다. 로컬 증거는 검증 PC의 `%LOCALAPPDATA%\pooka-e2e\20261204-accept\evidence\`에 있다.
