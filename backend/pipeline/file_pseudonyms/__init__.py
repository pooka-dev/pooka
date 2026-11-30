"""Byte-in, byte-out file pseudonyms. Trust in the supplied detector belongs to the caller."""

import re
import secrets
from bisect import bisect_right
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from uuid import uuid4

from pipeline.file_pseudonyms import hwpx_resave
from pipeline.file_pseudonyms.editor_terms import EditorTerms, forced_authors
from pipeline.file_pseudonyms.errors import FileProtectionError, unsupported
from pipeline.file_pseudonyms.excel_numbers import (
    FILE_TOKEN,
    NUMBER_TOKEN,
    NumberAction,
    NumericCell,
)
from pipeline.file_pseudonyms.excel_parts import ABS_PATH_FIELD, MAX_PATH_LENGTH, _path_values
from pipeline.file_pseudonyms.excel_path_terms import ExcelPathTerms
from pipeline.file_pseudonyms.formats import MAX_BYTES, EditorMetadata, Edits, Span, rewrite
from pipeline.file_pseudonyms.known_values import (
    RESIDUE_ERROR,
    SCOPE_ERROR,
    SCOPE_PREFIX,
    Matcher,
    OfficeScope,
    Separators,
    matcher_factory,
    separated_spans,
)
from pipeline.file_pseudonyms.office_links import LINK_ERROR, PLACEHOLDER, validate_target

TOKEN = FILE_TOKEN
RESERVED = re.compile(r"\[\s*file[ _-]*pii", re.IGNORECASE)
_XLSX_PATH_PREFIX = "pooka-xlsx-path-v1:"
XLSX_PATH_REFERENCE = re.compile(_XLSX_PATH_PREFIX + r"[0-9a-f]{32}")
OFFICE_SCOPE_REFERENCE = re.compile(SCOPE_PREFIX.decode("ascii") + r"[0-9a-f]{32}")
TEXT_KEYSET_REFERENCE = re.compile(r"pooka-veilkit-text-v1:([0-9a-f]{32})")
Detector = Callable[[str], Sequence[tuple[int, int]]]
TermCheck = Callable[[str], bool]
_MAX_VALUES = 8192
_MAX_TEXT = 400_000


@dataclass(frozen=True)
class Report:
    changed: int
    unresolved: int
    removed_parts: tuple[str, ...] = ()


class Vault:
    """A room-owned mapping. Ciphertext persistence and locking are app responsibilities."""

    def __init__(
        self,
        entries: dict[str, str] | None = None,
        *,
        excel_paths: dict[str, str] | None = None,
        office_scopes: dict[str, OfficeScope] | None = None,
        text_keysets: dict[str, tuple[str, ...]] | None = None,
    ) -> None:
        self.entries = dict(entries or {})
        self.excel_paths = dict(excel_paths or {})
        self.office_scopes = dict(office_scopes or {})
        self.text_keysets = dict(text_keysets or {})
        self._text_keyset_size = sum(map(len, self.text_keysets.values()))
        if (
            self._size() > _MAX_VALUES
            or any(
                not re.fullmatch(r"[0-9a-f]{32}", key)
                or not values
                or not all(isinstance(value, str) and value for value in values)
                or sum(map(len, values)) > _MAX_TEXT
                for key, values in self.text_keysets.items()
            )
            or any(
                not TOKEN.fullmatch(token) or not value or len(value) > _MAX_TEXT
                for token, value in self.entries.items()
            )
            or any(
                not XLSX_PATH_REFERENCE.fullmatch(reference)
                or not path
                or len(path) > MAX_PATH_LENGTH
                for reference, path in self.excel_paths.items()
            )
            or any(
                not OFFICE_SCOPE_REFERENCE.fullmatch(reference)
                or not all(isinstance(value, str) and value for value in scope.values)
                or sum(map(len, scope.values)) > _MAX_TEXT
                or sum(len(value) for record in scope.links.values() for value in record)
                > _MAX_TEXT
                or any(PLACEHOLDER.fullmatch(link) is None for link in scope.links)
                or any(token not in self.entries for token in scope.tokens)
                or not isinstance(scope.generated_ids, dict)
                or any(
                    not isinstance(kind, str)
                    or not isinstance(aliases, dict)
                    or any(
                        not isinstance(alias, str)
                        or not isinstance(original, str)
                        or not (1 <= len(alias) <= 17 and 1 <= len(original) <= 17)
                        for alias, original in aliases.items()
                    )
                    for kind, aliases in scope.generated_ids.items()
                )
                or sum(map(len, scope.generated_ids.values())) > _MAX_VALUES
                for reference, scope in self.office_scopes.items()
            )
        ):
            raise FileProtectionError("잘못된 복원 정보입니다.")
        scoped_tokens = self.scoped_tokens()
        self._by_value = {
            (number[1] if (number := NUMBER_TOKEN.fullmatch(token)) else "", value): token
            for token, value in self.entries.items()
            if token not in scoped_tokens
        }

    def put(self, value: str, *, number_kind: str = "") -> str:
        key = (number_kind, value)
        token = self._by_value.get(key)
        if token is None:
            self._check_capacity()
            qualifier = f"XLSX{number_kind}_" if number_kind else ""
            token = f"[FILE_PII_{qualifier}{uuid4().hex}]"
            self.entries[token] = value
            self._by_value[key] = token
        return token

    def has_shared_token(self, value: str) -> bool:
        return ("", value) in self._by_value

    def remember_excel_path(self, path: str) -> bytes:
        self._check_capacity()
        reference = _XLSX_PATH_PREFIX + uuid4().hex
        self.excel_paths[reference] = path
        return reference.encode("ascii")

    def _check_capacity(self) -> None:
        if self._size() >= _MAX_VALUES:
            raise FileProtectionError("방의 파일 복원 한도에 도달했습니다.")

    def _size(self) -> int:
        return (
            len(self.entries)
            + len(self.excel_paths)
            + len(self.office_scopes)
            + self._text_keyset_size
        )

    def remember_text_keyset(self, key: str, values: tuple[str, ...]) -> None:
        if values:
            if key in self.text_keysets or self._size() + len(values) > _MAX_VALUES:
                raise FileProtectionError("방의 파일 복원 한도에 도달했습니다.")
            self.text_keysets = {**self.text_keysets, key: values}
            self._text_keyset_size += len(values)

    def scoped_tokens(self) -> set[str]:
        return {token for scope in self.office_scopes.values() for token in scope.tokens}

    def remember_office_scope(self, scope: OfficeScope) -> bytes:
        self._check_capacity()
        reference = SCOPE_PREFIX + uuid4().hex.encode("ascii")
        self.office_scopes[reference.decode("ascii")] = scope
        return reference


