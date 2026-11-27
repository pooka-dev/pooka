"""Replay the image→document boundary, CLI preparation, byte-bound send and workbook checks."""

from pathlib import Path
from uuid import UUID

import pytest

from app.services.documents.sources import source_ir
from evals import stages
from evals.corpus_io import asset_path, compare, load_cases
from pipeline import proposal
from pipeline.contracts.documents import CellChange, Evidence, Proposal, Scalar, Target
from pipeline.workbook import ooxml
from tests.phase_mocks.handoffs import PROTECTED_EVIDENCE


@pytest.mark.parametrize("protected_field", [False, True], ids=["amount", "redacted-field"])
def test_document_uses_image_text_standalone(protected_field: bool) -> None:
    ir = source_ir(UUID(int=201), "text", PROTECTED_EVIDENCE.encode(), None)
    units = [unit for unit in ir.units if isinstance(unit, Evidence)]
    assert [u.text for u in units] == ["15000", "[가림] [IMAGE_VALUE_1]"]
    amount, redacted = units
    source = redacted if protected_field else amount
    original = asset_path("tests/fixtures/documents/master.xlsx").read_bytes()
    cell = "A4" if protected_field else "B4"
    (target,) = ooxml.inspect_targets(original, [("Sheet1", cell)])
    value = source.text if protected_field else int(source.text)
    change = CellChange(
        op="set_cell_value",
        target_ref=target.target_ref,
        evidence_refs=[source.evidence_ref],
        value=value,
    )
    candidate = Proposal(schema_version=1, changes=[change])
    targets = {target.target_ref: target}
    evidence = {source.evidence_ref: source}
    if protected_field:
        with pytest.raises(proposal.ProposalError) as error:
            proposal.validate(candidate, targets, evidence, set(evidence))
        assert error.value.code == "INVALID_TOKEN"
        return

    proposal.validate(candidate, targets, evidence, set(evidence))
    assert proposal.supported(value, [source])
    updates: list[tuple[Target, Scalar]] = [(target, value)]
    draft = ooxml.patch_many(original, updates)
    ooxml.verify_copy(original, draft, updates)
    assert ooxml.inspect_targets(draft, [("Sheet1", "B4")])[0].expected_value == 15000
    assert target.expected_value == 12000


# Confirm registered product adapters still accept the stored inputs independently. Their
# scripted transports expose outbound bytes and counts; they never require a signed-in CLI.
@pytest.mark.anyio
@pytest.mark.parametrize(
    "case_id",
    [
        "core.text_bom_crlf",
        "core.bad_utf8",
        "doc.value_only",
        "doc.formula_corrupted",
        "cli.prepare_recent_turns",
        "cli.prepare_without_consent",
        "core.dispatch_true",
        "core.dispatch_body_reencoded",
        "core.restore_number",
        "core.foreign_token",
        "web.prepare_changed",
        "web.prepare_other_account",
    ],
)
async def test_recorded_neighbor_contract(case_id: str, tmp_path: Path) -> None:
    case = load_cases()[case_id]
    observation = await stages.run(case)
    stages.materialize(observation, tmp_path)
    assert (
        compare(
            case,
            {"case_id": case_id, "output": observation.output, "effects": observation.effects},
            tmp_path,
        )
        is None
    )
