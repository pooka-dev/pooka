"""Synthetic boundaries for a weekly room checklist. Each test starts with fresh state."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from app.db.models.monitor import MonitorRule, MonitorRun, ScheduleProposal
from app.schemas.monitor import MonitorInput, ScheduledTask

ROOM = UUID(int=101)
OWNER = UUID(int=102)
RULE = UUID(int=103)
RUN = UUID(int=104)
PROPOSAL = UUID(int=105)
FIRST_DUE = datetime(2026, 11, 27, 7, tzinfo=UTC)  # 금요일 16:00 Asia/Seoul
PREVIEWED_AT = FIRST_DUE - timedelta(minutes=2)
CHECKLIST_REQUEST = "매주 금요일 오후 4시에 이 방에 마감 체크리스트를 올려 줘"
ITEMS = ("발주서 확인", "마감표 저장")


def recurrence() -> dict[str, str | int]:
    """Recorded output of schedule detection, consumable without the chat or a clock."""
    return {"interval_minutes": 1440, "timezone": "Asia/Seoul", "at_time": "16:00", "weekday": 4}


def checklist_input() -> MonitorInput:
    return MonitorInput.model_validate(
        {
            **recurrence(),
            "name": "주간 마감",
            "url": "",
            "task": {"kind": "checklist", "instruction": "마감 확인", "items": list(ITEMS)},
        }
    )


def pending_proposal() -> ScheduleProposal:
    """Storage boundary after review, before the user confirms anything."""
    return ScheduleProposal(
        id=PROPOSAL,
        conversation_id=ROOM,
        owner_id=OWNER,
        data={
            **checklist_input().model_dump(mode="json"),
            "preview_next_due": FIRST_DUE.isoformat(),
        },
        deadline=PREVIEWED_AT + timedelta(minutes=15),
    )


def claimed_checklist() -> tuple[MonitorRule, MonitorRun]:
    """Storage boundary delivered by the scheduler to the room worker."""
    task = checklist_input().task
    assert isinstance(task, ScheduledTask)
    rule = MonitorRule(
        id=RULE,
        conversation_id=ROOM,
        name="주간 마감",
        url="",
        selector="main",
        active_id=RUN,
        next_due=FIRST_DUE + timedelta(weeks=1),
        **recurrence(),
        task=task.model_dump(mode="json"),
    )
    run = MonitorRun(
        id=RUN,
        rule_id=RULE,
        occurrence=FIRST_DUE.isoformat(),
        status="RUNNING",
        lease_until=FIRST_DUE + timedelta(minutes=1),
        source_url="",
        task=task.model_dump(mode="json"),
    )
    return rule, run
