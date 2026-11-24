"""Validate officecli argument lists before they run.

The agent drives officecli with the same tokens a human would type after
``officecli`` (``["add", "deck.pptx", "/", "--type", "slide", ...]``). The
process runs without a shell and with the conversation workspace as its working
directory, so shell injection is not possible — what this module guards against
is the CLI reaching outside that workspace:

* only document verbs run (no ``install``, ``mcp``, ``skills``, ``watch`` …);
* every document / output / input file is a plain file name inside the
  workspace;
* property values cannot point officecli at a server file outside the
  workspace (officecli reads ``src=``, ``data=``, media and model values from
  local paths) and, unless enabled, cannot make the server fetch URLs.

Positional DOM paths such as ``/slide[1]/shape[2]`` are document addresses,
not file paths, and pass through untouched.
"""

import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from app.services.office.errors import OfficeArgumentError

DOCUMENT_EXTENSIONS = frozenset({".docx", ".xlsx", ".pptx"})

# Verbs the agent may run. Everything else (install, mcp, skills, plugins,
# watch, open/close/save — resident processes are disabled) is refused.
ALLOWED_VERBS = frozenset(
    {
        "help",
        "create",
        "view",
        "get",
        "query",
        "set",
        "add",
        "remove",
        "move",
        "swap",
        "raw",
        "raw-set",
        "add-part",
        "validate",
        "batch",
        "dump",
        "import",
        "merge",
    }
)

# Verbs whose first positional argument is the document.
_DOCUMENT_VERBS = ALLOWED_VERBS - {"help"}

# Items a `batch --commands` array may contain.
_BATCH_COMMANDS = frozenset(
    {
        "add",
        "set",
        "remove",
        "move",
        "swap",
        "get",
        "query",
        "view",
        "raw",
        "raw-set",
        "add-part",
        "validate",
        "meta",
    }
)

# Options that name a file the CLI reads or writes.
_FILE_OPTIONS = frozenset({"-o", "--out", "--save", "--input", "--file"})
# Options that would leave the sandbox (open a browser, read the server's stdin).
_BLOCKED_OPTIONS = frozenset({"--browser", "--stdin"})

# Batch-item fields that hold document addresses / XPath / XML, never files.
_DOM_FIELDS = frozenset(
    {
        "command",
        "op",
        "path",
        "path2",
        "parent",
        "to",
        "after",
        "before",
        "from",
        "selector",
        "xpath",
        "part",
        "type",
        "mode",
        "action",
        "xml",
        "find",
        "replace",
        "fields",
    }
)
# Batch-item / prop keys that always name a file (strict: workspace name only).
_STRICT_FILE_KEYS = frozenset({"out", "o", "save", "input", "file", "output"})

_URL_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")
_WINDOWS_DRIVE_RE = re.compile(r"^[a-zA-Z]:[\\/]")
_SAFE_NAME_RE = re.compile(r"^[^/\\\x00]+$")

MAX_ARGS = 400
MAX_ARG_CHARS = 200_000


def _refuse(message: str, **details: Any) -> OfficeArgumentError:
    return OfficeArgumentError(message=message, details=details or None)


def safe_workspace_name(name: str, *, extensions: Iterable[str] | None = None) -> str:
    """Return ``name`` if it is a plain file name inside the workspace.

    No directories, no traversal, no hidden files. ``extensions`` (lower-case,
    with dot) restricts the suffix.
    """
    if not isinstance(name, str) or not name or len(name) > 255:
        raise _refuse("File names must be 1-255 characters.", value=str(name)[:80])
    if not _SAFE_NAME_RE.match(name) or name in {".", ".."} or name.startswith((".", "~")):
        raise _refuse(
            f"'{name}' is not a plain workspace file name. Use a bare name such as report.docx "
            "(no folders, no leading dot or ~).",
            value=name,
        )
    if extensions is not None:
        suffix = Path(name).suffix.lower()
        allowed = sorted(extensions)
        if suffix not in allowed:
            raise _refuse(
                f"'{name}' must end with one of {', '.join(allowed)}.",
                value=name,
            )
    return name


def _looks_like_path(value: str) -> bool:
    return (
        value.startswith(("/", "~", "\\"))
        or bool(_WINDOWS_DRIVE_RE.match(value))
        or ".." in re.split(r"[\\/]", value)
    )


def _inside(workspace: Path, candidate: Path) -> bool:
    root = workspace.resolve()
    return candidate == root or root in candidate.parents


