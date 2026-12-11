"""Topic and summary the runner returns with each reply, hidden from the chat (PD-29, PD-39, PD-44).

The runner only ever sees the pseudonymized conversation, so the block is split from the raw
output before tokens are restored: the summary is stored as pseudonymized text.
"""

import re

OPEN = "<pooka-meta>"
CLOSE = "</pooka-meta>"
_SUMMARY_LIMIT = 4000
_PREVIOUS_LIMIT = 1500
_TOPIC = re.compile(r"^\s*topic\s*:\s*(.*)$", re.IGNORECASE)
_SUMMARY = re.compile(r"^\s*summary\s*:\s*(.*)$", re.IGNORECASE)


def meta_instruction(previous_summary: str | None = None) -> str:
    """Instruction for the runner's system channel; the app removes the block from the reply."""
    previous = (previous_summary or "").strip()[:_PREVIOUS_LIMIT]
    lines = [
        "After your complete answer, append exactly one block at the very end, written in the"
        " user's language. The app hides this block from the user.",
    ]
    if previous:
        lines += ["Earlier summary of this conversation:", previous]
    lines += [
        OPEN,
        "topic: 2-4 words naming this conversation's subject, without person names or numbers",
        "summary: the whole conversation so far in at most 8 short lines; copy bracketed"
        " placeholders such as [P1#ab] exactly as written",
        CLOSE,
    ]
    return "\n".join(lines)


def _held_prefix(text: str, marker: str) -> int:
    """Length of the longest end of ``text`` that could start ``marker``."""
    for size in range(min(len(text), len(marker) - 1), 0, -1):
        if marker.startswith(text[-size:]):
            return size
    return 0


class MetaSplitter:
    """Stream filter that passes reply text through and keeps `<pooka-meta>` blocks aside.

    A block is held back from the moment it opens. When more reply text follows its close, the
    block is dropped if it reads as a topic/summary block (a live run answers several times, each
    ending with one) and released as ordinary text otherwise (the model quoted the tag). The last
    topic/summary block is the meta.
    """

    def __init__(self) -> None:
        self._buffer = ""
        self._state = "text"  # text | block | closed
        self._held = ""
        self._content = ""
        self._meta = ""

    def feed(self, chunk: str) -> str:
        self._buffer += chunk
        shown: list[str] = []
        while self._buffer:
            if self._state == "text":
                at = self._buffer.find(OPEN)
                if at >= 0:
                    shown.append(self._buffer[:at])
                    self._held = OPEN
                    self._content = ""
                    self._buffer = self._buffer[at + len(OPEN) :]
                    self._state = "block"
                    continue
                keep = _held_prefix(self._buffer, OPEN)
                shown.append(self._buffer[: len(self._buffer) - keep])
                self._buffer = self._buffer[len(self._buffer) - keep :]
                break
            if self._state == "block":
                at = self._buffer.find(CLOSE)
                if at >= 0:
                    self._content += self._buffer[:at]
                    self._held += self._buffer[: at + len(CLOSE)]
                    self._buffer = self._buffer[at + len(CLOSE) :]
                    self._state = "closed"
                    continue
                keep = _held_prefix(self._buffer, CLOSE)
                part = self._buffer[: len(self._buffer) - keep]
                self._content += part
                self._held += part
                self._buffer = self._buffer[len(self._buffer) - keep :]
                break
            stripped = self._buffer.lstrip()
            if not stripped:
                self._held += self._buffer
                self._buffer = ""
                break
            lead = self._buffer[: len(self._buffer) - len(stripped)]
            if any(parse_meta(self._content)):
                self._meta = self._content
            else:
                shown.append(self._held + lead)
            self._held = ""
            self._content = ""
            self._buffer = stripped
            self._state = "text"
        return "".join(shown)

    def finish(self) -> str:
        """Release held reply text; a final topic/summary block is kept as meta, never shown."""
        rest, self._buffer = self._buffer, ""
        if self._state == "text":
            return rest
        if self._state == "block":
            self._content += rest
            self._held += rest
        held, content = self._held, self._content
        self._state, self._held, self._content = "text", "", ""
        if any(parse_meta(content)):
            self._meta = content
            return ""
        if not content.strip():
            return ""
        # Not a topic/summary block: the model quoted the tag, so the text stays visible.
        return held

    @property
    def meta(self) -> str:
        return self._meta


def parse_meta(raw: str) -> tuple[str | None, str | None]:
    """``(topic, summary)`` from the hidden block text; either can be None."""
    topic: str | None = None
    summary_lines: list[str] = []
    in_summary = False
    for line in raw.splitlines():
        topic_match = _TOPIC.match(line)
        if topic_match and topic is None and not in_summary:
            topic = topic_match.group(1).strip() or None
            continue
        summary_match = _SUMMARY.match(line)
        if summary_match and not in_summary:
            in_summary = True
            first = summary_match.group(1).strip()
            if first:
                summary_lines.append(first)
            continue
        if in_summary:
            summary_lines.append(line.rstrip())
    summary = "\n".join(summary_lines).strip()[:_SUMMARY_LIMIT] or None
    return topic, summary
