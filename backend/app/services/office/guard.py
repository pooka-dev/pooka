"""Validate officecli argument lists before they run.

The agent drives officecli with the same tokens a human would type after
``officecli`` (``["add", "deck.pptx", "/", "--type", "slide", ...]``). The
process runs without a shell and with the conversation workspace as its working
directory, so shell injection is not possible — what this module guards against
is the CLI reaching outside that workspace.

The guard parses arguments the way officecli (System.CommandLine) does, with a
per-verb option table, and fails closed:

* only document verbs run (no ``install``, ``mcp``, ``skills``, ``watch`` …),
  and ``view`` only in text/HTML modes (no screenshot or PDF rendering);
* options not in the verb's table are refused; values are read from the next
  token or after ``=`` / ``:`` (``--out:x`` is the same as ``--out x``);
* every positional the verb treats as a file — and every file option — is a
  plain file name inside the workspace, and a verb gets no extra positionals;
* property values cannot point officecli at a server file outside the
  workspace (it reads ``src=``, ``data=``, media and model values from local
  paths), after stripping the whitespace officecli would ignore; URLs are
  refused unless enabled;
* ``batch`` items — inline or from a workspace ``--input`` file — get the same
  checks.

Positional DOM paths such as ``/slide[1]/shape[2]`` are document addresses,
not file paths, and pass through untouched.
"""

import html
import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Literal

from app.services.office.errors import OfficeArgumentError

DOCUMENT_EXTENSIONS = frozenset({".docx", ".xlsx", ".pptx"})

# How an option consumes its argument.
#   flag     — no value (an inline "=true"/"=false" is accepted)
#   value    — a value officecli never opens as a file (address, text, number)
#   file     — a workspace file name
#   csv      — a workspace .csv/.tsv/.txt file name
#   prop     — key=value property
#   data     — inline JSON or a workspace .json file (merge)
#   commands — inline batch JSON
#   input    — workspace file holding batch JSON (its content is checked too)
#   xml      — raw XML fragment
OptionKind = Literal["flag", "value", "file", "csv", "prop", "data", "commands", "input", "xml"]

_COMMON_OPTIONS: dict[str, OptionKind] = {
    "--json": "flag",
    "-h": "flag",
    "--help": "flag",
    "-?": "flag",
}

# Options per verb, from `officecli <verb> --help` (v1.0.163). Anything else is
# refused. Deliberately absent: view --browser/--grid/--render/--screenshot-*,
# import --stdin.
VERB_OPTIONS: dict[str, dict[str, OptionKind]] = {
    "create": {"--type": "value", "--force": "flag", "--locale": "value", "--minimal": "flag"},
    "view": {
        "--start": "value",
        "--end": "value",
        "--max-lines": "value",
        "--type": "value",
        "--limit": "value",
        "--cols": "value",
        "--page": "value",
        "-o": "file",
        "--out": "file",
        "--range": "value",
        "--page-count": "flag",
    },
    "get": {"--depth": "value", "--save": "file"},
    "query": {"--find": "value", "--compact": "flag", "--fields": "value"},
    "set": {"--prop": "prop", "--find": "value", "--replace": "value", "--force": "flag"},
    "add": {
        "--type": "value",
        "--from": "value",
        "--index": "value",
        "--after": "value",
        "--before": "value",
        "--prop": "prop",
        "--force": "flag",
    },
    "remove": {"--shift": "value", "--prop": "prop"},
    "move": {
        "--to": "value",
        "--index": "value",
        "--after": "value",
        "--before": "value",
        "--prop": "prop",
    },
    "swap": {},
    "raw": {"--start": "value", "--end": "value", "--cols": "value"},
    "raw-set": {"--xpath": "value", "--action": "value", "--xml": "xml"},
    "add-part": {"--type": "value"},
    "validate": {},
    "batch": {
        "--input": "input",
        "--commands": "commands",
        "--force": "flag",
        "--stop-on-error": "flag",
        "--best-effort": "flag",
    },
    "dump": {"--format": "value", "-o": "file", "--out": "file"},
    "import": {
        "--file": "csv",
        "--format": "value",
        "--delimiter": "value",
        "--decimal": "value",
        "--header": "flag",
        "--start-cell": "value",
    },
    "merge": {"--data": "data", "--force": "flag"},
}

ALLOWED_VERBS = frozenset({"help", *VERB_OPTIONS})

# Most positionals each verb takes (document first). `set`/`add` also take
# trailing key=value props, which are checked as properties.
_MAX_POSITIONALS = {
    "create": 1,
    "view": 2,
    "get": 2,
    "query": 2,
    "set": 2,
    "add": 2,
    "remove": 2,
    "move": 2,
    "swap": 3,
    "raw": 2,
    "raw-set": 2,
    "add-part": 2,
    "validate": 1,
    "batch": 1,
    "dump": 2,
    "import": 3,
    "merge": 2,
}
_TRAILING_PROPS_VERBS = frozenset({"set", "add"})
_READ_ONLY_VERBS = frozenset({"view", "get", "query", "raw", "validate", "dump"})

