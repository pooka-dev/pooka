"""Research and measurement reports for the desktop release review."""

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from content import sections_from_markdown

BENCHMARKS = Path("plans/module-benchmarks")
RESULT_COLUMNS = [
    "작업",
    "구현 · 버전",
    "표본당 작업 수",
    "판정",
    "p50 (ms)",
    "p95 (ms)",
]
RATIO_COLUMNS = ["작업", "기준 → 후보", "비교 판정", "p50 배율", "p95 배율"]


def research_template():
    return {
        "title": "[조사 주제]",
        "summary": "[어떤 결정을 위해 조사했으며 어떤 선택이 남았는지 요약]",
        "meta": [["조사 기준일", "[YYYY-MM-DD]"], ["대상 버전", "[버전 또는 커밋]"]],
        "sections": [
            {
                "title": "조사 질문과 범위",
                "body": [
                    "[해결할 문제와 사용자 요구]",
                    "[조사에 포함한 모듈·입력·플랫폼과 제외 범위]",
                ],
            },
            {
                "title": "후보와 우선 검증 범위",
                "table": {
                    "headers": ["현재 모듈", "후보와 비교할 경계", "측정 항목"],
                    "rows": [
                        [
                            "[모듈·기존 구현]",
                            "[후보·적용 조건·공식 출처]",
                            "[동일 작업과 성공 기준]",
                        ]
                    ],
                },
            },
            {
                "title": "분야별 검토",
                "blocks": [
                    {"subtitle": "[분야명]"},
                    {
                        "table": {
                            "headers": ["현재 구현", "후보와 근거", "검증할 결과"],
                            "rows": [
                                [
                                    "[버전·제약]",
                                    "[후보·라이선스·공식 문서]",
                                    "[판정 기준과 독립 정답]",
                                ]
                            ],
                        }
                    },
                ],
            },
            {
                "title": "다음 검증",
                "list": ["[남은 결정과 확인 방법]", "[필요한 샘플·장비·모델·담당]"],
            },
            {
                "title": "근거 자료",
                "list": [
                    "[자료명 · 발행자 · 문서 주소 · 확인일]",
                    "[내부 사양 또는 기존 실측의 위치]",
                ],
            },
        ],
    }


def research_report(root: Path):
    directory = root / BENCHMARKS
    overview = directory / "README.md"
    overview_text = overview.read_text(encoding="utf-8")
    basis = re.search(
        r"^(\d{4}-\d{2}-\d{2} KST) · 제품 기준 `([^`]+)`$", overview_text, re.MULTILINE
    )
    if not basis:
        raise ValueError(f"{overview}: missing research date or product revision")
    protection = directory / "document-candidates.md"
    detail = sections_from_markdown(
        protection,
        headings=["문서 읽기·수정", "마스킹·NER", "Phase 2 OCR·비문자 영역"],
    )
    # Keep each subject navigable. Each source table already cites upstream evidence.
    return {
        "title": "POOKA 모듈별 오픈소스 후보 조사",
        "summary": "문서 보호부터 데스크톱 패키징까지, 현재 구현을 바꿀 때 유지해야 할 동작과 후보별 검증 범위를 정리했다.",
        "meta": [["조사 기준일", basis[1]], ["제품 기준", basis[2]]],
        "sections": [
            {
                "title": "조사 질문과 범위",
                "body": [
                    "각 후보가 POOKA의 입력·출력과 보호 조건을 어디까지 충족하는가? 파일 처리, 예약, 웹, CLI, 저장, 데스크톱에 같은 질문을 적용했다.",
                    "이 문서의 후보에는 아직 실행하지 않은 구현이 포함된다. 실제로 측정한 작업과 버전은 별도 표에서 확인할 수 있다. [실측 보고서](measurement.html)",
                ],
            },
            *sections_from_markdown(overview, headings=["후보와 우선 검증 범위"]),
            *detail,
            {
                "title": "다음 검증",
                "list": [
                    "한국어 OCR·NER는 모델 리비전과 사전을 고정하고 독립 정답에서 유형별 누락·오탐과 가림 후 잔여를 센다.",
                    "문서·브라우저 후보는 같은 입력으로 승인·복원과 로그인 재개까지 재생한다. Windows와 macOS 설치본은 시작 시간·메모리·배포 크기를 각각 측정한다. [Phase 1·2 잔여 작업](../../agent-work/2611-desktop-first/phase-1-2-remaining.md)",
                ],
            },
            {
                "title": "근거 자료",
                "list": [
                    "[모듈별 후보와 비교 절차](../module-benchmarks/README.md)",
                    "[문서·보호 후보의 공식 출처와 라이선스](../module-benchmarks/document-candidates.md)",
                    "[기존 모듈 E2E 보고서](../../agent-work/2611-desktop-first/phase-1-2-e2e-report.md)",
                ],
            },
        ],
    }


