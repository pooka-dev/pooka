"""Attribute the fixed r4 unlabeled integer sample to the production rules."""

import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from pipeline.file_pseudonyms.excel_numbers import _is_driver_number, identifier_views


def contributions(value: str) -> set[str]:
    views, identifier = identifier_views(value)
    hits = set()
    if value.zfill(13) in views:
        hits.add("padded RRN")
    if _is_driver_number(value, labeled=False):
        hits.add("driver")
    for view in views:
        if not view.startswith("+82"):
            continue
        domestic = view[3:]
        if domestic.startswith("2"):
            group = "Seoul"
        elif domestic.startswith("10"):
            group = "010"
        elif domestic.startswith("1"):
            group = "legacy mobile"
        elif domestic.startswith(("50", "70", "80")):
            group = "service"
        else:
            group = "area"
        hits.add(group)
    assert identifier == bool(hits)
    return hits


def main() -> None:
    rng = random.Random(7)
    for _ in range(200):
        rng.randrange(10**9, 10**10)
    for length in (10, 11, 12):
        counts = Counter()
        for _ in range(5000):
            hits = contributions(str(rng.randrange(10 ** (length - 1), 10**length)))
            counts.update(hits)
            counts["overlap"] += len(hits) > 1
            counts["any"] += bool(hits)
        print(length, dict(sorted(counts.items())), f"{counts['any'] / 50:.2f}%")


if __name__ == "__main__":
    main()