def _office_comment(comment: bytes) -> tuple[str, bytes]:
    if not comment.startswith(SCOPE_PREFIX):
        return "", comment
    header, separator, inner = comment.partition(b"\n")
    reference = header.decode("ascii", errors="replace")
    if not separator or not OFFICE_SCOPE_REFERENCE.fullmatch(reference):
        raise FileProtectionError(SCOPE_ERROR)
    return reference, inner


def _excel_path_terms(comment: bytes, vault: Vault) -> ExcelPathTerms | None:
    if not comment.startswith(_XLSX_PATH_PREFIX.encode("ascii")):
        return None
    reference = comment.decode("ascii", errors="replace")
    path = vault.excel_paths.get(reference)
    if path is None:
        raise unsupported(ABS_PATH_FIELD)
    return ExcelPathTerms(_path_values(path))


def _verified_spans(text: str, detect: Detector) -> Iterable[tuple[int, int]]:
    cursor = 0
    for start, end in detect(text):
        if not cursor <= start < end <= len(text):
            raise FileProtectionError("개인정보 검사의 위치를 확인하지 못했습니다.")
        cursor = end
        yield start, end


def _office_forced_spans(
    text: str,
    editor_terms: EditorTerms | None,
    path_terms: ExcelPathTerms | None,
    has_protected_term: TermCheck | None,
    detect_structure: Detector | None,
) -> Iterable[Span]:
    if editor_terms is not None:
        yield from editor_terms.spans(text)
    if path_terms is not None:
        yield from path_terms.spans(text)
    if has_protected_term is not None and has_protected_term(text):
        if detect_structure is None:
            raise FileProtectionError(RESIDUE_ERROR)
        spans = list(_verified_spans(text, detect_structure))
        if not spans:
            raise FileProtectionError(RESIDUE_ERROR)
        yield from spans


def _office_value_spans(
    text: str,
    separators: Separators,
    known: Matcher,
    editor_terms: EditorTerms | None,
    path_terms: ExcelPathTerms | None,
    has_protected_term: TermCheck | None,
    detect_structure: Detector | None,
) -> Iterable[Span]:
    def scan_view(view: str) -> Iterable[Span]:
        yield from known.residues(view)
        yield from _office_forced_spans(
            view, editor_terms, path_terms, has_protected_term, detect_structure
        )

    yield from known.residues(text)
    yield from separated_spans(text, separators, scan_view)