class ArgumentGuard:
    """Checks one officecli argument list against one workspace."""

    def __init__(self, workspace: Path, *, allow_remote: bool = False) -> None:
        self.workspace = workspace
        self.allow_remote = allow_remote

    # ------------------------------------------------------------------ values

    def check_value(self, value: str, *, key: str | None = None) -> None:
        """Refuse a property / field value that reaches outside the workspace."""
        if not isinstance(value, str) or not value:
            return
        if _URL_RE.match(value):
            scheme = value.split(":", 1)[0].lower()
            if scheme not in {"http", "https"}:
                raise _refuse(f"'{scheme}:' URLs are not allowed in document properties.", key=key)
            if not self.allow_remote:
                raise _refuse(
                    "Remote URLs are disabled on this server (OFFICE_ALLOW_REMOTE_RESOURCES=false). "
                    "Use a file from the workspace or a data: URI instead.",
                    key=key,
                )
            return
        if key is not None and key.lower() in _STRICT_FILE_KEYS:
            safe_workspace_name(value)
            return
        if "\n" in value or not _looks_like_path(value):
            return
        expanded = Path(value).expanduser()
        candidate = (self.workspace / expanded).resolve()
        if _inside(self.workspace, candidate):
            return
        # A path that leaves the workspace. Refuse when it names something real
        # (a file to read, or a directory to write into); text that merely
        # starts with "/" (e.g. "/ Q4 summary") does not resolve and passes.
        parent_exists = " " not in value and candidate.parent.exists()
        if candidate.exists() or parent_exists:
            raise _refuse(
                "Property values may only reference files inside the conversation workspace "
                "(use a bare file name such as logo.png).",
                key=key,
            )

    def _check_prop(self, raw: str) -> None:
        key, sep, value = raw.partition("=")
        if not sep:
            return  # officecli reports malformed props itself
        self.check_value(value, key=key.strip())

    # ------------------------------------------------------------------- batch

    def check_batch_items(self, raw_json: str) -> None:
        try:
            items = json.loads(raw_json)
        except json.JSONDecodeError as e:
            raise _refuse(f"--commands is not valid JSON: {e.msg} (line {e.lineno}).") from e
        if not isinstance(items, list):
            raise _refuse("--commands must be a JSON array of command objects.")
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                raise _refuse("Each batch item must be a JSON object.", index=index)
            command = str(item.get("command") or item.get("op") or "")
            if command not in _BATCH_COMMANDS:
                raise _refuse(
                    f"Batch item {index}: command '{command}' is not allowed. "
                    f"Allowed: {', '.join(sorted(_BATCH_COMMANDS))}.",
                    index=index,
                )
            for field, value in item.items():
                if field == "props":
                    if not isinstance(value, dict):
                        continue
                    for prop_key, prop_value in value.items():
                        self._check_nested(prop_value, key=str(prop_key))
                elif field not in _DOM_FIELDS:
                    self._check_nested(value, key=str(field))

    def _check_nested(self, value: Any, *, key: str) -> None:
        if isinstance(value, str):
            self.check_value(value, key=key)
        elif isinstance(value, list):
            for v in value:
                self._check_nested(v, key=key)
        elif isinstance(value, dict):
            for k, v in value.items():
                self._check_nested(v, key=str(k))

    # -------------------------------------------------------------------- args

    def check(self, args: list[str]) -> list[str]:
        """Validate ``args`` (without the leading ``officecli``); return them unchanged."""
        if not isinstance(args, list) or not args:
            raise _refuse(
                "Pass the officecli arguments as a non-empty list, e.g. ['view', 'a.docx', 'outline']."
            )
        if len(args) > MAX_ARGS:
            raise _refuse(
                f"Too many arguments (max {MAX_ARGS}). Use batch --commands for bulk edits."
            )
        for a in args:
            if not isinstance(a, str):
                raise _refuse("Every argument must be a string.")
            if len(a) > MAX_ARG_CHARS or "\x00" in a:
                raise _refuse("An argument is too long or contains a NUL byte.")

        if args[0] == "officecli":
            args = args[1:]
        verb = args[0] if args else ""
        if verb not in ALLOWED_VERBS:
            raise _refuse(
                f"'{verb}' is not an allowed officecli command. Allowed: {', '.join(sorted(ALLOWED_VERBS))}.",
                verb=verb,
            )
        if verb == "help":
            return args

        positionals: list[str] = []
        i = 1
        while i < len(args):
            token = args[i]
            if token in _BLOCKED_OPTIONS:
                raise _refuse(f"Option {token} is not available on this server.", option=token)
            option, eq, inline_value = (
                token.partition("=") if token.startswith("--") else (token, "", "")
            )
            takes_value = option in _FILE_OPTIONS or option in {"--prop", "--data", "--commands"}
            if takes_value:
                if eq:
                    value = inline_value
                else:
                    if i + 1 >= len(args):
                        raise _refuse(f"Option {option} needs a value.", option=option)
                    value = args[i + 1]
                    i += 1
                if option in _FILE_OPTIONS:
                    safe_workspace_name(value)
                elif option == "--prop":
                    self._check_prop(value)
                elif option == "--data":
                    if not value.lstrip().startswith(("{", "[")):
                        safe_workspace_name(value, extensions={".json"})
                elif option == "--commands":
                    self.check_batch_items(value)
            elif not token.startswith("-"):
                positionals.append(token)
            i += 1

        if verb in _DOCUMENT_VERBS:
            if not positionals:
                raise _refuse(f"'{verb}' needs a document file name, e.g. {verb} report.docx ...")
            safe_workspace_name(positionals[0], extensions=DOCUMENT_EXTENSIONS)
        if verb == "merge":
            if len(positionals) < 2:
                raise _refuse("merge needs a template and an output file name.")
            safe_workspace_name(positionals[1], extensions=DOCUMENT_EXTENSIONS)
        if verb == "import" and len(positionals) >= 3:
            safe_workspace_name(positionals[2], extensions={".csv", ".tsv", ".txt"})
        # `set`/`add` also accept bare key=value props after the path.
        for token in positionals[1:]:
            if "=" in token:
                self._check_prop(token)
        return args
