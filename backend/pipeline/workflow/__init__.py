"""Coordinate an authorized document run without an app, storage or transport dependency."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Generic, TypeVar

Prepared = TypeVar("Prepared")
Claim = TypeVar("Claim")
Answer = TypeVar("Answer")
Proposal = TypeVar("Proposal")
Result = TypeVar("Result")


@dataclass(frozen=True, slots=True)
class DocumentStages(Generic[Prepared, Claim, Answer, Proposal, Result]):
    """Ports for one attempt over a selected source and workbook version.

    Preparation has no external effects. Claiming must commit before dispatch consumes consent.
    Dispatch owns preparation and restoration of the protected model message. Completion must
    recheck the claim and atomically persist a draft or review state. Approval is a separate
    user action. Only a committed claim is eligible for failure recording.
    """

    prepare: Callable[[], Awaitable[Prepared]]
    claim: Callable[[], Awaitable[Claim]]
    dispatch: Callable[[Prepared, Claim], Awaitable[Answer]]
    decode: Callable[[Answer], Proposal]
    complete: Callable[[Proposal], Awaitable[Result]]
    record_failure: Callable[[BaseException], Awaitable[None]]
    schema_version: int = 1


async def execute(stages: DocumentStages[Prepared, Claim, Answer, Proposal, Result]) -> Result:
    """Run supported stages once. A failed or cancelled attempt never sends again."""
    if stages.schema_version != 1:
        raise ValueError("Unsupported document workflow version.")
    prepared = await stages.prepare()
    claim = await stages.claim()
    try:
        answer = await stages.dispatch(prepared, claim)
        return await stages.complete(stages.decode(answer))
    except BaseException as exc:
        await stages.record_failure(exc)
        raise
