from datetime import UTC, datetime, timedelta

import pytest

from pipeline.schedule import OccurrencePlan, plan_occurrence
from pipeline.schedule_intent import ScheduleIntent, recognize


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("이걸 매주 월요일 오전 9시에 예약해줘", ScheduleIntent(at_time="09:00", weekday=0)),
        ("이걸 매주 월요일 9시에 확인해줘", ScheduleIntent(at_time="09:00", weekday=0)),
        ("이것을 매일 오후 3시에 확인해줘", ScheduleIntent(at_time="15:00")),
        ("매일 오후 3시에 거래처 공지를 확인해줘", ScheduleIntent(at_time="15:00")),
        ("일요일마다 저녁 열두 시 반에 예약해 주세요", ScheduleIntent(at_time="12:30", weekday=6)),
        ("날마다 오전 열두 시에 공지를 알려줘", ScheduleIntent(at_time="00:00")),
        ("매 15분마다 포털을 확인해줘", ScheduleIntent(interval_minutes=15)),
        ("오후 3:30에 매일 공지를 확인해줄래요?", ScheduleIntent(at_time="15:30")),
        ("매일 오전 9시에, 포털 공지 확인해줘.", ScheduleIntent(at_time="09:00")),
        ("5분마다, 포털을 확인해줘.", ScheduleIntent(interval_minutes=5)),
    ],
)
def test_recognize_one_direct_recurrence(text, expected):
    assert recognize(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "거래처 공지 알려줘",
        "이걸 매주 월요일에 예약해줘",
        "매일 보는 공지에서 오전 9시에 나온 것만 찾아줘",
        "매일 오전 9시에 운영하는 병원 있는지 알려줘",
        "매일 오전 9시에 운영하는 미용실 예약해줘",
        "매일 오전 9시에 주말 제외하고 확인해줘",
        "매일 오전 9시 이후에 올라온 공지들을 알려줘",
        "주말은 빼고 이걸 매일 오후 3시에 예약해줘",
        "매일 오후 3시에 이것을 확인하고 공휴일은 건너뛰도록 예약해줘",
        "매일 오전 9시에 나오는 공지가 있는지 지금 확인해줘",
        "5분마다 발생하는 오류만 알려줘",
        "매일 오전 9시와 오후 3시에 확인해줘",
        "매일 오전 9시에 또는 다음 달에 확인해줘",
        "매일 오전 9시에, 또는 다음 달에 확인해줘",
        "매일 오전 9시. 포털 공지 확인해줘",
        "5분마다. 포털 공지 확인해줘",
        "이번 주 월요일마다 오전 9시에 예약해줘",
        "월, 수요일마다 오전 9시에 공지를 확인해줘",
        "월, 수요일마다 오전 9시에 알림 예약해줘",
        "월요일~수요일마다 오전 9시에 예약해줘",
        "화요일 또는 목요일마다 오전 9시에 예약해줘",
        "월요일 오전 9시에 포털 공지 확인해줘",
        "평일마다 오전 9시에 예약해줘",
        "매일 오후 13시에 확인해줘",
        "매일 10:60에 확인해줘",
        "0분마다 알려줘",
        "매일 오전 9시에 예약하지 마세요",
        "매일 오전 9시에 예약하는 법을 알려줘",
        "\u2018매일 오전 9시에 확인해줘\u2019라는 문구를 정리해줘",
        '사용 설명의 "매일 오전 9시에 확인해줘" 문구를 정리해줘',
        "매일 오전 9시에 공지 확인해줘\n매일 오후 3시로 바꿔줘",
    ],
)
def test_recognize_ignores_unusable_requests(text):
    assert recognize(text) is None


def test_plan_occurrence_at_grace_boundary():
    due = datetime(2026, 11, 25, 9, tzinfo=UTC)
    following = due + timedelta(minutes=5)
    assert plan_occurrence(due, due - timedelta(microseconds=1), 5, "UTC", None, None) is None
    assert plan_occurrence(
        due, due + timedelta(seconds=20), 5, "UTC", None, None
    ) == OccurrencePlan(following, 0, due.isoformat())
    assert plan_occurrence(
        due, due + timedelta(seconds=21), 5, "UTC", None, None
    ) == OccurrencePlan(following, 1, None)


