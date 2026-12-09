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
_CADENCE = re.compile(
    r"(?<!\w)(?:매일|날마다|매주\s*(?P<weekly>[월화수목금토일])요일(?:마다)?|"
    r"(?P<every>[월화수목금토일])요일마다)(?:에)?(?=\s|$)"
)
_INTERVAL = re.compile(
    r"(?<!\w)(?:매\s*)?(?P<count>[0-9]{1,6})\s*분(?:마다|\s*간격으로)(?=\s|[,.;!?]|$)"
)
_CLOCK = re.compile(
    r"(?<!\w)(?:(?P<period>오전|오후|아침|저녁)\s*)?"
    r"(?P<hour>[0-9]{1,2}|열한|열두|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*"
    r"(?::\s*(?P<colon>[0-9]{2})|시(?:\s*(?:(?P<minutes>[0-9]{1,2})\s*분|(?P<half>반)))?)"
    r"(?:에)?(?=$|\s|[,.;!?])"
)
_CLOCK_ANY = re.compile(
    r"(?<!\w)(?:(?:오전|오후|아침|저녁)\s*)?"
    r"(?:[0-9]{1,2}|열한|열두|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*"
    r"(?::\s*[0-9]{2}|시(?:\s*(?:[0-9]{1,2}\s*분|반))?)"
    r"(?:에도|에만|에서|에|로|부터|까지|쯤|전|후)?(?=$|\s|[,.;!?])"
)
_QUOTED_RECORD = re.compile(r"^(?:예시|예문|기록|이전 요청|과거 요청|대화 기록)\s*:")
_RELATIVE_DAY = re.compile(r"^(?:오늘|내일|모레)\s+")
# Korean allows the once-only modifier before or after the object.
_ONCE = re.compile(r"(?<!\S)(?:딱\s*)?한\s*번(?:만)?(?=\s|$)")
_ALARM_REGISTRATION = (
    r"(?:알림|알람)(?:을)?\s*(?:예약(?:을)?\s*(?:등록|설정)?|등록|설정)"
    r"(?:해\s*)?(?:줘|주세요|줄래요)?[.!?。]*$"
)
_REGISTER_ALARM = re.compile(_ALARM_REGISTRATION)
_DIRECT_COMMAND = re.compile(r"(?:줘|주세요|줄래요)[.!?。]*$")
_ALARM_ACTION = re.compile(
    r"(?:알림|알람)(?:을|를)?\s*(?:울려|보내|걸어|설정해|등록해)\s*(?:줘|주세요|줄래요)[.!?。]*$"
)
_REMINDER_COMMAND = re.compile(
    r"(?:(?:(?:알림|알람)(?:을)?\s*)?(?:알려|보내|예약해|설정해|걸어)"
    r"|[\w-][\w -]{0,79}\s+(?:알림|알람)(?:을)?\s*(?:보내|걸어)"
    r"|(?:[\w-][\w -]{0,79}\s+)?(?:시작|종료|마감)(?:을|를)?\s*알려)"
    r"\s*(?:줘|주세요|줄래요)[.!?。]*$"
    r"|(?:[\w-][\w -]{0,79}\s+)?" + _ALARM_REGISTRATION
)
_RESERVATION = re.compile(
    r"(?<!\w)예약(?:을)?\s*(?:(?:등록|설정)\s*)?(?:해\s*)?(?:줘|주세요|줄래요)?[.!?。]*$"
)
_TASK = re.compile(
    r"(?:알려|올려|확인해|실행해|점검해|보내|정리해|찾아|걸어|요약해|검토해|수정해|고쳐|바꿔|업데이트해|"
    r"써|작성해|분석해|번역해|만들어|추천해)\s*(?:줘|주세요|줄래요)[.!?。]*$"
)
_BODY_CONFLICT_ACTION = re.compile(
    r"(?:바꿔|변경|실행|추가|예약|스케줄|"
    r"(?:알려|올려|확인해|점검해|보내|정리해|찾아|걸어|요약해|검토해|수정해|고쳐|업데이트해|"
    r"써|작성해|분석해|번역해|만들어|추천해)\s*(?:줘|주세요|줄래요))"
)
_NOT_REQUEST = re.compile(
    r"(?:(?:예약|스케줄|알림|알람|등록|설정|반복|자동|실행)(?:을|를|은|는|으로)?\s*"
    r"(?:하지\s*(?:마|말|않)|안\s*해|취소|해제|삭제|조회|중지|꺼|끄)|"
    r"예약(?:된|\s*(?:방법|가능)|할\s*수|하는\s*(?:법|방법)))"
)
_OTHER_CADENCE = re.compile(
    r"(?:격주|평일(?:마다)?|주말(?:마다)?|매월|매달|매년|하루\s+걸러|한\s+번만|"
    r"(?:이번|다음)\s+주|(?<!\w)[월화수목금토일](?:요일)?(?:[,·/&+~\u2013-]|\s+(?:와|과|및|또는|혹은|그리고))?)\s*$"
)
_OTHER_CADENCE_ANY = re.compile(
    r"(?<!\w)(?:격주(?:로|마다)?|평일(?:마다)?|주말(?:마다)?|매월|매달|매년|하루\s*걸러|한\s*번만)(?!\w)"
)
_AFTER_TIMING = re.compile(
    r"(?:또는|혹은|아니면|이후|이전|부터|까지|사이|이내|쯤|무렵|전후)(?:에|로|는)?(?=\s|$)"
)
_SCHEDULING_COMMAND = re.compile(
    r"(?:예약(?:을)?\s*(?:(?:등록|설정)\s*)?(?:해\s*(?:줘|주세요|줄래요)|등록|설정)"
    r"|(?:예약|스케줄)(?:을|로)?\s*(?:잡아|걸어)\s*(?:줘|주세요|줄래요))[.!?。]*$"
)
_CADENCE_PREFIX = re.compile(r"^(?:매일|날마다|매주|격주|평일|주말|매월|매달|매년)")
_CODE_BLOCK = re.compile(r"`{3}[^\n]*\n.*?(?:`{3}|$)", re.S)
_DAY_EXCEPTION = re.compile(
    r"(?<!\w)(?:주말|평일|공휴일|휴일|[월화수목금토일]요일)(?:은|는|을|를)?\s*"
    r"(?:제외|빼|건너|에만|만\s*(?:포함|빼))"
)
_QUOTE = re.compile(r"\"[^\"]*\"|'[^']*'|`[^`]*`|\u201c[^\u201d]*\u201d|\u2018[^\u2019]*\u2019")
_DESCRIBES_TASK_SUBJECT = re.compile(r"[가-힣]+(?:는|던|하는지|되는지)(?=\s|$)")
_IMMEDIATE = re.compile(r"(?<!\w)(?:지금(?:만)?|당장|오늘만|이번\s*한\s*번(?:만)?|한\s*번만)(?!\w)")
_REFERENTIAL_CORE = re.compile(
    r"^(?:이걸|이것을|방금\s*(?:요청|한\s*거|작업|내용)(?:을|를)?|위\s*(?:작업|요청|내용)(?:을|를)?|직전\s*(?:요청|작업)(?:을|를)?)$"
)
_STRIP_RESERVATION_TAIL = re.compile(
    r"(?:^|\s)(?:예약(?:을)?(?:\s+(?:등록|설정))?(?:\s*해)?(?:\s*(?:줘|주세요|줄래요))?"
    r"|(?:예약|스케줄)(?:을|로)?\s+(?:잡아|걸어)\s*(?:줘|주세요|줄래요))[.!?。]*$"
)


