# Office 반복 원문 검증 후보

로컬 `na-qualification`에서 문맥 의존 이름의 DOCX·HWPX·XLSX 회귀 세 건이 통과했습니다. 공개 자료군의 발급률은 Word 8/10에서 7/10, 한컴 8/10에서 5/10, Excel 16/32에서 14/32로 달라졌습니다. 발급한 한컴 사본의 금고 원문 바이트 일치는 0건이었습니다. Word와 Excel에서는 일치가 남았습니다. [제품 사양](../specs/protected-runtime.md#office-반복-원문-검증-후보)

## 입력과 환경

- 기준은 POOKA `b2702af`와 안정판 VeilKit `7b319f1` wheel입니다. 후보는 POOKA `8def33a`와 VeilKit `8dd79a7` wheel입니다. 두 wheel의 버전 표기는 모두 `0.1.0`입니다. 후보는 Git 커밋과 빌드한 wheel의 SHA-256으로 구분했습니다. [후보 잠금 파일](../../desktop/veilkit-na-qualification-lock.json)
- macOS arm64의 Python 3.12.7, 임시 HOME, `ORT_DISABLE_TELEMETRY=1`, Seatbelt `deny network*`를 사용했습니다. 양쪽 모두 스테이징한 VeilKit 정형 탐지기를 사용했습니다. NER manifest의 SHA-256은 `61b55b92854ab1742bb3770ba47caf073ec20db1e2177020d09e9c809544a2c0`입니다.
- 공개 DOCX·HWPX 20개, umya 3.1.1 XLSX 32개와 별도 기술 대조 1개의 입력 SHA-256을 대조했습니다. 테스트는 원본을 읽고 가명 사본·복원본을 메모리에서 검사했습니다. [Word·한컴 입력 해시](word-hwpx-corpus.json) · [Excel 입력 해시](xlsx-editor-parts-umya.md)

## 발급과 처리 시간

가린 토큰 자체를 제외하고 ZIP 항목 이름과 메타데이터, 압축 해제한 부품에서 금고 원문의 UTF-8 및 UTF-16 LE·BE 부분문자열을 찾았습니다. 표의 일치 수는 파일·인코딩별로 일치한 서로 다른 금고 값의 합계입니다. 시간은 한 차례 측정의 `mask` 중앙값이며, 발급 후 별도로 수행한 검증과 복원은 제외합니다. 시간 비교에는 양쪽에서 발급한 동일 파일만 사용했습니다.

| 형식 | 기준 → 후보 발급 | 한 건 이상 일치한 발급본 | 원문 바이트 일치 수 | 공통 발급본의 처리 시간 |
| --- | ---: | ---: | ---: | ---: |
| DOCX | 8/10 → 7/10 | 6/8 → 3/7 | 13 → 7 | 173 → 186 ms |
| HWPX | 8/10 → 5/10 | 6/8 → 0/5 | 70 → 0 | 255 → 244 ms |
| XLSX | 16/32 → 14/32 | 4/16 → 2/14 | 20 → 2 | 77 → 107 ms |

- 후보에서 처음 차단된 Word 파일은 `DiffFirstPageHeadFoot.docx`의 바닥글 스타일 속성입니다. 한컴에서는 `para-001.hwpx`의 문단과 `landscape-001.hwpx`, `table-text.hwpx`의 버전 속성에서 잔류 검사로 세 건을 추가 차단했습니다.
- Excel의 `issue_181.xlsx`와 `issue_206.xlsx`는 이미 보호한 값이 안전하게 바꿀 수 없는 검사 위치에서 다시 확인돼 거절됐습니다. 새 발급은 없었습니다. 별도 `issue_200.xlsx`의 빈 탐지기 구조 대조는 양쪽 모두 발급됐습니다.
- Word의 일치는 `ComplexNumberedLists.docx` 3개, `NoHeadFoot.docx` 1개, `Numbering.docx` 3개였습니다. XML 구조 문자열, 긴 단어 안의 짧은 값, 분할 런에 저장한 조각에서도 문자 그대로의 부분 일치가 잡혔습니다. 이 수치는 사본별로 수집한 원문을 VeilKit 문법과 논리 텍스트에 대조한 결과와 다릅니다.
- 후보 발급본 12개에 각각 추가한 합성 이름과 전화번호는 기준 발급본 16개와 마찬가지로 세 인코딩에서 전체·부분 표식 일치가 0건이었고, 같은 방에서 복원했습니다. 이 표식과 문맥 의존 이름 회귀에는 서로 다른 입력을 사용했습니다.

## 합성·환경 회귀

- Office 후보 검증 9건 통과에 문맥 의존 이름 3건, 사본 잔류 거절과 다른 방 인가, 이전 사본과 방 금고 왕복, 한국어 결합과 무관한 라틴 부분문자열, DOCX·XLSX 링크 복원, XLSX 저장 경로 검증이 포함됩니다. 안정판 문맥 의존 재현 세 건의 strict xfail을 유지합니다.
- 스테이징 시험은 기본 pin 선택, 같은 버전의 후보 SHA를 안정판 빌드에 넘겼을 때의 거절, 후보 SHA 불일치 거절, 정상 후보 설치를 확인했습니다. `make lint`를 통과했습니다. 전체 백엔드 시험은 2,484건 통과, 95건 건너뜀, 3건 기대 실패, 2건 실패였습니다. Seatbelt 프로파일을 다시 적용하는 네이티브 송신과 ONNX 텔레메트리 검사가 종료 코드 71로 실패했습니다. 기준 커밋에서도 같은 두 실패를 재현했습니다.
- 기존 사본과의 호환을 위해 사본 참조와 토큰이 모두 없는 입력에는 기존 검사를 적용합니다. 사본 참조를 삭제하고 후보 토큰이 남아 있으면 거절합니다. 실제 Word·한컴·Excel에서 후보 사본을 열고 재저장하는 인수 시험은 남아 있습니다.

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
  --baseline b2702af --candidate 8def33a --release-veilkit-stage "$RELEASE_STAGE" \
  --candidate-veilkit-stage "$NA_STAGE" --corpus "$UMYA_TEST_FILES" --ner-manifest "$NER_MANIFEST"
```

후보 회귀를 실행할 때는 `PYTHONPATH`에 스테이징 디렉터리를 추가하고 `POOKA_FILE_PSEUDONYMS_VEILKIT_MANIFEST`에 그 디렉터리의 `veilkit-bundle.json`을 지정합니다. 고정 모델은 `POOKA_PINNED_NER_TEST_MANIFEST`로 지정합니다. `POOKA_VEILKIT_TEST_PYTHON`에 동일 Python을 지정하면 `node --test desktop/veilkit-pin.test.cjs`가 실제 Git 객체의 빌드와 SHA 대조도 수행합니다.