def test_plan_occurrence_preserves_missed_runs_after_recovery():
    due = datetime(2026, 11, 25, 9, tzinfo=UTC)
    now = due + timedelta(minutes=12)
    assert plan_occurrence(due, now, 5, "UTC", None, None, recovered_at=now) == OccurrencePlan(
        due + timedelta(minutes=15), 3, None
    )


def test_preflight_keeps_incomplete_recurring_request_local_and_keeps_topic_questions():
    from pipeline.schedule_intent import extract_prompt_body, looks_like_schedule, recognize

    incomplete = "이걸 월요일마다 확인해줘"
    assert recognize(incomplete) is None and looks_like_schedule(incomplete)
    assert not looks_like_schedule("매일 결재하는지 알려줘")

    # Trailing blank lines still recognize the single schedule directive.
    assert recognize("매일 오전 9시에 요약해줘\n\n") == ScheduleIntent(at_time="09:00")

    # Multiline conflicting cadences, clocks, immediate requests, quotes, and negations fail closed.
    assert recognize("매월 1일에 실행해줘\n매일 오전 9시에 예약해줘") is None
    assert recognize("오후 3시에도 확인해줘\n매일 오전 9시에 예약해줘") is None
    assert recognize("지금 바로 확인해줘\n매일 오전 9시에 예약해줘") is None
    assert recognize("예시:\n매일 오전 9시에 보고해줘") is None
    assert recognize("> 매일 오전 9시에 예약해줘\n설명해줘") is None
    assert not looks_like_schedule("오늘 할 일\n매일 9시에 보고서 정리해줘\n예약하지 마")

    # Single-line prompt extraction keeps quoted time phrases intact, and multiline keeps indentation.
    assert (
        extract_prompt_body('매일 오전 9시에 "오후 6시 마감" 공지 요약해줘')
        == '"오후 6시 마감" 공지 요약해줘'
    )
    code_prompt = "매일 오전 9시에 예약해줘\n```python\n    print('ok')\n```"
    assert extract_prompt_body(code_prompt) == "```python\n    print('ok')\n```"


