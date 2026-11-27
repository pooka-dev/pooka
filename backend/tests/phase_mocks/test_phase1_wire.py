from app.schemas.monitor import MonitorInput, MonitorView, ScheduleProposalRead
from tests.phase_mocks.handoffs import desktop_responses


def test_desktop_preview_and_confirmation_use_product_response_contracts() -> None:
    responses = desktop_responses()
    request = MonitorInput.model_validate(responses["request"])
    proposal = ScheduleProposalRead.model_validate(responses["proposal"])
    rule = MonitorView.model_validate(responses["confirmed"])
    assert proposal.next_due == rule.next_due
    assert request.task == rule.task
    assert rule.task and rule.task.kind == "checklist"
