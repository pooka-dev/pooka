"""Score the original Unicode offsets against the actual serialized projection."""

import re
from collections import Counter

TOKEN = r"\[[A-Z]{1,13}[1-9][0-9]{0,5}#[0-9a-f]{2,12}\]"
TOKEN_RUN = re.compile(f"(?:{TOKEN})+")


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def coverage(original, projected):
    """Align unchanged literal text around one or more adjacent nonempty replacements."""
    masked = list(TOKEN_RUN.finditer(projected))
    literals = TOKEN_RUN.split(projected)
    if not original.startswith(literals[0]):
        return

    def align(index, cursor, ranges):
        if index == len(masked):
            if cursor == len(original):
                yield ranges
            return

        token_count = len(re.findall(TOKEN, masked[index][0]))
        literal = literals[index + 1]
        if index + 1 == len(masked):
            start = len(original) - len(literal)
            if start >= cursor + token_count and original.endswith(literal):
                yield [*ranges, (cursor, start)]
        else:
            start = original.find(literal, cursor + token_count)
            while start >= 0:
                yield from align(index + 1, start + len(literal), [*ranges, (cursor, start)])
                start = original.find(literal, start + 1)

    yield from align(0, len(literals[0]), [])


def span_status(span, ranges):
    start, end = span["start"], span["end"]
    covered = sum(max(0, min(end, right) - max(start, left)) for left, right in ranges)
    if span["category"] == "public":
        return "false_positive" if covered else "retained"
    if not covered:
        return "full_miss"
    return "masked" if covered == end - start else "partial_miss"


def measure(field, original, projected, *, offset=0):
    spans = [
        {**span, "start": span["start"] + offset, "end": span["end"] + offset}
        for span in field["spans"]
    ]
    verdicts = {
        tuple(span_status(span, ranges) for span in spans)
        for ranges in coverage(original, projected)
    }
    check(len(verdicts) == 1, f"{field['id']}: projection does not determine unique gold verdicts")
    return [
        {
            "field_id": field["id"],
            "span_id": span["id"],
            "kind": span["kind"],
            "category": span["category"],
            "status": status,
        }
        for span, status in zip(spans, verdicts.pop(), strict=True)
    ]


def summarize(spans):
    counts = {}
    for span in spans:
        statuses = counts.setdefault(span["kind"], Counter())
        statuses[span["status"]] += 1
    return dict(sorted(counts.items()))
