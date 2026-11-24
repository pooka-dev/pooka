"""ArgumentGuard: what the agent may and may not make officecli do."""

import json
from pathlib import Path

import pytest

from app.services.office.errors import OfficeArgumentError
from app.services.office.guard import ArgumentGuard, safe_workspace_name


@pytest.fixture
def guard(tmp_path: Path) -> ArgumentGuard:
    workspace = tmp_path / "ws"
    workspace.mkdir()
    return ArgumentGuard(workspace)


@pytest.mark.parametrize(
    "args",
    [
        ["create", "report.docx"],
        ["add", "deck.pptx", "/", "--type", "slide", "--prop", "title=Q4 Report"],
        ["set", "deck.pptx", "/slide[1]/shape[@id=2]", "--prop", "text=/ Q4 summary"],
        ["view", "report.docx", "html", "-o", "preview.html"],
        ["get", "budget.xlsx", "/Sheet1/A1:C5", "--json"],
        ["help", "pptx", "shape"],
        ["officecli", "view", "report.docx", "outline"],
        ["merge", "tpl.docx", "out.docx", "--data", '{"client": "Acme"}'],
        ["import", "book.xlsx", "/Sheet1", "data.csv", "--header"],
        ["add", "deck.pptx", "/slide[1]", "--type", "picture", "--prop", "src=logo.png"],
        [
            "add",
            "deck.pptx",
            "/slide[1]",
            "--type",
            "picture",
            "--prop",
            "src=data:image/png;base64,AAAA",
        ],
        [
            "batch",
            "deck.pptx",
            "--commands",
            json.dumps(
                [{"command": "add", "parent": "/", "type": "slide", "props": {"title": "Hi"}}]
            ),
        ],
    ],
)
def test_check_allowed_commands_pass(guard: ArgumentGuard, args: list[str]) -> None:
    assert guard.check(list(args))


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["install"],
        ["mcp", "claude"],
        ["skills", "install"],
        ["watch", "deck.pptx"],
        ["open", "deck.pptx"],
        ["view", "../escape.docx", "text"],
        ["view", "sub/dir.docx", "text"],
        ["view", ".hidden.docx", "text"],
        ["view", "notes.txt", "text"],
        ["view", "deck.pptx", "html", "-o", "/tmp/out.html"],
        ["view", "deck.pptx", "html", "--out=/tmp/out.html"],
        ["view", "deck.pptx", "html", "--browser"],
        ["get", "deck.pptx", "/slide[1]/picture[1]", "--save", "/tmp/leak.bin"],
        ["add", "deck.pptx", "/slide[1]", "--type", "picture", "--prop", "src=/etc/hosts"],
        ["add", "deck.pptx", "/slide[1]", "--type", "picture", "--prop", "src=~"],
        ["add", "deck.pptx", "/slide[1]", "--type", "picture", "src=/etc/hosts"],
        [
            "add",
            "deck.pptx",
            "/slide[1]",
            "--type",
            "picture",
            "--prop",
            "src=https://example.com/a.png",
        ],
        ["add", "deck.pptx", "/slide[1]", "--type", "picture", "--prop", "src=file:///etc/hosts"],
        ["merge", "tpl.docx", "/tmp/out.docx", "--data", "{}"],
        ["merge", "tpl.docx", "out.docx", "--data", "/etc/data.json"],
        ["import", "book.xlsx", "/Sheet1", "/etc/passwd"],
        ["import", "book.xlsx", "/Sheet1", "--stdin"],
        ["batch", "deck.pptx", "--input", "../cmds.json"],
        ["batch", "deck.pptx", "--commands", "not json"],
        ["batch", "deck.pptx", "--commands", json.dumps([{"command": "install"}])],
        [
            "batch",
            "deck.pptx",
            "--commands",
            json.dumps(
                [
                    {
                        "command": "add",
                        "parent": "/",
                        "type": "table",
                        "props": {"data": "/etc/hosts"},
                    }
                ]
            ),
        ],
        [
            "batch",
            "deck.pptx",
            "--commands",
            json.dumps(
                [{"command": "get", "path": "/slide[1]/picture[1]", "save": "/tmp/leak.bin"}]
            ),
        ],
    ],
)
def test_check_unsafe_commands_are_refused(guard: ArgumentGuard, args: list[str]) -> None:
    with pytest.raises(OfficeArgumentError):
        guard.check(list(args))


def test_check_deep_relative_traversal_to_real_file_is_refused(guard: ArgumentGuard) -> None:
    deep = "../" * 40 + "etc/hosts"
    with pytest.raises(OfficeArgumentError):
        guard.check(["add", "deck.pptx", "/slide[1]", "--type", "picture", "--prop", f"src={deep}"])


def test_check_remote_urls_allowed_when_enabled(tmp_path: Path) -> None:
    guard = ArgumentGuard(tmp_path, allow_remote=True)
    assert guard.check(
        [
            "add",
            "deck.pptx",
            "/slide[1]",
            "--type",
            "picture",
            "--prop",
            "src=https://example.com/a.png",
        ]
    )


def test_check_dom_paths_are_not_treated_as_files(guard: ArgumentGuard) -> None:
    # "/tmp" exists on the server, but here it is a sheet address, not a file.
    assert guard.check(["get", "book.xlsx", "/tmp"])


@pytest.mark.parametrize("name", ["report.docx", "Q4 Report (final).pptx", "데이터.xlsx"])
def test_safe_workspace_name_accepts_plain_names(name: str) -> None:
    assert safe_workspace_name(name) == name


@pytest.mark.parametrize(
    "name", ["", ".", "..", "a/b.docx", "a\\b.docx", ".env", "~x.docx", "x\x00.docx"]
)
def test_safe_workspace_name_rejects_paths(name: str) -> None:
    with pytest.raises(OfficeArgumentError):
        safe_workspace_name(name)