# `view` modes that only read the document and print text/HTML/SVG.
VIEW_MODES = frozenset({"text", "annotated", "outline", "stats", "issues", "html", "svg"})

# Items a batch may contain.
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

# Batch-item fields that hold document addresses / XPath / selectors, never files.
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
        "action",
        "find",
        "replace",
        "fields",
        "index",
        "depth",
        "compact",
        "dumpversion",
    }
)
# Keys that always name a file officecli writes or reads: workspace names only.
_STRICT_FILE_KEYS = frozenset({"out", "o", "save", "input", "file", "output"})
# Property keys officecli resolves as a local file / URL source. Any value of
# these that resolves outside the workspace is refused, existing or not.
_SOURCE_KEYS = frozenset(
    {
        "src",
        "path",
        "data",
        "source",
        "image",
        "picture",
        "media",
        "video",
        "audio",
        "model",
        "model3d",
        "glb",
        "poster",
        "icon",
        "fallback",
        "preview",
        "svg",
        "background",
        "bg",
        "imagefill",
        "fill",
    }
)
# `add --type diagram|flowchart` renders mermaid in a headless browser unless
# render=native; that browser loads attacker-written HTML from file://.
_DIAGRAM_TYPES = frozenset({"diagram", "flowchart"})
_SAFE_DIAGRAM_RENDER = frozenset({"native", "shapes"})

_SCHEME_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*):(.*)$", re.DOTALL)
_WINDOWS_DRIVE_RE = re.compile(r"^[a-zA-Z]:[\\/]")
_SAFE_NAME_RE = re.compile(r"^[^/\\\x00-\x1f\x7f]+$")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_XML_FORBIDDEN_RE = re.compile(r"file:|TargetMode|<!DOCTYPE|<!ENTITY", re.IGNORECASE)

MAX_ARGS = 400
MAX_ARG_CHARS = 200_000
MAX_INPUT_BYTES = 2 * 1024 * 1024


def _refuse(message: str, **details: Any) -> OfficeArgumentError:
    return OfficeArgumentError(message=message, details=details or None)


def safe_workspace_name(name: str, *, extensions: Iterable[str] | None = None) -> str:
    """Return ``name`` if it is a plain file name inside the workspace.

    No directories, no traversal, no hidden files, no control characters.
    ``extensions`` (lower-case, with dot) restricts the suffix.
    """
    if not isinstance(name, str) or not name or len(name) > 255:
        raise _refuse("File names must be 1-255 characters.", value=str(name)[:80])
    if (
        not _SAFE_NAME_RE.match(name)
        or name != name.strip()
        or name in {".", ".."}
        or name.startswith((".", "~", "@", "-"))
    ):
        raise _refuse(
            f"'{name}' is not a plain workspace file name. Use a bare name such as report.docx "
            "(no folders, no leading dot, ~, @ or -).",
            value=name,
        )
    if extensions is not None:
        suffix = Path(name).suffix.lower()
        allowed = sorted(extensions)
        if suffix not in allowed:
            raise _refuse(f"'{name}' must end with one of {', '.join(allowed)}.", value=name)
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


def _split_option(token: str) -> tuple[str, str | None]:
    """``--out:x`` / ``--out=x`` → (``--out``, ``x``); ``--out`` → (``--out``, None)."""
    match = re.match(r"^(--?[^=:]+)[=:](.*)$", token, re.DOTALL)
    if match:
        return match.group(1), match.group(2)
    return token, None


