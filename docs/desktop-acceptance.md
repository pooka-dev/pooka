# 데스크톱 안정판 기기 인수

같은 안정판 태그의 최종 Mac DMG와 Windows NSIS EXE를 각각 인수한다. 후보 파일을 비공개 작업 폴더에 모으고 각 단계의 통과·실패·미실행, 실행 시각, 근거 파일 이름을 기록한다. 파일 바이트가 바뀌면 새 해시의 설치본으로 해당 기기 인수를 다시 한다. [릴리스 절차](desktop-release.md)

## 준비와 자동 검증

- 저장소에서 `npm --prefix desktop test`를 실행하면 데스크톱 단위 시험과 001·002 인수 판정기의 합성 시험을 함께 검사한다. Python 시험은 uv가 기기에 설치된 Python 3.11 이상을 오프라인으로 실행한다.
- 태그의 전체 커밋은 `git rev-parse "<태그>^{commit}"`으로 확인한다. 설치본 파일명은 `pooka-<버전>-macos-arm64.dmg`와 `pooka-<버전>-windows-x64.exe`를 사용한다.
- OS와 빌드를 기록한다. Mac은 `sw_vers`, Windows는 PowerShell에서 `Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' | Select-Object DisplayVersion, CurrentBuild, UBR`을 쓴다. 인수 기록의 `osBuild`에는 Windows 업데이트 리비전까지 포함한다.
- 설치 전 파일 SHA-256을 기록한다. 다음 명령의 경로를 실제 절대 경로로 바꾼다. 검증 호스트에는 Git, Python 3.11 이상, Node 24와 `npm ci --prefix frontend`로 설치한 Playwright가 필요하다. Windows에서 Python을 `py -3`으로 부를 수 있다.

```sh
python3 desktop/acceptance-evidence.py sha256 "<최종 설치 파일>"
python3 desktop/acceptance-evidence.py fixtures "<새 합성 입력 폴더>" "<OfficeCLI 실행 파일>"
```

설치 파일의 OfficeCLI를 사용하거나 저장소에서 `make officecli`로 고정 버전을 준비한다. 설치 파일, 원본 합성 입력, 앱에서 내보낸 사본과 증거는 각기 다른 폴더에 둔다. 주소에는 예약된 `example.test` 도메인을 사용한다.

설치가 끝나면 설치 경로를 지정해 아래 항목을 실행하고 출력을 보관한다. Mac의 실행 파일은 `<앱>/Contents/MacOS/pooka`, 매니페스트는 `<앱>/Contents/Resources/runtime/desktop-release.json`에 있다. Windows는 `<설치 폴더>/pooka.exe`와 `<설치 폴더>/resources/runtime/desktop-release.json`을 쓴다. 앱은 자동 스모크의 합성 앱 프로필에서도 OS 사용자의 설치 CLI와 로그인 상태를 진단할 수 있다. 실제 CLI 로그인이나 모델 키가 없는 인수 전용 OS 사용자 또는 VM에서 실행하고 동일 기기의 수동 결과도 함께 보관한다.

```sh
python3 desktop/acceptance-evidence.py identity "<매니페스트>" --tag "<태그>"
npm test --prefix desktop
node --test .github/scripts/publish-desktop-release.test.mjs
POOKA_SMOKE_EXECUTABLE="<설치한 실행 파일>" npm --prefix desktop run test:smoke
npm --prefix desktop run test:checklist -- "<설치한 실행 파일>" "<증거 폴더>"
```

Windows PowerShell에서는 `$env:POOKA_SMOKE_EXECUTABLE = '<설치한 실행 파일>'`을 설정한 뒤 `npm --prefix desktop run test:smoke`를 실행한다. `identity --tag`는 로컬 안정판 태그의 버전, 전체 커밋, 고정한 VeilKit 버전을 설치된 JSON과 대조한다. 개발 빌드는 `--ref <소스 커밋>`으로 확인할 수 있다. 체크리스트 스모크의 `result.json`과 스크린샷은 예약의 게시·재시작 보조 증거로 보관한다.

## Manual tasks · 두 OS

