# 프로젝트 HTML 보고서

11월 27일의 공개 판단, 파일 수락안과 다음 작업은 [1127 리포트](daily-report-2026-11-27.html)에서 확인할 수 있다.

[보고서 모음](index.html)에서 실제 POOKA 기록과 같은 유형의 빈 양식을 열 수 있다. HTML 파일 하나에 본문, 서식과 편집 기능이 들어 있다.

| 문서 | 작성된 보고서 | 빈 양식 |
| --- | --- | --- |
| 작업표 | [데스크톱·백엔드 작업표](work-table.html) | [작업표 양식](work-table-template.html) |
| 조사 내용 | [모듈별 오픈소스 후보](research.html) | [조사 양식](research-template.html) |
| 실측 보고서 | [모듈 벤치마크 실측](measurement.html) | [실측 양식](measurement-template.html) |
| 출고 계획 | [데스크톱 실행·출고 계획](release-plan.html) | [출고 계획 양식](release-plan-template.html) |

실제 사용자 흐름은 [데스크톱 기획 점검과 반복 체크리스트](desktop-checklist-cycle-2026-11-27.html)와 [Phase 1·2 사용자 검증](phase-1-2-user-check-2026-11-27.html)에서 확인할 수 있다.


[Phase 1·2 목업 검증 보고서](phase-mocks-2026-11-27.html)에 단계별 실행 방법과 사용 화면을 기록했다.

[11월 27일 데스크톱·백엔드 변경 검토](review-2026-11-27.html)에서 발견한 결함, 담당 작업, 재검증 기준과 이번 자동 검사 결과를 확인할 수 있다.

[12개 전문가 관점의 기획 점검](planning-review-2026-11-27.html)에는 첫 고객 가설, 공개 범위, 사용자 검증 제안과 결정 조건이 있다.

## 새 보고서 작성

1. 브라우저에서 해당 빈 양식을 열고 **편집**을 누른다. 제목, 기준일, 본문, 표의 대괄호 안 안내를 실제 값으로 바꾼다.
2. **HTML 저장**을 눌러 사본을 내려받는다. 내려받은 파일에서 내용을 이어서 편집할 수 있다. **인쇄**를 누르면 브라우저의 인쇄 창에서 PDF 저장도 선택할 수 있다.
3. 저장한 사본은 오프라인에서도 읽을 수 있다. 저장소 안의 근거 문서로 가는 상대 링크까지 사용하려면 사본을 이 폴더에 둔다. 브라우저에서 편집한 내용은 저장한 HTML에만 들어간다.

## 프로젝트 기록으로 재생성

작업표는 [에픽 목록](../../agent-work/README.md#에픽)의 순서로 작업을 보여 준다. 상태와 날짜는 작업 파일에서, 모듈의 다음 완료 조건은 로드맵에서 읽는다. 여러 에픽이 함께 쓰는 수동 작업은 한 번만 집계한다. 조사 보고서는 모듈 후보 조사와 문서·보호 조사에서, 실측 보고서는 모듈 조사 문서가 ‘원본 JSON’으로 연결한 실측 파일에서 값을 가져온다. 출고 보고서는 [PL-001 공개 역산 계획](../001-macos-release/README.md)의 순서·인계표와 [PL-002 데스크톱 계획](../desktop-delivery/README.md)의 세부 기준을 함께 보여 준다. 원본을 갱신한 뒤 저장소 루트에서 실행한다.

```sh
uv run --script plans/reports/generate.py
uv run --script plans/reports/generate.py --check
```

생성에는 Python 3.10 이상과 Mistune 3.0.2를 사용한다. 이미 설치한 환경에서는 `python3 plans/reports/generate.py`로도 실행할 수 있다. 생성 명령은 위 표의 여덟 파일, 사용자 검증 기록, 목록을 갱신한다. 직접 편집해 보관할 사본에는 새 파일명을 쓴다.

공통 레이아웃, 편집·저장, 인쇄 스타일은 [HTML 원형](report-shell.html)에 있다. [작업표·출고 자료](work_release.py)와 [조사·실측 자료](research_metrics.py)에서 유형별 양식과 입력을 관리한다. 실제 측정 환경과 측정하지 않은 범위는 [모듈 조사에 연결된 원본 JSON](../module-benchmarks/README.md)과 [해석 기준](../module-benchmarks/README.md#결과를-해석하는-기준)을 따른다.
