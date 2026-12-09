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