| 항목 | 조작 및 통과 기준 | 기록 |
| --- | --- | --- |
| 서명 확인 | Mac에서 기존 서명 절차의 Developer ID 팀, 앱의 재귀 검증, arm64, 공증 `Accepted` 및 DMG 스테이플 검증을 확인한다. Windows에서 `Get-AuthenticodeSignature`가 `Valid`이고 `SignerCertificate.GetCertHashString([Security.Cryptography.HashAlgorithmName]::SHA256)`이 지정 지문과 일치하는지 확인한다. | 서명 검증 로그. [검증 명령](../.github/workflows/publish-desktop.yml) |
| 클린 설치와 오프라인 첫 실행 | 설치 파일을 미리 내려받고 깨끗한 OS 사용자 또는 VM으로 전환한다. Wi-Fi와 유선 연결을 끊은 뒤 DMG에서 Applications로 복사하거나 Windows NSIS로 설치한다. 정상 OS 실행 경로로 열어 로컬 방을 만든다. | 설치 파일 해시, OS 빌드, 네트워크 단절 상태, 첫 실행 결과. |
| XLSX 편집·확정·재열기 | 오프라인에서 `master.xlsx`를 방에 업로드한다. `Sheet1!A4`를 `가상거래처-수정`, `B4`를 숫자 `15000`으로 바꾼다. 초안 저장·검토에서 두 셀의 변경과 **사용자 직접 수정**을 확인한다. 한 번 확정한 뒤 같은 방에서 확정본을 열고 두 값 및 `C4` 수식 `B4*1.1`을 확인한다. 앱을 종료하고 다시 열어 방·확정본·두 값을 다시 확인한다. | 같은 방·버전과 두 셀 변경, 수락 횟수, 재열기 화면, 원본 해시 대조 결과. |
| 업그레이드 | 이전 설치본에서 합성 작업방, 원본과 확정본을 준비한다. 버전·방·파일 해시를 기록하고 앱을 종료한다. 같은 OS 사용자로 후보를 기존 위치에 설치한다. 다시 열어 같은 방과 확정본을 확인하고 한 번 더 종료·재실행한다. | 이전·후보 버전, 인수 파일 해시, 재열기 결과와 확정본 해시. |
| 복구 | 앱 종료 후 보관한 합성 데이터 프로필 전체를 복구용 OS 프로필 또는 VM으로 복원한다. 저장 경로를 확인하고 실행해 같은 방·확정본을 열고 문서를 다시 받는다. | 백업·복구 방법, 사용 버전과 복구 전후 파일 해시. [프로필 저장 위치](specs/desktop-runtime.md#저장과-통신) |

초기 XLSX의 SHA-256을 업로드 전에 기록한다. 확정·재열기 뒤에는 로컬 입력 파일과 앱의 **원본 다운로드**로 받은 파일 양쪽을 각각 비교한다. 업그레이드·복구에서 내보낸 기존 확정본도 업그레이드 전 같은 확정 버전의 해시와 비교한다.

```sh
python3 desktop/acceptance-evidence.py sha256 "<합성 입력>/master.xlsx"
python3 desktop/acceptance-evidence.py unchanged "<업로드 전 SHA-256>" "<합성 입력>/master.xlsx"
python3 desktop/acceptance-evidence.py unchanged "<업로드 전 SHA-256>" "<원본 다운로드>.xlsx"
python3 desktop/acceptance-evidence.py edited-workbook "<확정본 다운로드>.xlsx" "<OfficeCLI 실행 파일>"
```

## Manual tasks · Mac 출시 범위

### 형식별 보호와 복원

같은 방의 채팅 입력창에서 **파일 보호**를 열고 각 형식의 합성 입력을 개별 등록한다. 가명 사본을 저장하고 원문 표식이 사라졌는지 확인한다. 같은 방에서 이 사본을 선택해 **원래 값 복원** 후 새 파일을 저장한다. 문서가 정상적으로 열리고 표식과 주변 내용이 돌아왔는지 확인한다. XLSX의 수식과 병합, HWPX의 표, DOCX의 텍스트와 배치를 함께 기록한다. TXT·Markdown·CSV는 원본과 복원본의 해시도 대조한다. [파일 보호 범위](specs/protected-runtime.md#파일-가명-사본과-복원)

| 형식 | 원본 | 본문 표식 |
| --- | --- | --- |
| TXT | `body.txt` | `acceptance-body@example.test` |
| Markdown | `body.md` | `acceptance-body@example.test` |
| CSV | `body.csv` | `acceptance-body@example.test` |
| DOCX | `body.docx` | `acceptance-body@example.test` |
| XLSX | `body.xlsx` | `acceptance-body@example.test` |
| HWPX | `notice.hwpx` | `010-0000-0000` |

아래 명령을 형식별로 반복한다. 파일이 비어 있거나 앱이 정상 사본을 거절하면 형식별 왕복 항목에 실패 사유를 남긴다.

```sh
python3 desktop/acceptance-evidence.py marker present "<본문 표식>" "<원본>"
python3 desktop/acceptance-evidence.py marker absent "<본문 표식>" "<생성한 가명 사본>"
python3 desktop/acceptance-evidence.py marker present "<본문 표식>" "<복원한 파일>"
```

### 메타데이터의 합성 표식

다음 입력을 각각 같은 방에서 가명 처리한다. 먼저 `marker present`에 `--part`를 붙여 원본에서 지정한 메타데이터 항목의 표식을 찾는다. 사본이 생기면 `marker absent`로 ZIP의 모든 항목을 확인한다. 앱이 사본 생성을 명시적으로 거절하면 오류 사유와 사본을 내보내지 않았음을 기록한다. 거절 결과는 위 형식별 정상 왕복과 별도로 판정한다.

| 원본 | 표식 | `--part`에 줄 ZIP 항목 |
| --- | --- | --- |
| `author.hwpx` | `acceptance-hwpx-author@example.test` | `Contents/content.hpf` |
| `author.docx` | `acceptance-docx-author@example.test` | `docProps/core.xml` |
| `note.xlsx` | `acceptance-xlsx-note@example.test` | `xl/comments1.xml` |

```sh
python3 desktop/acceptance-evidence.py marker present acceptance-docx-author@example.test "<합성 입력>/author.docx" --part docProps/core.xml
python3 desktop/acceptance-evidence.py marker absent acceptance-docx-author@example.test "<생성한 가명 사본>.docx"
```

사본 검사는 압축을 푼 항목, ZIP 로컬 헤더와 삽입된 ZIP의 내부 항목까지 확인한다. 바깥 Office 파일에서 두 단계까지 열며, 각 ZIP은 최대 16 MiB, 전체 계층에서 읽는 항목은 합계 4,096개·압축 해제 후 64 MiB까지다. 중첩 ZIP 자체와 내부 항목은 모두 이 합계에 포함된다. 표식이 남거나 ZIP을 읽을 수 없거나 한도에 걸리면 명령이 실패한다. ZIP 압축 방식은 저장(stored)과 Deflate를 지원한다. 결과, 종료 코드와 사본 해시를 함께 보관한다.

### Word 산출물과 예약

- [ ] `notice.hwp`와 `notice.hwpx`를 개별 작업의 근거로 첨부한다. 각각의 공지에서 `가상거래처`와 견적액 `15000`을 담은 DOCX를 생성한다. 카드에서 미리보기를 열고 다운로드한 DOCX를 다시 열어 같은 값과 출처를 확인한다. 가명처리한 근거를 인용하는 DOCX도 별도로 한 건 확인한다. 실제 실행기의 계정 또는 모델이 필요하면 준비 가능한 경로와 결과를 기록한다.
- [ ] `master.xlsx`의 앞선 확정 버전을 만든다. 업무 기준일을 실행일 `D`로 잡고 같은 합성 출처의 `가상거래처` 견적액 공지를 준비한다. 구개정은 `D-7`부터 `D-1`까지 `14000`, 신개정은 `D`부터 `D+7`까지 `15000`, 미래 개정은 `D+8`부터 `16000`을 적용한다. 동일 방에서 공지 선택 예약을 등록해 실행한다. 신개정이 자동으로 선택되고 직전 확정본을 기준으로 요약·근거·비교를 보여야 한다. 수락 후 다시 같은 회차 조건을 재현해 유효한 무변경은 수락 0회인지 확인한다. 회차 ID·기준일·개정·전후 버전·수락 횟수를 남긴다.
- [ ] `D`부터 효력이 시작되는 `17000` 공지를 추가해 신개정과 효력 범위가 겹치게 하고 다시 실행한다. 공지 확인 요청이 나오고 사용자 확인 전에는 확정본이 유지되는지 확인한다. 근거·개정을 바꿔 승인 직전에도 검증하는지 확인한다. 자동 선택이나 확인 동작이 후보에서 제공되지 않으면 해당 항목을 실패로 기록한다.
- [ ] 이전 설치본에 미리 만든 고정값 XLSX 예약을 업그레이드 후에도 원래 방에서 연다. 고정값·기준·예약 종류가 그대로 유지되는지 확인하고 회차를 실행한다. 유효 공지 유형으로 전환한 경우에는 사용자의 명시적 전환 동작을 기록한다. [Mac 출시 결정](adr/0011-mac-release-scope.md)

## 인수 JSON과 인계

각 후보 디렉터리에 `macos-acceptance.json`, `windows-acceptance.json`을 둔다. 다음 예시는 인수 전 템플릿이다. 값과 `checks`의 경로는 실제 기록으로 바꾼다. `macReleaseScope`는 Mac 기록에만 필요하다. 통과한 항목의 필드만 `true`로 바꾸고 `checks`에는 세부 결과와 증거 경로를 남긴다.

```json
{
  "version": "<v 없는 버전>",
  "commit": "<태그의 전체 커밋>",
  "platform": "macos",
  "asset": "pooka-<버전>-macos-arm64.dmg",
  "sha256": "<검증한 최종 파일의 소문자 SHA-256>",
  "osBuild": "<OS 빌드>",
  "offlineInstall": false,
  "update": false,
  "recovery": false,
  "documentRoundTrip": false,
  "macReleaseScope": false,
  "checks": {
    "offlineInstall": { "status": "pending", "evidence": [] }
  }
}
```

- [ ] 양쪽 설치 경로를 같은 Syft 버전으로 스캔해 `macos-sbom.json`과 `windows-sbom.json`을 생성한다. 태그의 `THIRD_PARTY_NOTICES.md`와 함께 후보 폴더에 둔다. [SBOM 명령과 첨부 규칙](desktop-release.md#attachments)
- [ ] 태그를 체크아웃한 저장소 루트에서 `node .github/scripts/verify-desktop-release.mjs <태그> <후보 폴더>`를 실행한다. 설치 경로도 검증하려면 양쪽 장비에서 플랫폼(`macos` 또는 `windows`)과 매니페스트 경로를 추가 인자로 준다. 양쪽 출력 해시를 원본 인수 기록에 대조하고 독립 리뷰로 확인한다.
- [ ] 공개 전에 랜딩 담당자에게 태그, 플랫폼별 고정 다운로드 URL, `releases/download/<태그>/SHA256SUMS` 위치와 확인 절차를 공유한다. 공개 직후 릴리스 담당자가 GitHub 비로그인 환경에서 두 고정 URL을 열고 같은 태그의 체크섬과 받은 파일을 비교한다. 첫 공개에서는 이전 공개 태그의 다운로드 항목을 해당 없음으로 기록한다. [고정 주소와 공개 후 검증](desktop-release.md#public-download-links)
- [ ] 트레이 업데이트 메뉴가 있는 이전 안정판이 있으면 **업데이트 확인 → 다운로드 → 설치 → 기존 방·확정본 재열기**를 확인한다. 이전 버전에 메뉴가 없으면 위 수동 업그레이드를 기록한다. 두 OS의 새 앱에서 최신 상태 및 오프라인 오류를 각각 확인한다. [업데이트 절차](desktop-release.md#check-public-installation-and-upgrade)
