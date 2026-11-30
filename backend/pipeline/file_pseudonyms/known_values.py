"""Load the pinned VeilKit matcher shipped with the desktop runtime."""

import json
import logging
import os
import sysconfig
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import import_module
from pathlib import Path
from typing import Protocol, cast

from .errors import FileProtectionError

OFFICE_SUFFIXES = frozenset({".docx", ".hwpx", ".xlsx"})
SCOPE_PREFIX = b"pooka-office-values-v1:"
SCOPE_ERROR = "이 방에서 가명 사본의 검사 정보를 확인할 수 없습니다."
RESIDUE_ERROR = "가명 사본에 이미 가린 원문이 남아 있습니다."
_COMMIT = "8dd79a70986f6e15f5db8ddc2a92af869746e9ff"
_WHEEL_SHA256 = "2c1c728bbd45803b9f0e5b859a5dad0c49b2e7d13b3c522b89f3e2838dbd6e3c"
_RELEASE_COMMIT = "806320c66a3bb8ad29d1ec5d0e52d99fc180e1fe"
_RELEASE_MODULE_SHA256 = "cc6a02cddcdeb5757469e513407f0122136926147c2cb6e92c1201811340b5a0"
_logger = logging.getLogger(__name__)


class Matcher(Protocol):
    def residues(self, text: str) -> tuple[tuple[int, int], ...]: ...


MatcherFactory = Callable[[Iterable[str]], Matcher]
Separators = tuple[tuple[int, int], ...]


def separator_views(
    text: str, separators: Separators
) -> Iterator[tuple[str, list[tuple[int, int]]]]:
    """Yield visible and compact text with a map back to XML text offsets."""
    for replacement in (" ", ""):
        pieces = []
        offsets = []
        cursor = 0
        for start, end in separators:
            if start < cursor:
                continue
            pieces.extend((text[cursor:start], replacement))
            offsets.extend((index, index + 1) for index in range(cursor, start))
            if replacement:
                offsets.append((start, end))
            cursor = end
        pieces.append(text[cursor:])
        offsets.extend((index, index + 1) for index in range(cursor, len(text)))
        yield "".join(pieces), offsets


def separated_spans(
    text: str, separators: Separators, scan: Callable[[str], Iterable[tuple[int, int]]]
) -> Iterable[tuple[int, int]]:
    if separators:
        for view, offsets in separator_views(text, separators):
            if view != text:
                for start, end in scan(view):
                    left, right = offsets[start][0], offsets[end - 1][1]
                    if left < right:
                        yield left, right


@dataclass
class OfficeScope:
    values: tuple[str, ...]
    links: dict[str, tuple[str, str, str]] = field(default_factory=dict)
    tokens: frozenset[str] = frozenset()
    generated_ids: dict[str, dict[str, str]] = field(default_factory=dict)


@lru_cache(maxsize=2)
def _load(manifest: str) -> MatcherFactory | None:
    if not manifest:
        _logger.info("Office file pseudonyms use the release matcher policy")
        return None
    path = Path(manifest).resolve()
    try:
        metadata = json.loads(path.read_text(encoding="utf-8"))
        commit, digest = metadata.get("commit"), metadata.get("sha256")
        release = (commit, metadata.get("moduleSha256")) == (
            _RELEASE_COMMIT,
            _RELEASE_MODULE_SHA256,
        )
        qualification = (
            (commit, digest) == (_COMMIT, _WHEEL_SHA256)
            and metadata.get("localOnly") is True
            and metadata.get("sourceKind") == "local-git"
        )
        if metadata.get("officeKnownValues") is not True or not (release or qualification):
            raise ValueError
        module = import_module("veilkit")
        purelib = Path(sysconfig.get_path("purelib")).resolve()
        locations = {path.parent / "veilkit"}
        if purelib.is_relative_to(path.parent / "python"):
            locations.add(purelib / "veilkit")
        if Path(module.__file__ or "").resolve().parent not in locations:
            raise ValueError
        factory = module.KnownValueMatcher
    except (OSError, ValueError, AttributeError, ImportError, TypeError):
        raise FileProtectionError(
            "검증용 VeilKit 패키지의 출처 또는 기능을 확인할 수 없습니다."
        ) from None
    _logger.info("Office file pseudonyms use VeilKit %s (%s)", commit, digest)
    return cast(MatcherFactory, factory)


def matcher_factory(suffix: str) -> MatcherFactory | None:
    if suffix.lower() in OFFICE_SUFFIXES:
        return _load(os.environ.get("POOKA_FILE_PSEUDONYMS_VEILKIT_MANIFEST", ""))
    return None
