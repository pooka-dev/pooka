"""Count raw Office package substring hits without emitting protected values."""

import io
import re
from collections.abc import Collection, Iterable, Sequence
from zipfile import ZipFile


def literal_hits(
    data: bytes, groups: Sequence[Collection[str]], tokens: Iterable[str]
) -> dict[str, list[int]]:
    with ZipFile(io.BytesIO(data)) as archive:
        payloads = [archive.comment]
        for info in archive.infolist():
            payloads.extend(
                (info.filename.encode(), info.extra, info.comment, archive.read(info))
            )
    codecs = ("utf-8", "utf-16-le", "utf-16-be")
    # Opaque token IDs can coincidentally contain short protected values.
    patterns = b"|".join(re.escape(token.encode(codec)) for token in tokens for codec in codecs)
    if patterns:
        split = re.compile(patterns).split
        payloads = [piece for payload in payloads for piece in split(payload) if piece]
    counts: dict[str, list[int]] = {}
    for codec in codecs:
        counts[codec] = []
        for group in groups:
            encoded = [term.encode(codec) for term in group]
            counts[codec].append(sum(any(value in piece for piece in payloads) for value in encoded))
    return counts
