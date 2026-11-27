"""Trusted local adapters for deterministic developer benchmarks."""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


def fingerprint(value: Any) -> str:
    """Pin a JSON projection without retaining input or output values in a report."""
    encoded = json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(encoded.encode()).hexdigest()


class Unavailable(Exception):
    """An optional benchmark runtime or required capability is missing."""


class FixtureMismatch(ValueError):
    """A local benchmark fixture differs from its registered synthetic data."""


@dataclass(frozen=True, slots=True)
class Variant:
    id: str
    prepare: Callable[[], Callable[[], Any]]
    packages: tuple[str, ...] = ()
    version: str | Callable[[], str] | None = None
    same_timing_scope: bool = True


@dataclass(frozen=True, slots=True)
class Workload:
    id: str
    timing_scope: str
    fixture_sha256: str
    operations: int
    expected: Any
    variants: tuple[Variant, ...]