@dataclass(frozen=True, slots=True)
class ScheduleIntent:
    interval_minutes: int = 1440
    at_time: str | None = None
    weekday: int | None = None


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
    prefix, task = request[:start], request[end:].lstrip()
    collapsed_prefix = re.sub(r"\s+", " ", prefix)
    if _OTHER_CADENCE.search(collapsed_prefix) or task.startswith((".", ";", "!", "?")):
        return False
    task = task.removeprefix(",").lstrip()
    # “Every five minutes” may describe the events in a question instead of when to run it.
    if _AFTER_TIMING.match(task) or _IMMEDIATE.search(task) or _DESCRIBES_TASK_SUBJECT.match(task):
        return False
    # Implicit requests lead with timing, optionally after a reference to the current task.
    return explicit or prefix.strip() in {"", "이걸", "이것을"}


def _recognize_single_line(text: str) -> ScheduleIntent | None:
    if len(text) > 2048:
        return None
    request = normalize("NFKC", text).strip()
    if request.startswith(">") or _QUOTED_RECORD.match(request):
        return None
    request = _QUOTE.sub(" ", request).strip()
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
    if request[earlier.end() : later.start()].strip() or not _direct_timing(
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
    unquoted = re.sub(r"\s+", " ", _QUOTE.sub(" ", line)).strip()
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


def recognize(text: str) -> ScheduleIntent | None:
    """Return one unambiguous daily, weekly, or minute recurrence from a direct request.

    Multi-line prompts are accepted only when the first or last active line carries the sole
    scheduling directive and no other line introduces conflicting timing or negation.
    """
    if len(text) > 8000:
        return None
    raw_lines = text.splitlines()
    if len(raw_lines) <= 1:
        return _recognize_single_line(text)
    normalized = _CODE_BLOCK.sub(" ", normalize("NFKC", text))
    active = [line.strip() for line in normalized.splitlines() if line.strip()]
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


def extract_prompt_body(text: str) -> str:
    """Strip the cadence/clock/reservation wrapper to isolate the actionable prompt text."""
    raw_lines = normalize("NFKC", text).splitlines()
    non_empty = [idx for idx, line in enumerate(raw_lines) if line.strip()]
    if not non_empty:
        return ""
    if len(non_empty) == 1:
        return _strip_single_line_timing(raw_lines[non_empty[0]].strip())
    first_idx, last_idx = non_empty[0], non_empty[-1]
    in_fence = False
    fenced_lines: set[int] = set()
    for idx, line in enumerate(raw_lines):
        if line.strip().startswith("```"):
            fenced_lines.add(idx)
            in_fence = not in_fence
        elif in_fence:
            fenced_lines.add(idx)
    kept: list[str] = []
    for idx in range(first_idx, last_idx + 1):
        line = raw_lines[idx]
        trimmed = line.strip()
        if (
            idx in (first_idx, last_idx)
            and idx not in fenced_lines
            and _recognize_single_line(trimmed) is not None
        ):
            stripped = _strip_single_line_timing(trimmed)
            if stripped and not _REFERENTIAL_CORE.fullmatch(stripped):
                kept.append(stripped)
        else:
            kept.append(line.rstrip())
    return "\n".join(kept).strip()


def _strip_single_line_timing(line: str) -> str:
    # Operate directly on unquoted slices (never sentinel-replacing) so quoted time phrases stay
    # intact with O(N) runtime and zero string-amplification or sentinel-collision risk.
    parts: list[tuple[bool, str]] = []
    pos = 0
    for match in _QUOTE.finditer(line):
        if match.start() > pos:
            parts.append((False, line[pos : match.start()]))
        parts.append((True, match.group(0)))
        pos = match.end()
    if pos < len(line):
        parts.append((False, line[pos:]))

    processed: list[tuple[bool, str]] = []
    for is_quote, segment in parts:
        if is_quote:
            processed.append((True, segment))
            continue
        cleaned = _CADENCE.sub(" ", segment)
        cleaned = _INTERVAL.sub(" ", cleaned)
        cleaned = _CLOCK.sub(" ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned)
        processed.append((False, cleaned))

    if processed and not processed[-1][0]:
        tail = processed[-1][1].rstrip()
        tail = _STRIP_RESERVATION_TAIL.sub("", tail)
        processed[-1] = (False, tail)

    joined = "".join(segment for _, segment in processed)
    joined = re.sub(r"\s+", " ", joined).strip()
    return re.sub(r"^\s*,\s*|\s*,\s*$", "", joined).strip()


def is_referential_prompt(text: str) -> bool:
    """True when the user refers back to the previous chat turn (e.g. '이걸 매주 월요일 9시에 예약해줘')."""
    body = extract_prompt_body(text)
    return not body or bool(_REFERENTIAL_CORE.fullmatch(body))


def _active_lines(text: str) -> Iterator[str]:
    request = _QUOTE.sub(" ", _CODE_BLOCK.sub(" ", normalize("NFKC", text)))
    for line in request.splitlines():
        row = line.strip()
        if (
            row
            and not row.startswith(">")
            and not _QUOTED_RECORD.match(row)
            and not _NOT_REQUEST.search(row)
            and (not row.endswith("?") or row.endswith("줄래요?"))
        ):
            yield row


def _one_time_line(request: str) -> bool:
    day = _RELATIVE_DAY.match(request)
    if not day or len(request) > 2048 or _CADENCE.search(request) or _INTERVAL.search(request):
        return False
    body = request[day.end() :]
    instruction = _ONCE.sub("", body).strip()
    clock = _CLOCK.match(instruction)
    if not clock or _clock_value(clock) is None:
        return False
    task = instruction[clock.end() :].strip()
    return bool(
        _REMINDER_COMMAND.fullmatch(task)
        or _ALARM_ACTION.search(task)
        or (_ONCE.search(body) and _DIRECT_COMMAND.search(task))
    )


def is_one_time_reminder(text: str) -> bool:
    """A relative-day alarm stays one-off even when its message is on another line."""
    return any(_one_time_line(row) for row in _active_lines(text))


def looks_like_schedule(text: str) -> bool:
    """Separate active scheduling requests from ordinary chat and quoted content."""
    request = _QUOTE.sub(" ", _CODE_BLOCK.sub(" ", normalize("NFKC", text)))
    raw_active = [
        line.strip()
        for line in request.splitlines()
        if line.strip()
        and not line.strip().startswith(">")
        and not _QUOTED_RECORD.match(line.strip())
    ]
    if not raw_active or any(_NOT_REQUEST.search(row) for row in raw_active):
        return False
    if recognize(text) is not None:
        return True
    for row in _active_lines(text):
        if _one_time_line(row) or _SCHEDULING_COMMAND.search(row):
            return True
        # A subject can precede an explicit cadence ("내일 회의 내용을 매일 알려줘").
        cadence = _CADENCE.search(row)
        if cadence and _TASK.fullmatch(row[cadence.end() :].strip()):
            return True
        without_reference = re.sub(r"^(?:이걸|이것을)\s+", "", row)
        recurring = (
            _CADENCE.match(without_reference)
            or _INTERVAL.match(without_reference)
            or _CADENCE_PREFIX.match(without_reference)
        )
        if recurring and (
            _TASK.search(row)
            or _RESERVATION.search(row)
            or _REGISTER_ALARM.search(row)
            or _ALARM_ACTION.search(row)
        ):
            task = without_reference[recurring.end() :].lstrip()
            clock_prefix = _CLOCK.match(task)
            if clock_prefix:
                task = task[clock_prefix.end() :].lstrip().removeprefix(",").lstrip()
            if not (_DESCRIBES_TASK_SUBJECT.match(task) or _IMMEDIATE.search(task)):
                return True
    return False
