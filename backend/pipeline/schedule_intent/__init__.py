"""Recognize a Korean recurring request locally and return a recurrence for preview."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from unicodedata import normalize

_WEEKDAYS = "월화수목금토일"
_SPOKEN_HOURS = (
    "",
    "한",
    "두",
    "세",
    "네",
    "다섯",
    "여섯",
    "일곱",
    "여덟",
    "아홉",
    "열",
    "열한",
    "열두",
)
_JS_WS_CHARS = (
    "\t\n\v\f\r \xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"
    "\u2028\u2029\u202f\u205f\u3000\ufeff"
)
_JS_WS_CLASS = r"[\t\n\v\f\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]"
_JS_NWS_CLASS = r"[^\t\n\v\f\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]"


def _js_re(pattern: str) -> re.Pattern[str]:
    """Compile a regex whose \\s and \\S match ECMAScript /u whitespace identically."""
    return re.compile(pattern.replace(r"\s", _JS_WS_CLASS).replace(r"\S", _JS_NWS_CLASS))


_CADENCE = _js_re(
    r"(?<!\w)(?:매일|날마다|매주\s*(?P<weekly>[월화수목금토일])요일(?:마다)?|"
    r"(?P<every>[월화수목금토일])요일마다)(?:에)?(?=\s|,|$)"
)
_INTERVAL = _js_re(
    r"(?<!\w)(?:매\s*)?(?P<count>[0-9]{1,6})\s*분(?:마다|\s*간격으로)(?=\s|[,.;!?]|$)"
)
_CLOCK = _js_re(
    r"(?<!\w)(?:(?P<period>오전|오후|아침|저녁)\s*)?"
    r"(?P<hour>[0-9]{1,2}|열한|열두|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*"
    r"(?::\s*(?P<colon>[0-9]{2})|시(?:\s*(?:(?P<minutes>[0-9]{1,2})\s*분|(?P<half>반)))?)"
    r"(?:에)?(?=$|\s|[,.;!?])"
)
_CLOCK_ANY = _js_re(
    r"(?<!\w)(?:(?:오전|오후|아침|저녁)\s*)?"
    r"(?:[0-9]{1,2}|열한|열두|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*"
    r"(?::\s*[0-9]{2}|시(?:\s*(?:[0-9]{1,2}\s*분|반))?)"
    r"(?:에도|에만|에서|에|로|부터|까지|쯤|전|후)?(?=$|\s|[,.;!?])"
)
_QUOTED_RECORD = _js_re(r"^(?:예시|예문|기록|이전 요청|과거 요청|대화 기록)\s*:")
_RELATIVE_DAY = _js_re(r"^(?:오늘|내일|모레)\s+")
# Korean allows the once-only modifier before or after the object.
_ONCE = _js_re(r"(?<!\S)(?:딱\s*)?한\s*번(?:만)?(?=\s|$)")
_ALARM_REGISTRATION = (
    r"(?:알림|알람)(?:을)?\s*(?:예약(?:을)?\s*(?:등록|설정)?|등록|설정)"
    r"(?:해\s*)?(?:줘|주세요|줄래요)?[.!?。]*$"
)
_REGISTER_ALARM = _js_re(_ALARM_REGISTRATION)
_DIRECT_COMMAND = _js_re(r"(?:줘|주세요|줄래요)[.!?。]*$")
_ALARM_ACTION = _js_re(
    r"(?:알림|알람)(?:을|를)?\s*(?:울려|보내|걸어|설정해|등록해)\s*(?:줘|주세요|줄래요)[.!?。]*$"
)
_REMINDER_COMMAND = _js_re(
    r"(?:(?:(?:알림|알람)(?:을)?\s*)?(?:알려|보내|예약해|설정해|걸어)"
    r"|[\w-][\w -]{0,79}\s+(?:알림|알람)(?:을)?\s*(?:보내|걸어)"
    r"|(?:[\w-][\w -]{0,78}[ \t])?(?:시작|종료|마감)(?:을|를)?\s*알려)"
    r"\s*(?:줘|주세요|줄래요)[.!?。]*$"
    r"|(?:[\w-][\w -]{0,79}\s+)?" + _ALARM_REGISTRATION
)
_RESERVATION = _js_re(
    r"(?<!\w)예약(?:을)?\s*(?:(?:등록|설정)\s*)?(?:해\s*)?(?:줘|주세요|줄래요)?[.!?。]*$"
)
_TASK = _js_re(
    r"(?:알려|올려|확인해|실행해|점검해|보내|정리해|찾아|걸어|요약해|검토해|수정해|고쳐|바꿔|업데이트해|"
    r"써|작성해|분석해|번역해|만들어|추천해)\s*(?:줘|주세요|줄래요)[.!?。]*$"
)
_BODY_CONFLICT_ACTION = _js_re(
    r"(?:바꿔|변경|실행|추가|예약|스케줄|"
    r"(?:알려|올려|확인해|점검해|보내|정리해|찾아|걸어|요약해|검토해|수정해|고쳐|업데이트해|"
    r"써|작성해|분석해|번역해|만들어|추천해)\s*(?:줘|주세요|줄래요))"
)
_NOT_REQUEST = _js_re(
    r"(?:(?:예약|스케줄|알림|알람|등록|설정|반복|자동|실행)(?:을|를|은|는|으로)?\s*"
    r"(?:하지\s*(?:마|말|않)|안\s*해|취소|해제|삭제|조회|중지|꺼|끄)|"
    r"(?:알림|알람|예약|스케줄).{0,24}(?:하는|하는지|되는)\s*(?:법|방법)|"
    r"예약(?:된|\s*(?:방법|가능)|할\s*수))"
)
_OTHER_CADENCE = _js_re(
    r"(?:격주(?:로|마다|에)?|평일(?:마다|에)?|주말(?:마다|에)?|"
    r"(?:매월|매달|매년)(?:마다|에)?|하루\s?걸러(?:서)?|한\s?번만|"
    r"(?:이번|다음)\s?주|"
    r"(?<!\w)[월화수목금토일]요일"
    r"(?:와|과|이랑|랑|하고|이나|나|\s?[,·/&+~\u2013-]|\s(?:와|과|이랑|랑|하고|이나|나|및|또는|혹은|그리고))?|"
    r"(?<!\w)[월화수목금토일](?:\s?[,·/&+~\u2013-]|\s(?:와|과|및|또는|혹은|그리고)))\s?$"
)
_OTHER_CADENCE_ANY = _js_re(
    r"(?<!\w)(?:격주(?:로|마다|에)?|평일(?:마다|에)?|주말(?:마다|에)?|"
    r"(?:매월|매달|매년)(?:마다|에)?|하루\s*걸러(?:서)?|한\s*번만)(?!\w)"
)
_AFTER_TIMING = _js_re(
    r"(?:또는|혹은|아니면|이후|이전|부터|까지|사이|이내|쯤|무렵|전후)(?:에|로|는)?(?=\s|$)"
)
_SCHEDULING_COMMAND = _js_re(
    r"(?:예약(?:을)?\s*(?:(?:등록|설정)\s*)?(?:해\s*(?:줘|주세요|줄래요)|등록|설정)"
    r"|(?:예약|스케줄)(?:을|로)?\s*(?:잡아|걸어)\s*(?:줘|주세요|줄래요))[.!?。]*$"
)
_CADENCE_PREFIX = _js_re(r"^(?:매일|날마다|매주|격주|평일|주말|매월|매달|매년)")
_LEADING_INTERVAL = _js_re(r"^(?:매\s*)?[0-9]+\s*분(?:마다|\s*간격으로)(?:에)?(?=\s|[,.;!?]|$)")
_LEADING_COMMAS = _js_re(r"^(?:,\s*)+")
_WS_RUN = _js_re(r"\s+")
_REF_PREFIX = _js_re(r"^(?:이걸|이것을)\s+")
_LINE_BREAK = re.compile(r"\r\n|[\n\r\u2028\u2029]")
_OPEN_FENCE = re.compile(r"^[ \t]*(`{3,})([^`\n]*)$")
_CLOSE_FENCE = re.compile(r"^[ \t]*(`{3,})[ \t]*$")
_DAY_EXCEPTION = _js_re(
    r"(?<!\w)(?:주말|평일|공휴일|휴일|[월화수목금토일]요일)(?:은|는|을|를)?\s*"
    r"(?:제외|빼|건너|에만|만\s*(?:포함|빼))"
)
_QUOTE = re.compile(r"\"[^\"]*\"|'[^']*'|`[^`]*`|\u201c[^\u201d]*\u201d|\u2018[^\u2019]*\u2019")
_DESCRIBES_TASK_SUBJECT = _js_re(r"[가-힣]+(?:는|던|하는지|되는지)(?=\s|$)")
_IMMEDIATE = _js_re(r"(?<!\w)(?:지금(?:만)?|당장|오늘만|이번\s*한\s*번(?:만)?|한\s*번만)(?!\w)")
_REFERENTIAL_CORE = _js_re(
    r"^(?:이걸|이것을|방금\s*(?:요청|한\s*거|작업|내용)(?:을|를)?|위\s*(?:작업|요청|내용)(?:을|를)?|직전\s*(?:요청|작업)(?:을|를)?)$"
)
_STRIP_RESERVATION_TAIL = _js_re(
    r"(?:^|\s)(?:예약(?:을)?(?:\s?(?:등록|설정))?(?:\s?해)?(?:\s?(?:줘|주세요|줄래요))?"
    r"|(?:예약|스케줄)(?:을|로)?\s?(?:잡아|걸어)\s?(?:줘|주세요|줄래요))[.!?。]*$"
)


@dataclass(frozen=True, slots=True)
class ScheduleIntent:
    interval_minutes: int = 1440
    at_time: str | None = None
    weekday: int | None = None


def _split_lines(text: str) -> list[str]:
    return _LINE_BREAK.split(text)


def _trim(text: str) -> str:
    return text.strip(_JS_WS_CHARS)


def _clock_value(match: re.Match[str]) -> str | None:
    period = match["period"]
    hour_text = match["hour"]
    hour = int(hour_text) if hour_text.isascii() else _SPOKEN_HOURS.index(hour_text)
    minute = 30 if match["half"] else int(match["colon"] or match["minutes"] or "0")
    if minute > 59 or (period and not 1 <= hour <= 12) or hour > 23:
        return None
    if period:
        hour = hour % 12 + (12 if period in {"오후", "저녁"} else 0)
    return f"{hour:02}:{minute:02}"


def _direct_timing(request: str, start: int, end: int, explicit: bool) -> bool:
    prefix, task = request[:start], request[end:].lstrip(_JS_WS_CHARS)
    collapsed_prefix = _WS_RUN.sub(" ", prefix)
    if _OTHER_CADENCE.search(collapsed_prefix) or task.startswith((".", ";", "!", "?")):
        return False
    task = _LEADING_COMMAS.sub("", task)
    # “Every five minutes” may describe the events in a question instead of when to run it.
    if _AFTER_TIMING.match(task) or _IMMEDIATE.search(task) or _DESCRIBES_TASK_SUBJECT.match(task):
        return False
    # Implicit requests lead with timing, optionally after a reference to the current task.
    return explicit or _trim(prefix) in {"", "이걸", "이것을"}


def _recognize_single_line(text: str) -> ScheduleIntent | None:
    if len(text) > 2048:
        return None
    request = _trim(_QUOTE.sub(" ", _trim(normalize("NFKC", text))))
    if not request or request.startswith(">") or _QUOTED_RECORD.match(request):
        return None
    explicit = bool(
        _RESERVATION.search(request)
        or _SCHEDULING_COMMAND.search(request)
        or _REGISTER_ALARM.search(request)
        or _ALARM_ACTION.search(request)
    )
    if (
        (request.endswith("?") and not request.endswith("줄래요?"))
        or _NOT_REQUEST.search(request)
        or _DAY_EXCEPTION.search(request)
        or _OTHER_CADENCE_ANY.search(request)
        or (not explicit and not _TASK.search(request))
    ):
        return None

    cadences = list(_CADENCE.finditer(request))
    intervals = list(_INTERVAL.finditer(request))
    clocks = list(_CLOCK.finditer(request))
    if len(intervals) == 1 and not cadences and not clocks:
        interval = intervals[0]
        if not _direct_timing(request, interval.start(), interval.end(), explicit):
            return None
        minutes = int(interval["count"])
        return ScheduleIntent(interval_minutes=minutes) if 1 <= minutes <= 525600 else None
    if len(cadences) != 1 or intervals or len(clocks) != 1:
        return None

    cadence, clock = cadences[0], clocks[0]
    earlier, later = sorted((cadence, clock), key=lambda match: match.start())
    if _trim(request[earlier.end() : later.start()]) or not _direct_timing(
        request, earlier.start(), later.end(), explicit
    ):
        return None
    at_time = _clock_value(clock)
    if at_time is None:
        return None
    day = cadence["weekly"] or cadence["every"]
    return ScheduleIntent(at_time=at_time, weekday=_WEEKDAYS.index(day) if day else None)


def _line_has_timing_conflict(line: str) -> bool:
    if line.startswith(">") or _QUOTED_RECORD.match(line):
        return False
    unquoted = _trim(_WS_RUN.sub(" ", _QUOTE.sub(" ", line)))
    if (
        _CADENCE.search(unquoted)
        or _INTERVAL.search(unquoted)
        or _OTHER_CADENCE.search(unquoted)
        or _OTHER_CADENCE_ANY.search(unquoted)
        or _DAY_EXCEPTION.search(unquoted)
    ):
        return True
    # Only treat a body clock/immediate mention as conflicting when it carries a directive verb
    # so agenda bullets like "- 3시 회의" stay valid inside multi-line prompt schedules.
    return bool(
        (_CLOCK_ANY.search(unquoted) or _IMMEDIATE.search(unquoted))
        and _BODY_CONFLICT_ACTION.search(unquoted)
    )


def _fenced_line_indices(lines: list[str]) -> set[int]:
    """Return 0-based line indices belonging to CommonMark backtick-fenced code blocks."""
    fenced: set[int] = set()
    open_len = 0
    for idx, line in enumerate(lines):
        if open_len == 0:
            if match := _OPEN_FENCE.match(line):
                open_len = len(match.group(1))
                fenced.add(idx)
        else:
            fenced.add(idx)
            if (close := _CLOSE_FENCE.match(line)) and len(close.group(1)) >= open_len:
                open_len = 0
    return fenced


def _strip_fenced_blocks(text: str) -> str:
    lines = _split_lines(text)
    fenced = _fenced_line_indices(lines)
    return "\n".join(" " if idx in fenced else line for idx, line in enumerate(lines))


def recognize(text: str) -> ScheduleIntent | None:
    """Return one unambiguous daily, weekly, or minute recurrence from a direct request.

    Multi-line prompts are accepted only when the first or last active line carries the sole
    scheduling directive and no other line introduces conflicting timing or negation.
    """
    if len(_trim(text)) > 8000:
        return None
    normalized_text = normalize("NFKC", text)
    raw_lines = _split_lines(normalized_text)
    if len(raw_lines) <= 1:
        if _fenced_line_indices(raw_lines):
            return None
        return _recognize_single_line(text)
    normalized = _QUOTE.sub(" ", _strip_fenced_blocks(normalized_text))
    active = [trimmed for line in _split_lines(normalized) if (trimmed := _trim(line))]
    if (
        not active
        or active[0].startswith(">")
        or _QUOTED_RECORD.match(active[0])
        or any(
            not line.startswith(">")
            and not _QUOTED_RECORD.match(line)
            and _NOT_REQUEST.search(_QUOTE.sub(" ", line))
            for line in active
        )
    ):
        return None
    candidates: list[tuple[int, ScheduleIntent]] = []
    for idx in dict.fromkeys((0, len(active) - 1)):
        intent = _recognize_single_line(active[idx])
        if intent is not None:
            candidates.append((idx, intent))
    if len(candidates) != 1:
        return None
    matched_idx, intent = candidates[0]
    for idx, line in enumerate(active):
        if idx != matched_idx and _line_has_timing_conflict(line):
            return None
    return intent


@dataclass(frozen=True, slots=True)
class _LogicalLine:
    start_line: int
    end_line: int
    is_fenced: bool
    has_content: bool
    parts: list[tuple[bool, str]]
    unquoted_text: str


def _logical_lines(raw_lines: list[str], fenced_lines: set[int]) -> list[_LogicalLine]:
    # Group consecutive raw lines connected by a multi-line _QUOTE match on unfenced_text
    # while keeping exact character offsets into joined_raw so quoted spans and fences stay verbatim.
    joined_raw = "\n".join(raw_lines)
    unfenced_text = "\n".join(
        " " * len(line) if idx in fenced_lines else line for idx, line in enumerate(raw_lines)
    )
    quote_spans = [(match.start(), match.end()) for match in _QUOTE.finditer(unfenced_text)]

    line_starts: list[int] = []
    line_ends: list[int] = []
    offset = 0
    for line in raw_lines:
        line_starts.append(offset)
        end = offset + len(line)
        line_ends.append(end)
        offset = end + 1

    groups: list[_LogicalLine] = []
    q_nl = 0
    q_part = 0
    start_line = 0
    total_lines = len(raw_lines)
    while start_line < total_lines:
        end_line = start_line
        while end_line + 1 < total_lines:
            nl_pos = line_ends[end_line]
            while q_nl < len(quote_spans) and quote_spans[q_nl][1] <= nl_pos:
                q_nl += 1
            if q_nl < len(quote_spans) and quote_spans[q_nl][0] < nl_pos < quote_spans[q_nl][1]:
                end_line += 1
            else:
                break

        char_start = line_starts[start_line]
        char_end = line_ends[end_line]
        is_fenced = start_line == end_line and start_line in fenced_lines
        has_content = any(_trim(raw_lines[idx]) for idx in range(start_line, end_line + 1))

        parts: list[tuple[bool, str]] = []
        if not is_fenced:
            pos = char_start
            while q_part < len(quote_spans) and quote_spans[q_part][0] < char_end:
                qs, qe = quote_spans[q_part]
                if qs > pos:
                    parts.append((False, joined_raw[pos:qs]))
                parts.append((True, joined_raw[qs:qe]))
                pos = qe
                q_part += 1
            if pos < char_end:
                parts.append((False, joined_raw[pos:char_end]))
            unquoted_text = _trim("".join(" " if is_quote else seg for is_quote, seg in parts))
        else:
            unquoted_text = ""

        groups.append(
            _LogicalLine(
                start_line=start_line,
                end_line=end_line,
                is_fenced=is_fenced,
                has_content=has_content,
                parts=parts,
                unquoted_text=unquoted_text,
            )
        )
        start_line = end_line + 1
    return groups


def extract_prompt_body(text: str) -> str:
    """Strip the cadence/clock/reservation wrapper to isolate the actionable prompt text."""
    raw_lines = _split_lines(normalize("NFKC", text))
    if not any(_trim(line) for line in raw_lines):
        return ""
    fenced_lines = _fenced_line_indices(raw_lines)
    groups = _logical_lines(raw_lines, fenced_lines)
    non_empty = [idx for idx, group in enumerate(groups) if group.has_content]
    if not non_empty:
        return ""
    active = [idx for idx in non_empty if not groups[idx].is_fenced and groups[idx].unquoted_text]
    if not active:
        first_line = groups[non_empty[0]].start_line
        last_line = groups[non_empty[-1]].end_line
        return "\n".join(line.rstrip() for line in raw_lines[first_line : last_line + 1]).strip()
    if len(non_empty) == 1:
        return _strip_segments_timing(groups[non_empty[0]].parts)
    matched = [
        idx
        for idx in dict.fromkeys((active[0], active[-1]))
        if _recognize_single_line(groups[idx].unquoted_text) is not None
    ]
    strip_target = matched[0] if len(matched) == 1 else None
    kept: list[str] = []
    for idx in range(non_empty[0], non_empty[-1] + 1):
        group = groups[idx]
        if idx == strip_target:
            stripped = _strip_segments_timing(group.parts)
            if stripped and not _REFERENTIAL_CORE.fullmatch(stripped):
                kept.append(stripped)
        else:
            kept.extend(
                raw_lines[line_idx].rstrip()
                for line_idx in range(group.start_line, group.end_line + 1)
            )
    return "\n".join(kept).strip()


def _strip_segments_timing(parts: list[tuple[bool, str]]) -> str:
    # Operate directly on pre-sliced unquoted segments so quoted text (including multi-line quotes)
    # stays verbatim with O(N) runtime and zero string-amplification or sentinel-collision risk.
    processed: list[tuple[bool, str]] = []
    for is_quote, segment in parts:
        if is_quote:
            processed.append((True, segment))
            continue
        cleaned = _CADENCE.sub(" ", segment)
        cleaned = _INTERVAL.sub(" ", cleaned)
        cleaned = _CLOCK.sub(" ", cleaned)
        cleaned = _WS_RUN.sub(" ", cleaned)
        processed.append((False, cleaned))

    if processed and not processed[-1][0]:
        tail = processed[-1][1].rstrip(_JS_WS_CHARS)
        tail = _STRIP_RESERVATION_TAIL.sub("", tail)
        processed[-1] = (False, tail)

    # Unquoted segments already collapsed internal whitespace; preserve quoted segments verbatim.
    joined = _trim("".join(segment for _, segment in processed))
    if joined.startswith(","):
        joined = _trim(joined[1:])
    if joined.endswith(","):
        joined = _trim(joined[:-1])
    return joined


def is_referential_prompt(text: str) -> bool:
    """True when the user refers back to the previous chat turn (e.g. '이걸 매주 월요일 9시에 예약해줘')."""
    body = extract_prompt_body(text)
    return not body or bool(_REFERENTIAL_CORE.fullmatch(body))


def _raw_active_lines(text: str) -> list[str]:
    request = _QUOTE.sub(" ", _strip_fenced_blocks(normalize("NFKC", text)))
    return [
        trimmed
        for line in _split_lines(request)
        if (trimmed := _trim(line))
        and not trimmed.startswith(">")
        and not _QUOTED_RECORD.match(trimmed)
    ]


def _active_lines(text: str) -> Iterator[str]:
    for row in _raw_active_lines(text):
        if not _NOT_REQUEST.search(row) and (not row.endswith("?") or row.endswith("줄래요?")):
            yield row


def _one_time_line(request: str) -> bool:
    day = _RELATIVE_DAY.match(request)
    if not day or len(request) > 2048 or _CADENCE.search(request) or _INTERVAL.search(request):
        return False
    body = request[day.end() :]
    instruction = _trim(_ONCE.sub(" ", body, count=1))
    clock = _CLOCK.match(instruction)
    if not clock or _clock_value(clock) is None:
        return False
    task = _trim(instruction[clock.end() :])
    return bool(
        _REMINDER_COMMAND.fullmatch(task)
        or _ALARM_ACTION.search(task)
        or (_ONCE.search(body) and _DIRECT_COMMAND.search(task))
    )


def is_one_time_reminder(text: str) -> bool:
    """A relative-day alarm stays one-off even when its message is on another line."""
    if len(_trim(text)) > 32000:
        return False
    raw_active = _raw_active_lines(text)
    if not raw_active or any(_NOT_REQUEST.search(row) for row in raw_active):
        return False
    return any(
        _one_time_line(row)
        for row in raw_active
        if not row.endswith("?") or row.endswith("줄래요?")
    )


def looks_like_schedule(text: str) -> bool:
    """Separate active scheduling requests from ordinary chat and quoted content."""
    if len(_trim(text)) > 32000:
        return False
    raw_active = _raw_active_lines(text)
    if not raw_active or any(_NOT_REQUEST.search(row) for row in raw_active):
        return False
    if recognize(text) is not None:
        return True
    for row in raw_active:
        if row.endswith("?") and not row.endswith("줄래요?"):
            continue
        if _one_time_line(row) or _SCHEDULING_COMMAND.search(row):
            return True
        without_reference = _REF_PREFIX.sub("", row)
        recurring = (
            _CADENCE.match(without_reference)
            or _LEADING_INTERVAL.match(without_reference)
            or _CADENCE_PREFIX.match(without_reference)
        )
        if recurring:
            if (
                _TASK.search(row)
                or _RESERVATION.search(row)
                or _REGISTER_ALARM.search(row)
                or _ALARM_ACTION.search(row)
            ):
                task = _LEADING_COMMAS.sub(
                    "", without_reference[recurring.end() :].lstrip(_JS_WS_CHARS)
                )
                clock_prefix = _CLOCK.match(task)
                if clock_prefix:
                    task = _LEADING_COMMAS.sub("", task[clock_prefix.end() :].lstrip(_JS_WS_CHARS))
                if not (_DESCRIBES_TASK_SUBJECT.match(task) or _IMMEDIATE.search(task)):
                    return True
            continue
        # A subject can precede an explicit cadence ("내일 회의 내용을 매일 알려줘").
        cadence = _CADENCE.search(row)
        if cadence and _TASK.fullmatch(_trim(row[cadence.end() :])):
            return True
    return False