def measurement_template():
    return {
        "title": "[실측 대상과 장비]",
        "summary": "[측정한 작업, 통과·실패 결과, 이 수치로 판단할 수 있는 범위]",
        "meta": [
            ["측정 시각", "[YYYY-MM-DD HH:mm 시간대]"],
            ["실행 태그", "[커밋·실험 ID]"],
            ["측정 기기", "[OS·아키텍처·CPU]"],
            ["반복", "[준비 횟수 · 측정 횟수]"],
        ],
        "sections": [
            {
                "title": "측정 환경과 방법",
                "body": [
                    "[런타임·전원·저장·부하 조건·환경 ID]",
                    "[입력과 정답의 버전·해시, 계측 구간·시계, 통계 계산 방법]",
                ],
            },
            {
                "title": "구현별 측정값",
                "table": {
                    "headers": RESULT_COLUMNS,
                    "rows": [
                        [
                            "[작업]",
                            "[구현·버전]",
                            "[수량]",
                            "[판정·사유]",
                            "[ms]",
                            "[ms]",
                        ]
                    ],
                },
            },
            {
                "title": "같은 작업의 후보 비교",
                "table": {
                    "headers": RATIO_COLUMNS,
                    "rows": [
                        [
                            "[작업]",
                            "[기준 → 후보]",
                            "[비교 가능 여부·사유]",
                            "[배율 또는 —]",
                            "[배율 또는 —]",
                        ]
                    ],
                },
            },
            {
                "title": "재현 방법",
                "body": [
                    "[원자료와 합성 입력 위치]",
                    "[측정·비교 명령과 선택 의존성의 버전]",
                ],
            },
            {
                "title": "해석과 한계",
                "list": [
                    "[결론을 적용할 수 있는 조건]",
                    "[측정하지 않은 품질·자원·환경과 다음 검증]",
                ],
            },
        ],
    }


def _number(value):
    return "—" if value is None else str(value)


def measurement_report(root: Path):
    directory = root / BENCHMARKS
    source = directory / "README.md"
    reference = re.search(
        r"\[원본 JSON\]\((results/[\w.-]+\.json)\)", source.read_text(encoding="utf-8")
    )
    if not reference:
        raise ValueError(f"{source}: missing local benchmark JSON link")
    record = reference[1]
    payload = json.loads((directory / record).read_text(encoding="utf-8"))
    if payload["schema_version"] != 1:
        raise ValueError("Unsupported benchmark report version")
    observed = datetime.fromisoformat(payload["recorded_at_utc"]).astimezone(
        timezone(timedelta(hours=9))
    )
    env = payload["environment"]
    cpu_count = env.get("logical_cpu_count")
    processor = (
        f"논리 CPU {cpu_count}개" if cpu_count is not None else "논리 CPU 수 미기록"
    )
    context = env.get("context") or "미기록"
    method = payload["method"]
    results = payload["rows"]
    statuses = {"pass": "통과", "skipped": "건너뜀", "error": "오류", "failed": "실패"}
    measurements = []
    for row in results:
        version = ", ".join(f"{k} {v}" for k, v in row["versions"].items())
        variant = row["variant"]
        if version:
            variant += f" ({version})"
        status = statuses.get(row["status"], row["status"])
        if row.get("reason"):
            status += f" · {row['reason']}"
        measurements.append(
            [
                row["workload"],
                variant,
                str(row["operations_per_sample"]),
                status,
                _number(row.get("p50_ms")),
                _number(row.get("p95_ms")),
            ]
        )

    ratios = []
    for pair in payload["within_run_candidate_over_baseline"]:
        if pair["status"] == "comparable":
            condition = "가능"
        elif pair.get("reason") == "Implementations time different work":
            condition = "산출 제외 · 수행 범위가 다름"
        else:
            condition = pair.get("reason", pair["status"])
        ratios.append(
            [
                pair["workload"],
                f"{pair['baseline']} → {pair['candidate']}",
                condition,
                _number(pair.get("p50_ratio")),
                _number(pair.get("p95_ratio")),
            ]
        )

    workload_count = len({row["workload"] for row in results})
    comparable = sum(
        pair["status"] == "comparable"
        for pair in payload["within_run_candidate_over_baseline"]
    )
    passed = sum(row["status"] == "pass" for row in results)
    comparison_summary = (
        f"후보 비교 {len(ratios)}건 중 {comparable}건의 시간 배율을 산출했다."
        if ratios
        else "이 실행에는 후보 간 비교 기록이 없다."
    )
    (rerun,) = sections_from_markdown(source, headings=["실행과 보고서"])
    (limits,) = sections_from_markdown(source, headings=["결과를 해석하는 기준"])
    return {
        "title": "POOKA 모듈 벤치마크 실측",
        "summary": (
            f"합성 작업 {workload_count}종에서 구현별 측정 {len(results)}건 중 {passed}건이 정답을 통과했다. "
            f"{comparison_summary}"
        ),
        "meta": [
            ["측정 시각", observed.strftime("%Y-%m-%d %H:%M:%S KST")],
            ["실행 태그", f"`{payload['tag']}`" if payload.get("tag") else "미기록"],
            [
                "측정 기기",
                f"{env.get('cpu_model') or 'CPU 모델 미기록'} · {env.get('machine') or '아키텍처 미기록'}",
            ],
            ["반복", f"준비 {method['warmups']}회 · 측정 {method['samples']}회"],
        ],
        "sections": [
            {
                "title": "측정 환경과 방법",
                "body": [
                    (
                        f"{env['os']} {env['release']}, {env['python_implementation']} {env['python_version']}, "
                        f"{processor}. 측정 환경 ID · `{context}`."
                    ),
                    (
                        f"`{method['clock']}`으로 표본당 작업 전체 시간을 쟀다. "
                        f"p50은 중앙값이며 p95는 `{method['p95']}` 방식이다. 배율은 후보 시간을 기준 시간으로 나눈 값이다."
                    ),
                    (
                        "입력·정답 해시, 개별 표본과 시간에 포함된 동작은 실행 당시 JSON에서 확인할 수 있다. "
                        f"[실측 원본 JSON](../module-benchmarks/{record})"
                    ),
                ],
            },
            {
                "title": "구현별 측정값",
                "table": {"headers": RESULT_COLUMNS, "rows": measurements},
            },
            {
                "title": "같은 작업의 후보 비교",
                "table": {"headers": RATIO_COLUMNS, "rows": ratios},
            },
            {**rerun, "title": "재현 방법"},
            {**limits, "title": "해석과 한계"},
        ],
    }