def test_round2_intent_dos_redos_agenda_bullets_and_verbs():
    import time

    from pipeline.schedule_intent import extract_prompt_body, looks_like_schedule, recognize

    # R2-C2: Billion-laughs sentinel amplification & literal \x00Q0\x00 collision cannot occur.
    bomb = (
        "매일 9시에 "
        + " ".join('"' + f"\x00Q{i + 1}\x00" * 10 + '"' for i in range(6))
        + ' "XXXXXXXXXX" 요약해줘'
    )
    stripped = extract_prompt_body(bomb)
    assert len(stripped) <= len(bomb)
    literal_null = '매일 9시에 \x00Q0\x00 "안전" 요약해줘'
    assert "\x00Q0\x00" in extract_prompt_body(literal_null)
    assert '"안전"' in extract_prompt_body(literal_null)

    # R2-H7: Polynomial ReDoS inputs complete well under 0.1s.
    redos1 = "a" + " " * 3995 + "예약" + " " * 3995 + "x"
    redos2 = "월" + " " * 7995 + "x"
    t0 = time.perf_counter()
    extract_prompt_body(redos1)
    recognize(f"{redos2}\n매일 오전 9시에 예약해줘")
    assert time.perf_counter() - t0 < 0.25

    # R2-H17 & R2-M9: Agenda bullets, free-prompt verbs, 스케줄 잡아줘, and participle queries.
    assert recognize("매일 오전 9시에 아래 내용 정리해줘\n- 3시 회의") == ScheduleIntent(
        at_time="09:00"
    )
    assert recognize("매주 월요일 9시에 주간 보고 써줘") == ScheduleIntent(
        at_time="09:00", weekday=0
    )
    assert recognize("매일 오전 9시에 예약 잡아줘") == ScheduleIntent(at_time="09:00")
    assert recognize("매일 오전 9시에 추측하지 말고 사실만 정리해줘") == ScheduleIntent(
        at_time="09:00"
    )
    assert not looks_like_schedule("매일 오전 9시에 출근하는 직원 명단 알려줘")

    # R3-H4: Korean particle spacing (_OTHER_CADENCE) & unspaced reservation tails.
    for multi_or_once in (
        "월요일과 수요일마다 오전 9시에 요약 예약해줘",
        "화요일과 목요일마다 오전 9시에 알림 설정해줘",
        "이번주 월요일마다 오전 9시에 예약해줘",
        "한번만 매주 월요일 오전 9시에 예약해줘",
        "하루걸러 매일 오전 9시에 예약해줘",
        "월 , 수요일마다 오전 9시에 예약해줘",
    ):
        assert recognize(multi_or_once) is None, multi_or_once
    assert extract_prompt_body("매일 오전 9시에 요약 예약등록해줘") == "요약"
    assert extract_prompt_body("매일 오전 9시에 요약 예약잡아줘") == "요약"

    # R3-H5 / R11: >32,000-char drafts match FULL_DRAFT_LIMIT & frontend 32,000-char ceiling
    # while 12,000+ split CLI drafts remain intercepted (no 422 dead-end).
    from pipeline.schedule_intent import is_one_time_reminder

    assert looks_like_schedule("매일 오전 9시에 " + "가" * 12000 + " 정리해줘")
    assert not looks_like_schedule("매일 오전 9시에 " + "가" * 32001 + " 정리해줘")
    assert not is_one_time_reminder("내일 아침 9시에 알려줘\n" + "가" * 32001)

    # R3-L4 & R4-M2: CommonMark fence handling stays consistent across extract/recognize/detect.
    single_fence = "```foo```\n매주 월요일 오전 9시에 예약해줘"
    assert extract_prompt_body(single_fence) == "```foo```"
    assert recognize(single_fence) == ScheduleIntent(at_time="09:00", weekday=0)
    assert looks_like_schedule(single_fence)
    assert is_one_time_reminder("```foo```\n내일 오전 9시에 알려줘")
    unclosed_inner = "```md\n```foo```\n매주 월요일 오전 9시에 예약해줘"
    assert extract_prompt_body(unclosed_inner) == unclosed_inner
    assert recognize(unclosed_inner) is None
    assert not looks_like_schedule(unclosed_inner)
    six_ticks = "``````\n매주 월요일 오전 9시에 예약해줘"
    assert extract_prompt_body(six_ticks) == six_ticks
    assert recognize(six_ticks) is None
    # R5-F4: Single-line opening fence matches looks_like_schedule / frontend across all entry points.
    single_open_fence = "```매일 오전 9시에 예약해줘"
    assert recognize(single_open_fence) is None
    assert not looks_like_schedule(single_open_fence)
    assert extract_prompt_body(single_open_fence) == single_open_fence
    assert recognize(single_open_fence + "\n\n") is None
    assert extract_prompt_body(single_open_fence + "\n\n") == single_open_fence

    # R5-F5: Everyday Korean words starting with 일 (일과, 일하고, 일이나) stay recognized.
    assert recognize("오늘의 일과 매일 오전 9시에 예약해줘") == ScheduleIntent(at_time="09:00")
    assert recognize("매일 오전 9시에 예약해줘\n오늘의 일과") == ScheduleIntent(at_time="09:00")
    assert recognize("매일 오전 9시에 정리 예약해줘\n오전에 일하고") == ScheduleIntent(
        at_time="09:00"
    )

    # R4-L2: Trimmed 32,000-char ceiling parity with frontend.
    padded = "  매일 오전 9시에 " + "가" * 31985 + " 정리해줘  "
    assert len(padded) > 32000 and len(padded.strip()) <= 32000
    assert looks_like_schedule(padded)

    # R4-L3: Attached colloquial Korean day-conjunction particles reject partial multi-day schedules.
    for colloquial_multi in (
        "월요일이랑 수요일마다 오전 9시에 예약해줘",
        "월요일하고 수요일마다 오전 9시에 예약해줘",
        "월요일이나 수요일마다 오전 9시에 예약해줘",
    ):
        assert recognize(colloquial_multi) is None, colloquial_multi

    # R3-M2 & R4-L1: strip_attachment_blocks runs in O(N) and preserves malformed opening headers.
    from app.services.monitoring.prompt_draft import strip_attachment_blocks

    t1 = time.perf_counter()
    malicious_attach = "\n" * 4000 + '<첨부 이름="a">\n' + "x" * 7900
    assert strip_attachment_blocks(malicious_attach) == '<첨부 이름="a">\n' + "x" * 7900
    assert time.perf_counter() - t1 < 0.1
    malformed = 'keep me\n<첨부 이름=">\nbody\n</첨부>'
    assert strip_attachment_blocks(malformed) == malformed

    # R6-F7: Multi-line quotes are stripped before line splitting in recognize().
    multiline_quoted = '"매일 오전 9시에 예약해줘\n라는 문구를" 영어로 번역해줘'
    assert recognize(multiline_quoted) is None
    assert not looks_like_schedule(multiline_quoted)
    quoted_neg = '매일 오전 9시에 아래 문구를 요약해줘\n"예약하지 마세요\n감사합니다"'
    assert recognize(quoted_neg) == ScheduleIntent(at_time="09:00")
    assert looks_like_schedule(quoted_neg)

    # R6-F8: Alarm/schedule how-to questions are ordinary on both FE and BE.
    for howto in (
        "매일 오전 9시에 알람 설정하는 법 알려줘",
        "매일 오전 9시에 알림 등록하는 방법 알려줘",
        "매일 오전 9시에 스케줄 설정하는 법 알려줘",
    ):
        assert recognize(howto) is None, howto
        assert not looks_like_schedule(howto), howto

    # R6-F9: Unsupported cadences anywhere on the line never silently downgrade to daily/weekly.
    for unsupported in (
        "격주로 월요일마다 오전 9시에 예약해줘",
        "격주마다 월요일마다 오전 9시에 예약해줘",
        "매월 첫째 주 월요일마다 오전 9시에 예약해줘",
        "매주 월요일 오전 9시에 격주로 보고서 정리해줘",
        "매일 오전 9시에 평일마다 요약해줘",
        "매일 오전 9시에 주말마다 확인해줘",
        "매일 오전 9시에 하루 걸러 확인해줘",
    ):
        assert recognize(unsupported) is None, unsupported

    # R6-F10: extract_prompt_body strips the first/last unfenced directive even when surrounded by fences.
    fenced_head = "```python\nx = 1\n```\n매일 오전 9시에 예약해줘\n한국어로 답변해줘"
    assert recognize(fenced_head) == ScheduleIntent(at_time="09:00")
    assert extract_prompt_body(fenced_head) == "```python\nx = 1\n```\n한국어로 답변해줘"
    fenced_both = "```python\nx = 1\n```\n이걸 매일 오전 9시에 예약해줘\n```python\ny = 2\n```"
    assert extract_prompt_body(fenced_both) == "```python\nx = 1\n```\n```python\ny = 2\n```"

    # R7-F6: is_one_time_reminder honors whole-message _NOT_REQUEST negations.
    assert not is_one_time_reminder("내일 아침 9시에 알림 예약해줘\n예약하지 마")
    assert not is_one_time_reminder("내일 아침 9시에 알려줘\n알람 취소해줘")

    # R7-F7: Particle forms of unsupported cadences (평일에, 주말에, 격주에, 매달마다).
    for particle_unsupported in (
        "평일에 매일 오전 9시에 예약해줘",
        "주말에 매일 오전 9시에 예약해줘",
        "격주에 월요일마다 오전 9시에 예약해줘",
        "매달마다 월요일마다 오전 9시에 예약해줘",
        "매일 오전 9시에 예약해줘\n평일에 실행해줘",
    ):
        assert recognize(particle_unsupported) is None, particle_unsupported

    # R7-F8: Multi-line quotes are never corrupted by extract_prompt_body.
    q1 = '매일 오전 9시에 예약해줘\n"첫 줄\n매일 오후 3시에 확인" 요약해줘'
    assert recognize(q1) == ScheduleIntent(at_time="09:00")
    assert extract_prompt_body(q1) == '"첫 줄\n매일 오후 3시에 확인" 요약해줘'
    q2 = '매일 오전 9시에 "첫 줄\n매일 오후 3시에 확인해줘" 요약해줘'
    assert recognize(q2) == ScheduleIntent(at_time="09:00")
    assert extract_prompt_body(q2) == '"첫 줄\n매일 오후 3시에 확인해줘" 요약해줘'

    # R8-F5: Comma immediately after cadence/interval strips cleanly before topic-question checks.
    for comma_topic in (
        "5분마다, 발생하는 오류만 알려줘",
        "매일, 출근하는 직원 명단 알려줘",
        "매일, 오전 9시에 출근하는 직원 명단 알려줘",
        "매주 월요일, 출근하는 직원 명단 확인해줘",
        "매주 월요일마다, 출근하는 직원 명단 확인해줘",
    ):
        assert not looks_like_schedule(comma_topic), comma_topic
        assert recognize(comma_topic) is None, comma_topic

    # R8-F6: Multi-line quotes with adjacent directives, body clocks, and code fences stay verbatim.
    q3 = '"시작\n매일 오후 3시에 회의" 매일 오전 9시에 예약해줘'
    assert recognize(q3) == ScheduleIntent(at_time="09:00")
    assert extract_prompt_body(q3) == '"시작\n매일 오후 3시에 회의"'

    q4 = '매일 오전 9시에 예약해줘 "매일 오후 3시에 회의\n끝"\n추가 설명'
    assert recognize(q4) == ScheduleIntent(at_time="09:00")
    assert extract_prompt_body(q4) == '예약해줘 "매일 오후 3시에 회의\n끝"\n추가 설명'

    q5 = '매일 오전 9시에 "첫 줄\n둘째 줄" 요약해줘\n- 3시 회의\n- 5시 마감'
    assert recognize(q5) == ScheduleIntent(at_time="09:00")
    assert extract_prompt_body(q5) == '"첫 줄\n둘째 줄" 요약해줘\n- 3시 회의\n- 5시 마감'

    q6 = '매일 오전 9시에 "첫 줄\n둘째 줄" 아래 코드 요약해줘\n```python\nx = 1\n```\n간결하게 써줘'
    assert recognize(q6) == ScheduleIntent(at_time="09:00")
    assert (
        extract_prompt_body(q6)
        == '"첫 줄\n둘째 줄" 아래 코드 요약해줘\n```python\nx = 1\n```\n간결하게 써줘'
    )

    q7 = '매일 오전 9시에 "첫 줄\n\n셋째 줄" 요약해줘\n- 3시 회의'
    assert recognize(q7) == ScheduleIntent(at_time="09:00")
    assert extract_prompt_body(q7) == '"첫 줄\n\n셋째 줄" 요약해줘\n- 3시 회의'

    # R9-F7: Leading interval + descriptive subject with trailing cadence, duplicate 한 번,
    # and 80-char event names stay aligned with frontend isScheduleComposerCandidate.
    for leading_interval_subject in (
        "5분마다 발생하는 오류를 매일 요약해줘",
        "10분마다 쌓이는 로그 매주 월요일 확인해줘",
        "5분 간격으로 발생하는 오류를 매일 알려줘",
        "5분마다, 발생하는 오류를 매일 알려줘",
        "이걸 5분마다 발생하는 오류를 매일 알려줘",
    ):
        assert not looks_like_schedule(leading_interval_subject), leading_interval_subject
    assert looks_like_schedule("내일 회의 내용을 매일 알려줘")
    assert not is_one_time_reminder("내일 한 번 딱 한 번 오전 9시에 알려줘")
    assert is_one_time_reminder("내일 한 번 오전 9시에 알려줘")
    assert is_one_time_reminder("내일 오전 9시에 " + "가" * 79 + " 시작 알려줘")
    assert not is_one_time_reminder("내일 오전 9시에 " + "가" * 80 + " 시작 알려줘")
    assert not is_one_time_reminder("내일 오전 9시에 " + "가" * 79 + "  시작 알려줘")

    # R10-F4: Line splitting and trimming match JS (.split(/\r\n|[\n\r\u2028\u2029]/), .trim()).
    for js_parity_ordinary in (
        "매일 오전 9시에 알려줘\x0b질문인가요?",
        "> 인용\x0b매일 오전 9시에 알려줘",
        "> 인용\x0c매일 오전 9시에 알려줘",
        "내일 오전 9시에 알려줘\x0b질문인가요?",
        "\ufeff> 매일 오전 9시에 예약해줘",
        "매일 오전 9시에 예약해줘\x85",
    ):
        assert recognize(js_parity_ordinary) is None, repr(js_parity_ordinary)
        assert not looks_like_schedule(js_parity_ordinary), repr(js_parity_ordinary)
        assert not is_one_time_reminder(js_parity_ordinary), repr(js_parity_ordinary)

    # R10-F5: Repeated commas and unbounded/에-suffixed leading intervals match FE rejection.
    for repeated_or_long_interval in (
        "매일, , 하는 일 요약해줘",
        "5분마다, , 하는 일 알려줘",
        "1000000분마다 발생하는 오류를 매일 요약해줘",
        "5분마다에 발생하는 오류를 매일 요약해줘",
    ):
        assert recognize(repeated_or_long_interval) is None, repeated_or_long_interval
        assert not looks_like_schedule(repeated_or_long_interval), repeated_or_long_interval

    # R11-F3: Embedded BOM (\ufeff) and Python-only \s (\x85, \x1f) match JS whitespace identically.
    for ws_parity_ordinary in (
        "매일 오전 9시에 \ufeff출근하는 직원 명단 알려줘",
        "매일 \ufeff출근하는 직원 명단 알려줘",
        "매일\ufeff하는 일 알려줘",
        "5분마다, \ufeff발생하는 오류를 매일 알려줘",
        "매일 오전\ufeff9시에 하는 일 알려줘",
        "내일\x85오전 9시에 알려줘",
        "내일\x1f오전 9시에 알려줘",
        "5분\x85간격으로 알려줘",
        "매일 오전 9시에 알려\x85줘",
        "예약\x85해줘",
        "스케줄\x85잡아줘",
    ):
        assert recognize(ws_parity_ordinary) is None, repr(ws_parity_ordinary)
        assert not looks_like_schedule(ws_parity_ordinary), repr(ws_parity_ordinary)
        assert not is_one_time_reminder(ws_parity_ordinary), repr(ws_parity_ordinary)

    # R11-F4: Single-line recognize strips quotes before checking > and _QUOTED_RECORD.
    for quoted_prefix_record in (
        '"참고" > 매일 오전 9시에 예약해줘',
        '"참고" 예시: 매일 오전 9시에 예약해줘',
    ):
        assert recognize(quoted_prefix_record) is None, quoted_prefix_record
        assert not looks_like_schedule(quoted_prefix_record), quoted_prefix_record

    # R11-F5 & R12-F6: ScheduleIntentInput / ScheduleDraftContextInput strip ONLY JS whitespace
    # (stripping \ufeff BOM before 32,000-char limit while preserving \x85 NEL).
    from app.schemas.monitor import ScheduleDraftContextInput, ScheduleIntentInput

    bom_32000 = "\ufeff" + "가" * 31986 + "\n매일 오전 9시에 알려줘"
    assert len(bom_32000) == 32001
    parsed_intent = ScheduleIntentInput(text=bom_32000)
    assert len(parsed_intent.text) == 32000
    parsed_draft = ScheduleDraftContextInput(text=bom_32000)
    assert len(parsed_draft.text) == 32000
    nel_text = "매일 오전 9시에 예약해줘\x85"
    assert ScheduleIntentInput(text=nel_text).text == nel_text
    assert ScheduleDraftContextInput(text=nel_text).text == nel_text
    assert (
        ScheduleIntentInput(text="\x85매일 오전 9시에 알려줘").text == "\x85매일 오전 9시에 알려줘"
    )
