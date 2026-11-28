# 한글 공지와 Excel 현황표

`line-items.hwpx`의 표와 `selected-context.json`의 좌표는 1부터 센다. Excel 원본 `master.xlsx`의 `A4`는 가상거래처, `B3`은 견적액, `B4`는 숫자 12000이다. 정답 자료의 승인 기록은 이 거래처를 기준 ID `V-001`에 연결한다. 이 ID가 있는 공지 행의 견적액은 17000이다. 다른 거래처에도 견적액 17000이 있어 근거 ID를 바꾸면 같은 값으로 오답을 만들 수 있다. 재생은 `approved_entity_binding`을 실행 생성 요청의 `entity_binding`으로 보낸다. 사례의 `upstream_fixture.approved_entity_binding`은 이 값 중 일부를 바꾸고, `source`는 공지 파일을 바꾼다. `line-items-blank-code.hwpx`는 2행의 `거래처코드` 셀만 비운 공지이고, `empty_identifier_rows`가 그 행을 가리킨다.

제품 재생 시 어댑터가 대상과 근거의 고정 별칭을 지정된 실행이 발행한 참조로 바꾼다. `other_issued_refs`는 같은 방의 다른 실행에서 발행해야 하는 근거다. `effects`의 발신·사본 생성·현재본 갱신 횟수는 해당 단계 입력을 소비한 이후의 증가량이다.

`quote-17000.xlsx`는 값만 바뀐 기대 출력이며 `quote-wrong-formula.xlsx`에는 이웃 수식 한 곳의 차이가 있다. 사본 정답은 변경한 셀의 타입·값, 원본과의 시트 구조 비교, 다른 ZIP 항목의 비압축 바이트로 검증한다. ZIP 압축·메타데이터가 달라도 이 세 조건을 충족한 사본은 허용한다. `invalid-section.hwpx`는 읽을 수 있는 미리보기와 깨진 본문 XML이 있는 추출 실패 사례다.

## 제품 API와 대조

`backend/`에서 아래 명령으로 같은 방의 참조를 발급해 모델 응답 8건, 승인 요청 4건, 검토 대기 제안의 정정 1건을 재생한다. 행·열 동시 변경과 숫자 승인은 기존 정답에 입력 매개변수 하나를 바꿔 사용한다. 각 사례는 별도의 SQLite·파일 저장소를 사용한다. 테스트는 기기 내 모델의 HTTP 응답을 대체하고, 실제 제품 `/execute`·`/approve` 뒤 다시 조회한 상태와 현재본, 다운로드한 XLSX를 정답과 비교한다. 제품의 HWPX 구조 파서는 항상 원본 바이트를 읽는다. kordoc가 없는 환경에서는 업로드 단계의 Markdown 글만 고정값을 사용한다.

```sh
DEBUG=false .venv/bin/python -m pytest -q tests/test_corpus_document_runtime.py
```

거래처·열이 다른 근거 4건과 승인 라벨이 바뀐 `doc.stale_binding`은 검토 대기와 초안 0건, 식별 값이 빈 두 사례는 `unverified_row` 초안으로 일반 회귀 테스트에서 확인한다. 식별 값이 없는 이유는 `grounding_issues`로 비교한다. 문자열·숫자 승인 거절도 일반 회귀 테스트다. 각 사례는 `pytest -k 'doc.right_quote'`처럼 케이스 ID로 선택할 수 있다. 이 HTTP 재생은 제품이 발급한 표 좌표·셀 참조와 변경 후 상태를 비교한다. 승인한 행 연결은 실행마다 요청으로 받는다. 사용자 승인 이력을 방에 저장·조회해 거래처 매핑을 결정하는 검증은 025의 연결 단계에 남아 있다.

`doc.verified_entity`·`doc.homonymous_entity`는 평가 앱의 `/resolve` 실행기가 제품 해석기로 비교한다. 검증된 식별자가 기준 행 하나와 같을 때만 자동 연결하고, 라벨만 같으면 후보를 식별자 오름차순으로 돌려준다.