class ArgumentGuard:
    """Checks one officecli argument list against one workspace."""

    def __init__(self, workspace: Path, *, allow_remote: bool = False) -> None:
        self.workspace = workspace
        self.allow_remote = allow_remote
        # Set by check(): the document the command operates on, and whether
        # the verb may write to it.
        self.document: str | None = None
        self.mutates = False

    # ------------------------------------------------------------------ values

    def check_value(self, value: str, *, key: str | None = None) -> None:
        """Refuse a property / field value that reaches outside the workspace.

        Reading a file needs the file to exist, so for most keys a reference
        is refused when it resolves outside the workspace to something that
        exists. For keys officecli is known to open as sources, any outside
        reference is refused. Candidates are what officecli may see: the value
        trimmed, without control characters, and with ``scheme:`` prefixes
        such as ``image:`` peeled off.
        """
        if not isinstance(value, str) or not value:
            return
        k = (key or "").strip().lower()
        if "xml" in k:
            self._check_xml(value)
        for candidate in {value, value.strip(), _CONTROL_RE.sub("", value).strip()}:
            if not candidate:
                continue
            if k in _STRICT_FILE_KEYS:
                safe_workspace_name(candidate)
                continue
            self._check_reference(candidate, k)

    def _check_reference(self, text: str, key: str) -> None:
        for _ in range(4):  # peel nested prefixes such as image:file:/x
            match = _SCHEME_RE.match(text)
            if not match or _WINDOWS_DRIVE_RE.match(text):
                break
            scheme, rest = match.group(1).lower(), match.group(2)
            if scheme == "data":
                return
            if scheme in {"http", "https"} and rest.startswith("//"):
                if not self.allow_remote:
                    raise _refuse(
                        "Remote URLs are disabled on this server (OFFICE_ALLOW_REMOTE_RESOURCES=false). "
                        "Use a file from the workspace or a data: URI instead.",
                        key=key,
                    )
                return
            if scheme == "file" or rest.lstrip().startswith("//"):
                raise _refuse(
                    f"'{scheme}:' references are not allowed in document properties.", key=key
                )
            text = rest.strip()
        if not text or not _looks_like_path(text):
            return
        resolved = (self.workspace / Path(text).expanduser()).resolve()
        if _inside(self.workspace, resolved):
            return
        # DOM addresses such as /slide[2] (slide-jump links, connector ends)
        # do not exist on disk and pass for ordinary keys.
        if key in _SOURCE_KEYS or resolved.exists():
            raise self._outside(key)

    @staticmethod
    def _outside(key: str | None) -> OfficeArgumentError:
        return _refuse(
            "Property values may only reference files inside the conversation workspace "
            "(use a bare file name such as logo.png). Text values must not start with '/' or '~' "
            "followed by a path outside it.",
            key=key,
        )

    def _check_prop(self, raw: str, collected: dict[str, str] | None = None) -> None:
        key, sep, value = raw.partition("=")
        if not sep:
            return  # officecli reports malformed props itself
        if collected is not None:
            collected[key.strip().lower()] = value
        self.check_value(value, key=key)

    @staticmethod
    def _check_xml(xml: str) -> None:
        for text in (xml, html.unescape(xml)):
            if _XML_FORBIDDEN_RE.search(text):
                raise _refuse("Raw XML may not contain file: URIs, external relationships or DTDs.")

    @staticmethod
    def _check_diagram(item_type: str | None, props: dict[str, str]) -> None:
        if (item_type or "").strip().lower() not in _DIAGRAM_TYPES or "runxml" in props:
            return
        if props.get("render", "").strip().lower() not in _SAFE_DIAGRAM_RENDER:
            raise _refuse(
                "Diagrams use the built-in renderer here: add render=native "
                "(e.g. --prop render=native). Browser rendering is disabled."
            )

    # ------------------------------------------------------------------- batch

    def check_batch_items(self, raw_json: str) -> None:
        try:
            items = json.loads(raw_json)
        except json.JSONDecodeError as e:
            raise _refuse(f"Batch commands are not valid JSON: {e.msg} (line {e.lineno}).") from e
        if not isinstance(items, list):
            raise _refuse("Batch commands must be a JSON array of command objects.")
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                raise _refuse("Each batch item must be a JSON object.", index=index)
            self._check_batch_item(index, item)

    def _check_batch_item(self, index: int, item: dict[str, Any]) -> None:
        # officecli matches field names case-insensitively (BatchTypes.cs).
        fields = [(str(name).lower(), value) for name, value in item.items()]
        lowered = dict(fields)
        command = str(lowered.get("command") or lowered.get("op") or "").strip().lower()
        if command not in _BATCH_COMMANDS:
            raise _refuse(
                f"Batch item {index}: command '{command}' is not allowed. "
                f"Allowed: {', '.join(sorted(_BATCH_COMMANDS))}.",
                index=index,
            )
        if command == "view" and str(lowered.get("mode", "")).strip().lower() not in VIEW_MODES:
            raise _refuse(
                f"Batch item {index}: view mode must be one of {', '.join(sorted(VIEW_MODES))}.",
                index=index,
            )
        props: dict[str, str] = {}
        for name, value in fields:
            if name == "props":
                self._check_batch_props(index, value, props)
            elif "xml" in name:
                if isinstance(value, str):
                    self._check_xml(value)
            elif name == "mode" or name in _DOM_FIELDS:
                continue
            else:
                self._check_nested(value, key=name)
        if command == "add":
            self._check_diagram(str(lowered.get("type") or ""), props)

    def _check_batch_props(self, index: int, value: Any, collected: dict[str, str]) -> None:
        # officecli accepts {"k": "v"} and ["k=v", ...] (LenientStringDictionaryConverter).
        if value is None:
            return
        if isinstance(value, dict):
            for prop_key, prop_value in value.items():
                if isinstance(prop_value, str):
                    collected[str(prop_key).strip().lower()] = prop_value
                self._check_nested(prop_value, key=str(prop_key))
        elif isinstance(value, list):
            for entry in value:
                if not isinstance(entry, str):
                    raise _refuse(f'Batch item {index}: props entries must be "key=value" strings.')
                self._check_prop(entry, collected)
        else:
            raise _refuse(
                f'Batch item {index}: props must be an object or a list of "key=value" strings.'
            )

    def _check_nested(self, value: Any, *, key: str) -> None:
        if isinstance(value, str):
            self.check_value(value, key=key)
        elif isinstance(value, list):
            for v in value:
                self._check_nested(v, key=key)
        elif isinstance(value, dict):
            for k, v in value.items():
                self._check_nested(v, key=str(k))

    def _check_input_file(self, name: str) -> None:
        safe_workspace_name(name)
        path = self.workspace / name
        if not path.is_file():
            return  # officecli reports the missing file
        if path.is_symlink() or path.stat().st_size > MAX_INPUT_BYTES:
            raise _refuse("The --input file must be a regular workspace file under 2 MB.")
        self.check_batch_items(path.read_text(encoding="utf-8", errors="replace"))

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

        options = {**_COMMON_OPTIONS, **VERB_OPTIONS[verb]}
        positionals: list[str] = []
        props: dict[str, str] = {}
        add_type: str | None = None
        i = 1
        while i < len(args):
            token = args[i]
            if token == "--" or token.startswith("@"):
                raise _refuse(f"'{token}' is not supported here (no response files or '--').")
            if token.startswith("-") and len(token) > 1 and not re.match(r"^-\d", token):
                name, inline = _split_option(token)
                kind = options.get(name)
                if kind is None:
                    raise _refuse(
                        f"Option {name} is not available for '{verb}' here. "
                        f"Allowed: {', '.join(sorted(options)) or '(none)'}. Run ['help', ...] for details.",
                        option=name,
                    )
                if kind == "flag":
                    if inline is not None and inline.lower() not in {"true", "false"}:
                        raise _refuse(f"Option {name} takes no value.", option=name)
                    i += 1
                    continue
                if inline is not None:
                    value = inline
                else:
                    if i + 1 >= len(args):
                        raise _refuse(f"Option {name} needs a value.", option=name)
                    value = args[i + 1]
                    i += 1
                if kind == "prop":
                    self._check_prop(value, props)
                else:
                    self._check_option(kind, value)
                if name == "--type":
                    add_type = value
            else:
                positionals.append(token)
            i += 1

        self._check_positionals(verb, positionals, props)
        if verb == "add":
            self._check_diagram(add_type, props)
        return args

    def _check_option(self, kind: OptionKind, value: str) -> None:
        if kind == "file":
            safe_workspace_name(value)
        elif kind == "csv":
            safe_workspace_name(value, extensions={".csv", ".tsv", ".txt"})
        elif kind == "prop":
            self._check_prop(value)
        elif kind == "data":
            if not value.lstrip().startswith(("{", "[")):
                safe_workspace_name(value, extensions={".json"})
        elif kind == "commands":
            self.check_batch_items(value)
        elif kind == "input":
            self._check_input_file(value)
        elif kind == "xml":
            self._check_xml(value)
        # "value" options (--type, --xpath, --find, --range, …) are document
        # addresses, text or numbers; officecli never opens them as files.

    def _check_positionals(self, verb: str, positionals: list[str], props: dict[str, str]) -> None:
        if not positionals:
            raise _refuse(f"'{verb}' needs a document file name, e.g. {verb} report.docx ...")
        safe_workspace_name(positionals[0], extensions=DOCUMENT_EXTENSIONS)
        self.document = positionals[0]
        self.mutates = verb not in _READ_ONLY_VERBS
        limit = _MAX_POSITIONALS[verb]
        extra = positionals[limit:]
        if extra:
            if verb not in _TRAILING_PROPS_VERBS or any("=" not in t for t in extra):
                raise _refuse(
                    f"Too many arguments for '{verb}': {' '.join(extra)[:120]}. "
                    "Pass options with their -- names; see ['help', ...].",
                )
            for token in extra:
                self._check_prop(token, props)
        if (
            verb == "view"
            and len(positionals) > 1
            and positionals[1].strip().lower() not in VIEW_MODES
        ):
            raise _refuse(
                f"view mode '{positionals[1]}' is not available here. Use one of {', '.join(sorted(VIEW_MODES))}."
            )
        if verb == "merge":
            if len(positionals) < 2:
                raise _refuse("merge needs a template and an output file name.")
            safe_workspace_name(positionals[1], extensions=DOCUMENT_EXTENSIONS)
        if verb == "import" and len(positionals) >= 3:
            safe_workspace_name(positionals[2], extensions={".csv", ".tsv", ".txt"})
