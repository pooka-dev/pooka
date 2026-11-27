# /// script
# requires-python = ">=3.10"
# dependencies = ["mistune==3.0.2"]
# ///
"""Build the standalone HTML files next to this script, or check for drift."""

import argparse
import re
import sys
from html import escape
from pathlib import Path

from content import render_main, sections_from_markdown
from research_metrics import (
    measurement_report,
    measurement_template,
    research_report,
    research_template,
)
from work_release import release_report, release_template, work_report, work_template

REPORTS = (
    ("work-table", "작업표", "데스크톱·백엔드 작업표", work_report, work_template),
    (
        "research",
        "조사 내용",
        "모듈별 오픈소스 후보 조사",
        research_report,
        research_template,
    ),
    (
        "measurement",
        "실측 보고서",
        "모듈 벤치마크 실측",
        measurement_report,
        measurement_template,
    ),
    (
        "release-plan",
        "출고 계획",
        "데스크톱 실행·출고 계획",
        release_report,
        release_template,
    ),
)


PROJECT_REPORTS = (
    (
        "daily-report-2026-11-27",
        "POOKA 1127 리포트",
        "2026-11-27",
        "일일 종합 보고서",
    ),
    (
        "planning-review-2026-11-27",
        "12개 전문가 관점의 기획 점검",
        "2026-11-27",
        "기획 검토 보고서",
    ),
    (
        "phase-mocks-2026-11-27",
        "Phase 1·2 목업 검증",
        "2026-11-27",
        "사용자 검증 보고서",
    ),
    (
        "desktop-checklist-cycle-2026-11-27",
        "데스크톱 기획 점검과 반복 체크리스트",
        "2026-11-27",
        "사용자 검증 보고서",
    ),
    (
        "phase-1-2-user-check-2026-11-27",
        "Phase 1·2 사용자 검증",
        "2026-11-27",
        "사용자 검증 보고서",
    ),
    (
        "review-2026-11-27",
        "데스크톱·백엔드 변경 검토",
        "2026-11-27",
        "변경 검토 보고서",
    ),
)


def catalog():
    rows = [
        [kind, f"[{name}]({slug}.html)", f"[{kind} 양식]({slug}-template.html)"]
        for slug, kind, name, _, _ in REPORTS
    ]
    return {
        "title": "POOKA 프로젝트 보고서",
        "summary": "11월 27일의 공개 판단과 다음 작업은 [1127 리포트](daily-report-2026-11-27.html)에서 확인하세요.",
        "sections": [
            {
                "title": "보고서와 양식",
                "table": {
                    "headers": ["유형", "작성된 보고서", "빈 양식"],
                    "rows": rows,
                },
                "body": [
                    "양식에서 **편집**을 선택하고 내용을 바꾼 뒤 **HTML 저장**을 누르세요. 저장한 파일은 브라우저에서 다시 열어 편집하거나 인쇄할 수 있습니다."
                ],
            },
            {
                "title": "사용자 검증과 변경 검토",
                "body": [
                    f"[{name} · {date}]({slug}.html)"
                    for slug, name, date, _ in PROJECT_REPORTS
                ],
            },
        ],
    }


def documents(root):
    yield "index", "보고서 모음", catalog()
    for slug, _, _, kind in PROJECT_REPORTS:
        record = root / "agent-work/2611-desktop-first" / f"{slug}.md"
        title, summary, _ = record.read_text(encoding="utf-8").split("\n\n", 2)
        yield (
            slug,
            kind,
            {
                "title": title.removeprefix("# "),
                "summary": summary,
                "sections": sections_from_markdown(record),
            },
        )
    for slug, kind, _, actual, blank in REPORTS:
        yield slug, kind, actual(root)
        yield f"{slug}-template", f"{kind} 양식", blank()


def build(directory, check):
    shell = (directory / "report-shell.html").read_text(encoding="utf-8")
    pattern = re.compile(r"@@([A-Z_]+)@@")
    if set(pattern.findall(shell)) != {"DOCUMENT_ID", "KIND", "PAGE_TITLE", "CONTENT"}:
        raise ValueError("Check template variables in report-shell.html")
    results = {}
    for slug, kind, report in documents(directory.parent.parent):
        fields = {
            "DOCUMENT_ID": slug,
            "KIND": escape(kind),
            "PAGE_TITLE": escape(report["title"]),
            "CONTENT": render_main(report),
        }
        results[slug] = pattern.sub(lambda m, values=fields: values[m[1]], shell)

    stale = []
    for slug, page in results.items():
        path = directory / f"{slug}.html"
        if path.is_file() and path.read_bytes() == page.encode("utf-8"):
            continue
        stale.append(path.name)
        if not check:
            path.write_text(page, encoding="utf-8", newline="\n")
    if check and stale:
        print("원본과 다른 HTML: " + ", ".join(stale), file=sys.stderr)
        return 1
    print(f"HTML {len(results)}개 {'확인' if check else '생성'}")
    return 0


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--check", action="store_true", help="Report stale pages without writing them"
    )
    sys.exit(build(Path(__file__).resolve().parent, cli.parse_args().check))
