"""Use the explicitly staged VeilKit Office qualification wheel."""

import json
import logging
import os
import sysconfig
from collections.abc import Callable, Iterable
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
_logger = logging.getLogger(__name__)


class Matcher(Protocol):
    def residues(self, text: str) -> tuple[tuple[int, int], ...]: ...


MatcherFactory = Callable[[Iterable[str]], Matcher]


@dataclass
class OfficeScope:
    values: tuple[str, ...]
    links: dict[str, tuple[str, str, str]] = field(default_factory=dict)
    tokens: frozenset[str] = frozenset()


@lru_cache(maxsize=2)
def _load(manifest: str) -> MatcherFactory | None:
    if not manifest:
        _logger.info("Office file pseudonyms use the release matcher policy")
        return None
    path = Path(manifest).resolve()
    try:
        metadata = json.loads(path.read_text(encoding="utf-8"))
        if (
            metadata.get("commit") != _COMMIT
            or metadata.get("sha256") != _WHEEL_SHA256
            or metadata.get("officeKnownValues") is not True
            or metadata.get("localOnly") is not True
            or metadata.get("sourceKind") != "local-git"
        ):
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
    _logger.info("Office file pseudonyms use VeilKit qualification %s (%s)", _COMMIT, _WHEEL_SHA256)
    return cast(MatcherFactory, factory)


def matcher_factory(suffix: str) -> MatcherFactory | None:
    if suffix.lower() in OFFICE_SUFFIXES:
        return _load(os.environ.get("POOKA_FILE_PSEUDONYMS_VEILKIT_MANIFEST", ""))
    return None
