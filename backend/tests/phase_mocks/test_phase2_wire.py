from PIL import Image

from app.schemas.documents import RedactionResult
from tests.phase_mocks.handoffs import PHASE_FIXTURES, PROTECTED_EVIDENCE, desktop_responses


def test_desktop_result_describes_the_scoped_text_and_image_fixtures() -> None:
    result = RedactionResult.model_validate(desktop_responses()["image"])
    assert result.source_file_id != result.redacted_file_id
    lines = PROTECTED_EVIDENCE.splitlines()
    assert result.total_lines == len(lines)
    assert result.redacted_lines == sum("[IMAGE_VALUE_" in line for line in lines)
    with Image.open(PHASE_FIXTURES / "api/files/redacted.png") as picture:
        assert picture.format == "PNG" and picture.size == (result.width, result.height)
