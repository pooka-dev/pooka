"""Build the work register and release plan from the POOKA project records."""

import os
import re
from collections import Counter
from pathlib import Path

from content import sections_from_markdown

EPIC = Path("agent-work/2611-desktop-first")
REPORTS = Path("plans/reports")
STATUS_LABELS = {
    "progress": "진행 중",
    "in-progress": "진행 중",
    "pending": "대기",
    "done": "완료",
    "drop": "폐기",
}
TASK_HEADERS = ["상태", "작업 · 기록", "착수일", "완료일"]


def task_register(root: Path) -> tuple[list[list[str]], Counter]:
    epic = root / EPIC
    files = sorted(
        path
        for state in ("pending", "progress", "done", "drop")
        for path in (epic / state).glob("*.md")
    )
    # Only the manual tasks linked by this epic belong in its register.
    index = (epic / "README.md").read_text(encoding="utf-8")
    manual_paths = re.findall(
        r"\]\((\.\./manual-task/[^)#\s]+\.md)(?:#[^)]*)?\)", index
    )
    files.extend(sorted({(epic / path).resolve() for path in manual_paths}))
    rows = []
    counts = Counter()
    for path in files:
        record = path.read_text(encoding="utf-8")
        _, metadata, body = record.split("---", 2)
        fields = dict(re.findall(r"^([\w-]+):[ \t]*([^\n]*)$", metadata, re.MULTILINE))
        fields = {key: value.strip().strip("\"'") for key, value in fields.items()}
        status = fields["status"]
        manual = path.parent.name == "manual-task"
        if not manual and status != path.parent.name:
            raise ValueError(
                f"{path.name}: status {status} differs from directory {path.parent.name}"
            )
        if fields["id"] != path.stem:
            raise ValueError(f"{path.name}: task id differs from filename")
        title = next(line[2:] for line in body.splitlines() if line.startswith("# "))
        href = Path(os.path.relpath(path, root / REPORTS)).as_posix()
        label = "수동 · " if manual else ""
        reference = f"{label}[{title}]({href})"
        date = fields.get("completed-at") or ("기록 없음" if status == "done" else "—")
        start = fields.get("started-at") or (
            "기록 없음" if status in {"progress", "in-progress", "done"} else "—"
        )
        rows.append([STATUS_LABELS[status], reference, start, date])
        counts[STATUS_LABELS[status]] += 1
    return rows, counts


def work_report(root: Path) -> dict:
    root = root.resolve()
    roadmap = root / "agent-work/roadmap.md"
    modules = sections_from_markdown(
        roadmap, headings=["모듈별 진행 상태"], link_base=root / REPORTS
    )
    rows, counts = task_register(root)
    return {
        "title": "데스크톱·백엔드 작업표",
        "summary": (
            "각 모듈에서 확인한 동작과 다음 완료 조건을 함께 본다. "
            "에픽의 개별 작업에는 태스크에 기록된 상태, 착수일, 완료일을 표시했다."
        ),
        "meta": [
            [
                "로드맵 기준",
                next(
                    line
                    for line in roadmap.read_text(encoding="utf-8").splitlines()
                    if re.match(r"\d{4}-\d{2}-\d{2} 기준", line)
                ),
            ],
            ["작업 수", f"{len(rows)}건"],
            [
                "상태별 집계",
                " · ".join(
                    f"{label} {counts[label]}건"
                    for label in ("진행 중", "대기", "완료", "폐기")
                ),
            ],
        ],
        "sections": [
            *modules,
            {
                "title": "에픽 작업표",
                "body": [
                    (
                        "각 작업명을 열면 완료 조건과 검증 근거를 확인할 수 있다. "
                        "완료일은 태스크의 `completed-at` 기록을 따른다. "
                        "[에픽](../../agent-work/2611-desktop-first/README.md) · "
                        "[v1 체크포인트](../../agent-work/2611-desktop-first/v1-checkpoints.md) · "
                        "[Phase 1·2 잔여 작업](../../agent-work/2611-desktop-first/phase-1-2-remaining.md)"
                    )
                ],
                "table": {"headers": TASK_HEADERS, "rows": rows},
            },
        ],
    }


