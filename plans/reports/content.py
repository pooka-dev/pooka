"""Render the report fields and the selected sections of POOKA's working documents."""

import os
import posixpath
import re
from functools import lru_cache
from html import escape
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import mistune


def sections_from_markdown(path: Path, *, headings=None, link_base=None):
    """Keep the original Markdown and its link base together when lifting a section."""
    if link_base is None:
        project = next(
            parent.parent
            for parent in path.parents
            if parent.name in {"plans", "agent-work"}
        )
        link_base = project / "plans/reports"
    relative_source = Path(os.path.relpath(path, link_base)).as_posix()
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    positions = []
    fence = ""
    for index, line in enumerate(lines):
        delimiter = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if delimiter:
            marker = delimiter[1]
            if not fence:
                fence = marker
            elif marker.startswith(fence) and line.strip() == marker:
                fence = ""
        elif not fence and line.startswith("## "):
            positions.append((index, line[3:].strip()))

    selected = []
    for position, (start, title) in enumerate(positions):
        if headings is not None and title not in headings:
            continue
        end = (
            positions[position + 1][0] if position + 1 < len(positions) else len(lines)
        )
        selected.append(
            {
                "title": title,
                "blocks": [
                    {
                        "markdown": "".join(lines[start + 1 : end]),
                        "source": relative_source,
                    },
                ],
            }
        )
    missing = set(headings or []) - {s["title"] for s in selected}
    if missing:
        raise ValueError(f"{path}: missing sections {sorted(missing)}")
    return selected


class ReportRenderer(mistune.HTMLRenderer):
    def __init__(self, source):
        super().__init__(escape=True)
        self.source = source

    def link(self, text, url, title=None):
        target = urlsplit(url)
        if target.scheme:
            if target.scheme not in {"https", "http"} or not target.netloc:
                return text
        elif target.netloc or url.startswith(("/", "\\")) or "\\" in url:
            return text
        elif self.source:
            path = (
                posixpath.normpath(
                    posixpath.join(posixpath.dirname(self.source), target.path)
                )
                if target.path
                else self.source
            )
            url = urlunsplit(("", "", path, target.query, target.fragment))
        return super().link(text, url, title)

    def image(self, text, url, title=None):
        # Report pages stay offline. A Markdown image is an explicit source link.
        return self.link(text or "이미지 자료", url, title)


@lru_cache(maxsize=64)
def parser(source=None):
    return mistune.create_markdown(renderer=ReportRenderer(source), plugins=["table"])


def inline(value):
    md = parser()
    state = mistune.BlockState()
    return md.renderer.render_tokens(md.inline(str(value), state.env), state)


def table_wrap(html, heading_id):
    return (
        f'<div class="table-wrap" role="region" aria-labelledby="{heading_id}" tabindex="0">\n'
        + html
        + "\n</div>"
    )


def render_block(block, heading_id):
    if "markdown" in block:
        rendered = parser(block["source"])(block["markdown"])
        table = re.compile(r"<table>.*?</table>", re.DOTALL)
        return table.sub(
            lambda m: table_wrap(m[0].replace("<th>", '<th scope="col">'), heading_id),
            rendered,
        )
    if "table" in block:
        data = block["table"]
        headers = "".join(f'<th scope="col">{inline(h)}</th>' for h in data["headers"])
        rows = []
        for values in data["rows"]:
            if len(values) != len(data["headers"]):
                raise ValueError(f"Wrong number of columns in {heading_id}")
            cells = "".join(f"<td>{inline(v)}</td>" for v in values)
            rows.append(f"<tr>{cells}</tr>")
        return table_wrap(
            f"<table><thead><tr>{headers}</tr></thead><tbody>\n"
            + "\n".join(rows)
            + "\n</tbody></table>",
            heading_id,
        )
    if "subtitle" in block:
        return f"<h3>{inline(block['subtitle'])}</h3>"
    if "code" in block:
        return f"<pre><code>{escape(block['code'])}</code></pre>"
    if "body" in block:
        return "\n".join(f"<p>{inline(p)}</p>" for p in block["body"])
    if "list" in block:
        return (
            "<ul>\n"
            + "\n".join(f"<li>{inline(item)}</li>" for item in block["list"])
            + "\n</ul>"
        )
    raise ValueError(f"Unsupported report block: {list(block)}")


def render_main(report):
    metadata = "".join(
        f"<div><dt>{inline(k)}</dt><dd>{inline(v)}</dd></div>"
        for k, v in report.get("meta", [])
    )
    parts = [
        '<main id="report"><header class="report-head">',
        f"<h1>{inline(report['title'])}</h1>",
        f'<p class="summary">{inline(report["summary"])}</p>',
    ]
    if metadata:
        parts.append(f'<dl class="meta">{metadata}</dl>')
    parts.append("</header>")
    sections = [
        (escape(section.get("id", f"section-{i}")), section)
        for i, section in enumerate(report["sections"], 1)
    ]
    if len(sections) > 1:
        links = "".join(
            f'<a href="#{section_id}">{inline(section["title"])}</a>'
            for section_id, section in sections
        )
        parts.append(f'<nav class="toc" aria-label="문서 목차">{links}</nav>')
    for section_id, section in sections:
        title = section["title"]
        parts.append(
            f'<section aria-labelledby="{section_id}"><h2 id="{section_id}">{inline(title)}</h2>'
        )
        blocks = section.get("blocks")
        if blocks is None:
            blocks = [{k: v} for k, v in section.items() if k not in {"id", "title"}]
        parts.extend(render_block(block, section_id) for block in blocks)
        parts.append("</section>")
    parts.append("</main>")
    return "\n".join(parts)