def _spans_across_runs(
    text: str,
    detect: Detector,
    run_boundaries: tuple[int, ...],
    raw_spans: Sequence[Span] = (),
    *,
    view_boundaries: tuple[int, ...] = (),
) -> Iterable[tuple[int, int]]:
    if not run_boundaries and not raw_spans and not view_boundaries:
        return _verified_spans(text, detect)

    candidates = [*raw_spans, *_verified_spans(text, detect)]
    for boundaries in (run_boundaries, view_boundaries):
        if not boundaries:
            continue
        offset = 0
        # Joining runs can hide a boundary used by a detector, for example digits after &P.
        for limit in (*boundaries, len(text)):
            candidates.extend(
                (start + offset, end + offset)
                for start, end in _verified_spans(text[offset:limit], detect)
            )
            offset = limit

    return _merge_spans(candidates)


def _mask_plain_gaps(text: str, detected: Iterable[Span], detector: Detector) -> list[Span]:
    """Verification scans each gap between tokens in its new context."""
    protected = list(detected)
    if not protected:
        return protected
    pending = [(0, len(text), protected.copy(), 0)]
    while pending:
        cursor, limit, spans, depth = pending.pop()
        for start, end in [*spans, (limit, limit)]:
            if cursor < start:
                additional = [
                    (cursor + left, cursor + right)
                    for left, right in _verified_spans(text[cursor:start], detector)
                ]
                if additional:
                    if depth == 7:
                        # Bound repeated inference by protecting the entire remaining gap.
                        protected.append((cursor, start))
                    else:
                        protected.extend(additional)
                        pending.append((cursor, start, additional, depth + 1))
            cursor = end
    return sorted(protected)


def _check_size(data: bytes) -> None:
    if not data or len(data) > MAX_BYTES:
        raise FileProtectionError("파일이 비어 있거나 보호 크기 한도를 초과했습니다.")


def _skip_text(
    text: str,
    mutable: bool,
    *,
    run_boundaries: tuple[int, ...] = (),
    view_boundaries: tuple[int, ...] = (),
    raw_spans: Sequence[Span] = (),
    path_value: bool = True,
    number_token: bool = False,
    whole_value_views: tuple[str, ...] | None = None,
    separators: Separators = (),
    residue_only: bool = False,
    force_token: bool = False,
    hwpx_id: str = "",
) -> Edits:
    return []