def work_template() -> dict:
    return {
        "title": "[프로젝트 또는 에픽] 작업표",
        "summary": "[이번 기록으로 확인할 작업 범위와 다음 체크포인트]",
        "meta": [
            ["로드맵 기준", "[기준일 · 브랜치 또는 버전]"],
            ["작업 수", "[전체 작업 수]"],
            ["상태별 집계", "[진행 중 · 대기 · 완료 · 폐기 건수]"],
        ],
        "sections": [
            {
                "title": "모듈별 진행 상태",
                "table": {
                    "headers": ["모듈", "책임", "현재와 다음 완료 조건"],
                    "rows": [
                        [
                            "[모듈 이름]",
                            "[담당하는 동작]",
                            "[확인한 동작 · 남은 조건 · 검증 근거]",
                        ]
                    ],
                },
            },
            {
                "title": "에픽 작업표",
                "body": ["[에픽과 체크포인트 기록 위치]"],
                "table": {
                    "headers": TASK_HEADERS,
                    "rows": [
                        [
                            "[작업 상태]",
                            "[작업명과 기록 위치]",
                            "[착수일]",
                            "[완료일 또는 미완료 표시]",
                        ]
                    ],
                },
            },
        ],
    }


def release_report(root: Path) -> dict:
    root = root.resolve()
    plan = root / "plans/desktop-delivery/README.md"
    title, basis, intro, _ = plan.read_text(encoding="utf-8").strip().split("\n\n", 3)
    return {
        "title": title.removeprefix("# "),
        "summary": intro.split(" [", 1)[0],
        "meta": [
            ["계획 기준", basis],
            ["계획 원본", "[데스크톱 실행·출고 계획](../desktop-delivery/README.md)"],
        ],
        "sections": sections_from_markdown(plan, link_base=root / REPORTS),
    }


def release_template() -> dict:
    return {
        "title": "[제품 또는 버전] 실행·출고 계획",
        "summary": "[첫 출고 대상, 사용자가 마칠 대표 업무, 다음 플랫폼 순서]",
        "meta": [
            ["계획 기준", "[날짜 · 초안 또는 승인 상태 · 기준 빌드]"],
            ["계획 원본", "[계획을 갱신할 위치]"],
        ],
        "sections": [
            {
                "title": "출발점",
                "list": ["[검증한 환경·기능과 증거]", "[미검증 환경이나 선행 의존성]"],
            },
            {
                "title": "Phase 1 실행 순서",
                "table": {
                    "headers": ["병렬 작업", "연결할 기능", "모듈 확인 기준"],
                    "rows": [
                        ["[작업·담당]", "[선행 작업과 결과]", "[합격선과 재현 방법]"]
                    ],
                },
            },
            {
                "title": "설치본에서 끝까지 확인할 업무",
                "list": [
                    "[시작 환경과 입력]",
                    "[사용자 조작·기대 결과]",
                    "[실패·취소·복구 시 기대 결과]",
                ],
            },
            {
                "title": "설치와 성능 기준",
                "table": {
                    "headers": ["대상", "설치 검증", "자원과 재현 증거"],
                    "rows": [
                        [
                            "[OS·기기]",
                            "[설치·업데이트·실패 복구]",
                            "[단위·목표·측정법·결과 위치]",
                        ]
                    ],
                },
            },
            {
                "title": "Phase 2 데스크톱 계획",
                "table": {
                    "headers": ["순서", "작업", "확인할 결과"],
                    "rows": [
                        [
                            "[착수 순서]",
                            "[다음 단계 범위·의존성]",
                            "[공개 전 통과 조건]",
                        ]
                    ],
                },
            },
            {
                "title": "출고 전에 확정할 범위",
                "list": [
                    "[결정할 쟁점, 결정권자, 결정 기한]",
                    "[기준 미달 때 보류할 기능·플랫폼과 대응]",
                ],
            },
            {
                "title": "진행 기록",
                "table": {
                    "headers": ["체크포인트", "확인 상태", "결과를 기록할 곳"],
                    "rows": [
                        [
                            "[배포 후보 또는 검증 단계]",
                            "[날짜·판정·미해결 조건]",
                            "[태스크 또는 검증 기록]",
                        ]
                    ],
                },
            },
        ],
    }