def _merge_spans(spans: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start < merged[-1][1]:
            first, last = merged[-1]
            merged[-1] = (first, max(last, end))
        else:
            merged.append((start, end))
    return merged


def validate(data: bytes, suffix: str) -> None:
    """Validate the supported file representation before other local operations."""
    _check_size(data)
    rewrite(data, suffix, _skip_text)


def mask(
    data: bytes,
    suffix: str,
    *,
    detect: Detector,
    vault: Vault,
    detect_structure: Detector | None = None,
    has_protected_term: TermCheck | None = None,
    remove_xlsx_printer_settings: bool = True,
) -> tuple[bytes, Report]:
    """Mask editable content and reject protected values in immutable fields."""
    _check_size(data)
    factory = matcher_factory(suffix)
    known: Matcher | None = None
    values: set[str] = set()
    value_size = 0
    collecting = factory is not None
    scope: OfficeScope | None = None
    changed = 0
    inspected = 0
    working = Vault(
        vault.entries,
        excel_paths=vault.excel_paths,
        office_scopes=vault.office_scopes,
        text_keysets=vault.text_keysets,
    )
    removed_parts: tuple[str, ...] = ()
    editor_terms: EditorTerms | None = None
    path_terms: ExcelPathTerms | None = None
    path_reference = b""

    def record_metadata(metadata: EditorMetadata) -> None:
        nonlocal removed_parts, editor_terms, path_terms, path_reference
        removed_parts = tuple(metadata.removed_parts)
        values = forced_authors(
            metadata.removed_authors + metadata.core_authors, metadata.application
        )
        values.extend(value for value in metadata.account_ids if value)
        values.extend(metadata.revision_ids)
        if values or metadata.company:
            editor_terms = EditorTerms(values, company=metadata.company)
        if metadata.path_values is not None:
            path_terms = ExcelPathTerms(metadata.path_values)
            path_reference = working.remember_excel_path(metadata.path_values.paths[0])

    def write_xlsx_reference(comment: bytes) -> bytes:
        nonlocal path_terms
        if existing := _excel_path_terms(comment, working):
            if path_reference:
                raise unsupported(ABS_PATH_FIELD)
            path_terms = existing
            return comment
        return path_reference

    def check_input(text: str) -> None:
        nonlocal inspected
        inspected += len(text)
        if inspected > _MAX_TEXT:
            raise FileProtectionError("검사할 텍스트가 파일당 한도를 초과했습니다.")
        if RESERVED.search(text):
            raise FileProtectionError("문서에 예약된 파일 가명 표기가 있습니다.")

    def remember(text: str, spans: Iterable[Span]) -> None:
        nonlocal value_size
        for start, end in spans:
            original = text[start:end]
            if original and original not in values:
                value_size += len(original)
                if value_size > _MAX_TEXT:
                    raise FileProtectionError("검사할 원문이 파일당 한도를 초과했습니다.")
                values.add(original)

    def transform(
        text: str,
        mutable: bool,
        detector: Detector = detect,
        *,
        value: bool = True,
        check_known: bool = True,
        run_boundaries: tuple[int, ...] = (),
        view_boundaries: tuple[int, ...] = (),
        raw_spans: Sequence[Span] = (),
        path_value: bool = True,
        number_token: bool = False,
        whole_value_views: tuple[str, ...] | None = None,
        separators: Separators = (),
        residue_only: bool = False,
        force_token: bool = False,
        hwpx_id: str = "",
    ) -> Edits:
        nonlocal changed
        if not residue_only or known is not None:
            check_input(text)
        repeated = []
        if known is not None and value and check_known:
            repeated.extend(
                _office_value_spans(
                    text,
                    separators,
                    known,
                    editor_terms,
                    path_terms if path_value else None,
                    has_protected_term,
                    detect_structure,
                )
            )
        if repeated and not mutable:
            raise FileProtectionError(RESIDUE_ERROR)
        if residue_only:
            return []
        if path_value and path_terms is not None:
            if not mutable:
                path_terms.reject_residue(text)
            else:
                raw_spans = (*raw_spans, *path_terms.spans(text))
        edits = []
        direct = list(
            _spans_across_runs(text, detector, run_boundaries, view_boundaries=view_boundaries)
        )
        if collecting and mutable and not raw_spans:
            remember(text, direct)
        detected = _merge_spans([*direct, *raw_spans, *repeated])
        if value and editor_terms is not None:
            detected = _merge_spans([*detected, *editor_terms.spans(text)])
        if force_token:
            detected = [(0, len(text))]
            if collecting:
                remember(text, detected)
        if whole_value_views is not None:
            protected = bool(list(detected))
            for view in whole_value_views:
                check_input(view)
                view_spans = list(_verified_spans(view, detector))
                if collecting:
                    remember(view, view_spans)
                protected |= (
                    bool(view_spans)
                    or bool(editor_terms is not None and editor_terms.spans(view))
                    or bool(path_terms is not None and path_terms.spans(view))
                    or bool(known is not None and known.residues(view))
                )
            detected = [(0, len(text))] if protected else []
        if mutable and suffix.lower() in {".docx", ".hwpx"}:
            detected = _mask_plain_gaps(text, detected, detector)
            if collecting and not (force_token or whole_value_views is not None or raw_spans):
                remember(text, detected)
        for start, end in detected:
            if not mutable:
                raise FileProtectionError("안전하게 바꿀 수 없는 위치에 가릴 값이 있습니다.")
            # Each original run needs an independently restorable replacement.
            first = bisect_right(run_boundaries, start)
            last = bisect_right(run_boundaries, end - 1)
            for limit in (*run_boundaries[first:last], end):
                edits.append((start, limit, working.put(text[start:limit])))
                start = limit
                changed += 1
        return edits

    def inspect_structure(
        text: str,
        *,
        sequence: str | None = None,
        term_only: bool = False,
        value: bool = False,
        unrecognized: bool = False,
        exact: bool = False,
        path_value: bool = False,
        sensitive: bool = False,
        fixed_value: bool = False,
    ) -> None:
        nonlocal inspected
        if (
            (term_only or sequence is not None)
            and has_protected_term is not None
            and has_protected_term(text)
        ):
            raise FileProtectionError("안전하게 바꿀 수 없는 위치에 가릴 값이 있습니다.")
        if editor_terms is not None:
            if exact:
                editor_terms.reject_exact(text)
            elif value and (term_only or sequence is not None):
                editor_terms.reject_residue(text)
        if path_value and (term_only or sequence is not None) and path_terms is not None:
            path_terms.reject_residue(text)
        if term_only:
            check_input(text)
            if not fixed_value and value and known is not None and known.residues(text):
                raise FileProtectionError(RESIDUE_ERROR)
            return
        if sequence is not None and has_protected_term is not None:
            if not fixed_value and value and known is not None and known.residues(text):
                raise FileProtectionError(RESIDUE_ERROR)
            inspected += len(text) - len(sequence)
            text = sequence
        detector = detect if unrecognized else detect_structure or detect
        spans = ((0, len(text)),) if sensitive else ()
        transform(
            text,
            False,
            detector,
            value=value and not exact,
            path_value=path_value,
            raw_spans=spans,
            check_known=not fixed_value,
        )

    def number_protected(number: NumericCell) -> bool:
        matched = number.has_identifier
        for views, detector in (
            (number.rules, detect_structure or detect),
            (number.general, detect),
        ):
            for text in views:
                check_input(text)
                matched |= next(iter(_verified_spans(text, detector)), None) is not None
                if editor_terms is not None:
                    matched |= bool(editor_terms.spans(text))
                if path_terms is not None:
                    matched |= bool(path_terms.spans(text))
                if known is not None:
                    matched |= bool(known.residues(text))
        if collecting and matched and not number.cache:
            remember(number.raw, ((0, len(number.raw)),))
        return matched

    def transform_number(number: NumericCell) -> NumberAction | None:
        nonlocal changed
        matched = number_protected(number)
        if number.cache and (matched or number.opaque_display):
            changed += 1
            return NumberAction(clear_cache=True)
        if number.opaque_display:
            raise FileProtectionError("숫자 셀의 표시 서식을 검사할 수 없습니다.")
        if matched and not number.editable:
            raise FileProtectionError("안전하게 바꿀 수 없는 위치에 가릴 값이 있습니다.")
        if matched:
            changed += 1
            return NumberAction(
                token=working.put(number.raw, number_kind="N" if number.explicit else "D"),
                protected=number_protected,
            )
        return None

    def scan_header(text: str) -> Iterable[Span]:
        check_input(text)
        detected = _verified_spans(text, detect_structure or detect)
        if known is not None:
            detected = _merge_spans([*detected, *known.residues(text)])
        if path_terms is not None:
            detected = _merge_spans([*detected, *path_terms.spans(text)])
        if editor_terms is not None:
            return _merge_spans([*detected, *editor_terms.spans(text)])
        return detected

    def suspend_link(part: str, ident: str, target: str) -> str:
        nonlocal changed
        check_input(target)
        check_input(part)
        check_input(ident)
        validate_target(target)
        if scope is None:
            return target
        placeholder = "about:blank#pooka-link-" + uuid4().hex
        scope.links[placeholder] = (part, ident, target)
        changed += 1
        return placeholder

    def id_residue(value: str) -> bool:
        return known is not None and bool(known.residues(value))

    def allocate_ids(kind: str, ids: set[str]) -> dict[str, str]:
        nonlocal changed
        if scope is None:
            return {}
        relationship = kind.endswith(".rels")
        occupied = {value.upper() for value in ids}
        replacements = {}
        for original in sorted(ids):
            if not id_residue(original):
                continue
            for _ in range(64):
                if relationship:
                    alias = "R" + "".join(secrets.choice("ABCDEF") for _ in range(16))
                else:
                    alias = "7" + "".join(secrets.choice("ABCDEF") for _ in range(7))
                if (
                    alias not in occupied
                    and not id_residue(alias)
                    and not (has_protected_term is not None and has_protected_term(alias))
                    and not (editor_terms is not None and editor_terms.spans(alias))
                    and not (path_terms is not None and path_terms.spans(alias))
                ):
                    break
            else:
                raise FileProtectionError(RESIDUE_ERROR)
            replacements[original] = alias
            occupied.add(alias)
        if replacements:
            scope.generated_ids[kind] = {alias: old for old, alias in replacements.items()}
            changed += len(replacements)
        return replacements

    def render(reference: bytes = b"") -> bytes:
        return rewrite(
            data,
            suffix,
            transform,
            inspect_structure=inspect_structure,
            scan_header=scan_header,
            observe_editor_metadata=record_metadata,
            remove_xlsx_printer_settings=remove_xlsx_printer_settings,
            xlsx_comment=write_xlsx_reference,
            omit_excel_revision=True,
            transform_number=transform_number,
            write_office_comment=(lambda comment: reference + b"\n" + comment)
            if reference
            else None,
            remove_hwpx_preview_text=factory is not None,
            transform_link=suspend_link if factory is not None else None,
            rewrite_ids=allocate_ids if known is not None else None,
            id_residue=id_residue if known is not None else None,
        )

    try:
        if factory is not None:
            render()
            if editor_terms is not None:
                editor_terms.close()
                editor_terms = None
            working = Vault(
                vault.entries,
                excel_paths=vault.excel_paths,
                office_scopes=vault.office_scopes,
                text_keysets=vault.text_keysets,
            )
            working._by_value.clear()
            changed = inspected = 0
            path_terms = None
            path_reference = b""
            collecting = False
            known = factory(values)
            scope = OfficeScope(tuple(sorted(values)))
            result = render(working.remember_office_scope(scope))
            scope.tokens = frozenset(working.entries.keys() - vault.entries.keys())
            working._by_value = vault._by_value
        else:
            result = render()
        verify(
            result,
            suffix,
            detect=detect,
            vault=working,
            detect_structure=detect_structure,
            has_protected_term=has_protected_term,
            _editor_terms=editor_terms,
        )
    finally:
        if editor_terms is not None:
            editor_terms.close()
    vault.entries = working.entries
    vault._by_value = working._by_value
    vault.excel_paths = working.excel_paths
    vault.office_scopes = working.office_scopes
    return result, Report(changed, 0, removed_parts)


def verify(
    data: bytes,
    suffix: str,
    *,
    detect: Detector,
    vault: Vault,
    detect_structure: Detector | None = None,
    has_protected_term: TermCheck | None = None,
    _editor_terms: EditorTerms | None = None,
) -> None:
    """Reparse the exact candidate output and reject residual values and foreign tokens."""
    _check_size(data)
    factory = matcher_factory(suffix)
    known: Matcher | None = None
    scope: OfficeScope | None = None
    scope_reference = ""
    editor_terms = _editor_terms
    path_terms: ExcelPathTerms | None = None
    scoped_tokens = vault.scoped_tokens()

    def read_scope(comment: bytes) -> bytes:
        nonlocal known, scope_reference, scope
        scope_reference, inner = _office_comment(comment)
        if scope_reference:
            scope = vault.office_scopes.get(scope_reference)
            if scope is None or factory is None:
                if suffix.lower() == ".xlsx":
                    _excel_path_terms(inner, vault)
                raise FileProtectionError(SCOPE_ERROR)
            known = factory(scope.values)
        return inner

    def preserve_scope(comment: bytes) -> bytes:
        if scope_reference:
            return scope_reference.encode("ascii") + b"\n" + comment
        return comment

    def inspect_link(part: str, ident: str, target: str) -> str:
        record = scope.links.get(target) if scope is not None else None
        if not PLACEHOLDER.fullmatch(target) or record is None or record[:2] != (part, ident):
            raise FileProtectionError(LINK_ERROR)
        return target

    def recover_authors(metadata: EditorMetadata) -> None:
        nonlocal editor_terms
        if suffix.lower() == ".xlsx" and metadata.removed_parts:
            raise unsupported(metadata.removed_parts[0])
        if _editor_terms is None and metadata.core_authors:
            remaining = _MAX_TEXT

            def original(match: re.Match[str]) -> str:
                nonlocal remaining
                value = vault.entries.get(match[0], match[0])
                remaining -= len(value)
                if remaining < 0:
                    raise FileProtectionError("검사할 텍스트가 파일당 한도를 초과했습니다.")
                return value

            originals = [TOKEN.sub(original, value) for value in metadata.core_authors]
            if values := forced_authors(originals, metadata.application):
                editor_terms = EditorTerms(values)

    def read_xlsx_reference(comment: bytes) -> bytes:
        nonlocal path_terms
        path_terms = _excel_path_terms(comment, vault)
        return comment if path_terms is not None else b""

    def check_plain(
        text: str,
        detector: Detector,
        *,
        value: bool = True,
        run_boundaries: tuple[int, ...] = (),
        view_boundaries: tuple[int, ...] = (),
        path_value: bool = True,
        separators: Separators = (),
        check_known: bool = True,
        residue_only: bool = False,
    ) -> None:
        if (
            check_known
            and value
            and known is not None
            and any(
                _office_value_spans(
                    text,
                    separators,
                    known,
                    editor_terms,
                    path_terms if path_value else None,
                    has_protected_term,
                    detect_structure,
                )
            )
        ):
            raise FileProtectionError(RESIDUE_ERROR)
        if value and editor_terms is not None:
            editor_terms.reject_residue(text)
        if path_value and path_terms is not None:
            path_terms.reject_residue(text)
        if not residue_only:
            _inspect_plain(text, detector, run_boundaries, view_boundaries=view_boundaries)

    def inspect(
        text: str,
        mutable: bool,
        detector: Detector = detect,
        *,
        run_boundaries: tuple[int, ...] = (),
        view_boundaries: tuple[int, ...] = (),
        raw_spans: Sequence[Span] = (),
        path_value: bool = True,
        number_token: bool = False,
        whole_value_views: tuple[str, ...] | None = None,
        separators: Separators = (),
        residue_only: bool = False,
        force_token: bool = False,
        hwpx_id: str = "",
    ) -> Edits:
        if residue_only and known is None:
            return []

        def inspect_gap(start: int, end: int) -> None:
            boundaries = tuple(offset - start for offset in run_boundaries if start < offset < end)
            views = tuple(offset - start for offset in view_boundaries if start < offset < end)
            check_plain(
                text[start:end],
                detector,
                run_boundaries=boundaries,
                view_boundaries=views,
                path_value=path_value,
                residue_only=residue_only,
                separators=tuple(
                    (left - start, right - start)
                    for left, right in separators
                    if start <= left <= right <= end
                ),
            )

        if hwpx_id and not hwpx_resave.valid_id(
            vault.entries.get(text, ""), table=hwpx_id == "table"
        ):
            raise FileProtectionError("한컴 식별자의 복원 값을 확인하지 못했습니다.")
        if suffix.lower() == ".docx" and any(
            TOKEN.fullmatch(text[start:end]) is None for start, end in raw_spans
        ):
            raise FileProtectionError("파일 이름 필드의 가명 표기를 확인하지 못했습니다.")
        if force_token and TOKEN.fullmatch(text) is None:
            raise FileProtectionError("가명 사본에 원본 스타일 식별자가 있습니다.")
        for view in whole_value_views or ():
            check_plain(view, detector, path_value=path_value)
        cursor = 0
        for match in TOKEN.finditer(text):
            if (
                not mutable
                or match[0] not in vault.entries
                or bool(NUMBER_TOKEN.fullmatch(match[0])) != number_token
                or _crosses_boundary(match, run_boundaries)
            ):
                raise FileProtectionError("검사할 수 없는 가명 표기가 있습니다.")
            if (scope is not None and match[0] not in scope.tokens) or (
                scope is None and match[0] in scoped_tokens
            ):
                raise FileProtectionError(SCOPE_ERROR)
            inspect_gap(cursor, match.start())
            cursor = match.end()
        inspect_gap(cursor, len(text))
        return []

    def inspect_structure(
        text: str,
        *,
        sequence: str | None = None,
        term_only: bool = False,
        value: bool = False,
        unrecognized: bool = False,
        exact: bool = False,
        path_value: bool = False,
        sensitive: bool = False,
        fixed_value: bool = False,
    ) -> None:
        if (
            (term_only or sequence is not None)
            and has_protected_term is not None
            and has_protected_term(text)
        ):
            raise FileProtectionError("가명 사본에 가려지지 않은 값이 남아 있습니다.")
        if editor_terms is not None:
            if exact:
                editor_terms.reject_exact(text)
            elif value and (term_only or sequence is not None):
                editor_terms.reject_residue(text)
        if path_value and (term_only or sequence is not None) and path_terms is not None:
            path_terms.reject_residue(text)
        if term_only:
            if not fixed_value and value and known is not None and known.residues(text):
                raise FileProtectionError(RESIDUE_ERROR)
            return
        if sequence is not None and has_protected_term is not None:
            if not fixed_value and value and known is not None and known.residues(text):
                raise FileProtectionError(RESIDUE_ERROR)
            text = sequence
        if TOKEN.search(text):
            raise FileProtectionError("검사할 수 없는 가명 표기가 있습니다.")
        if sensitive:
            raise FileProtectionError("가명 사본에 가려지지 않은 값이 남아 있습니다.")
        detector = detect if unrecognized else detect_structure or detect
        if (
            not fixed_value
            and (value or unrecognized)
            and known is not None
            and known.residues(text)
        ):
            raise FileProtectionError(RESIDUE_ERROR)
        check_plain(
            text, detector, value=value and not exact, path_value=path_value, check_known=False
        )

    def scan_header(text: str) -> Iterable[Span]:
        cursor = 0
        for match in TOKEN.finditer(text):
            check_plain(text[cursor : match.start()], detect_structure or detect)
            cursor = match.end()
        check_plain(text[cursor:], detect_structure or detect)
        return ()

    def verify_number(number: NumericCell) -> None:
        if number.opaque_display:
            raise FileProtectionError("숫자 셀의 표시 서식을 검사할 수 없습니다.")
        if number.has_identifier:
            raise FileProtectionError("가명 사본에 가려지지 않은 값이 남아 있습니다.")
        for views, detector in (
            (number.rules, detect_structure or detect),
            (number.general, detect),
        ):
            for text in views:
                check_plain(text, detector)

    def inspect_preview(text: str) -> None:
        if scope_reference:
            raise FileProtectionError("가명 사본에 제거해야 할 한컴 미리보기가 남아 있습니다.")
        inspect(text, True, detect_structure or detect)

    try:
        result = rewrite(
            data,
            suffix,
            inspect,
            inspect_structure=inspect_structure,
            scan_header=scan_header,
            observe_editor_metadata=recover_authors,
            require_hwpx_id_map=True,
            inspect_preview=inspect_preview,
            xlsx_comment=read_xlsx_reference,
            omit_excel_revision=True,
            transform_number=verify_number,
            read_office_comment=read_scope,
            write_office_comment=preserve_scope,
            transform_link=inspect_link if factory is not None else None,
        )
    finally:
        if editor_terms is not None and _editor_terms is None:
            editor_terms.close()
    if result != data:
        # A stripped comment, extra field, trailing payload or uninspected metadata must
        # not turn an arbitrary uploaded document into an apparently verified original.
        raise FileProtectionError("검사한 형식의 가명 사본이 아닙니다. 새 가명 사본을 만드세요.")


def _inspect_plain(
    text: str,
    detect: Detector,
    run_boundaries: tuple[int, ...] = (),
    *,
    view_boundaries: tuple[int, ...] = (),
) -> None:
    if RESERVED.search(text) or any(
        _spans_across_runs(text, detect, run_boundaries, view_boundaries=view_boundaries)
    ):
        raise FileProtectionError("가명 사본에 가려지지 않은 값이 남아 있습니다.")


def _crosses_boundary(match: re.Match[str], run_boundaries: tuple[int, ...]) -> bool:
    return bisect_right(run_boundaries, match.start()) < bisect_right(
        run_boundaries, match.end() - 1
    )


def restore(data: bytes, suffix: str, *, vault: Vault) -> tuple[bytes, Report]:
    """Restore only exact tokens issued in the same room. Foreign and damaged tokens stay put."""
    _check_size(data)
    changed = 0
    unresolved = 0
    removed_parts: list[str] = []
    scope: OfficeScope | None = None

    def transform(
        text: str,
        mutable: bool,
        *,
        run_boundaries: tuple[int, ...] = (),
        view_boundaries: tuple[int, ...] = (),
        raw_spans: Sequence[Span] = (),
        path_value: bool = True,
        number_token: bool = False,
        whole_value_views: tuple[str, ...] | None = None,
        separators: Separators = (),
        residue_only: bool = False,
        force_token: bool = False,
        hwpx_id: str = "",
    ) -> Edits:
        nonlocal changed, unresolved
        if residue_only:
            return []
        unresolved += len(RESERVED.findall(TOKEN.sub("", text)))
        edits = []
        for match in TOKEN.finditer(text):
            value = vault.entries.get(match[0]) if mutable else None
            if value is None or _crosses_boundary(match, run_boundaries):
                unresolved += 1
            else:
                changed += 1
                edits.append((match.start(), match.end(), value))
        return edits

    def skip_header_edit() -> None:
        nonlocal changed, unresolved
        changed -= 1
        unresolved += 1

    def record_removals(metadata: EditorMetadata) -> None:
        removed_parts.extend(metadata.removed_parts)

    def read_scope(comment: bytes) -> bytes:
        nonlocal scope
        reference, inner = _office_comment(comment)
        scope = vault.office_scopes.get(reference)
        return inner

    def restore_link(part: str, ident: str, target: str) -> str:
        nonlocal changed, unresolved
        if not PLACEHOLDER.fullmatch(target):
            raise FileProtectionError(LINK_ERROR)
        if scope is None or (record := scope.links.get(target)) is None:
            unresolved += 1
            return target
        original_id = scope.generated_ids.get(part, {}).get(record[1], record[1])
        if (record[0], original_id) != (part, ident):
            unresolved += 1
            return target
        validate_target(record[2])
        changed += 1
        return record[2]

    def restore_ids(kind: str, ids: set[str]) -> dict[str, str]:
        nonlocal changed
        if scope is None:
            return {}
        mappings = scope.generated_ids.get(kind, {})
        replacements = {alias: mappings[alias] for alias in ids if alias in mappings}
        occupied = {value.upper() for value in ids - replacements.keys()}
        if any(original.upper() in occupied for original in replacements.values()):
            raise FileProtectionError("재생성한 문서 식별자를 복원할 수 없습니다.")
        changed += len(replacements)
        return replacements

    result = rewrite(
        data,
        suffix,
        transform,
        skip_header_edit=skip_header_edit,
        observe_editor_metadata=record_removals,
        require_hwpx_id_map=True,
        read_office_comment=read_scope,
        transform_link=restore_link if matcher_factory(suffix) is not None else None,
        rewrite_ids=restore_ids if matcher_factory(suffix) is not None else None,
    )
    _check_size(result)
    return result, Report(changed, unresolved, tuple(removed_parts))


__all__ = [
    "MAX_BYTES",
    "FileProtectionError",
    "Report",
    "Vault",
    "mask",
    "restore",
    "validate",
    "verify",
]
