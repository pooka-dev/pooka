"""Mask sample text the way CLI chat does, in a throwaway vault, for the settings playground.

Nothing is stored, logged or sent: the vault lives only for this call and the result goes back
to the signed-in user who typed the sample.
"""

from collections.abc import Callable

from app.schemas.masking_preview import MaskingPreviewRead, MaskingReplacement
from app.services.protected_runtime.engines import _prepare_projection
from app.services.protected_runtime.ner import active_profile, ner_spans
from app.services.protected_runtime.privacy import DocumentVault, ProtectionError, token_parts


def _project(
    text: str,
) -> Callable[[DocumentVault], tuple[str, list[tuple[int, int, str]]]]:
    def project(vault: DocumentVault) -> tuple[str, list[tuple[int, int, str]]]:
        found: list[tuple[int, int, str]] = []
        masked = vault.mask(
            text,
            entities=ner_spans(text),
            on_replacement=lambda start, end, token: found.append((start, end, token)),
        )
        return masked, found

    return project


async def preview_masking(text: str) -> MaskingPreviewRead:
    try:
        text.encode()
    except UnicodeEncodeError as exc:
        raise ProtectionError(message="입력에 지원하지 않는 문자가 있습니다.") from exc
    # No room dictionary: the sample is checked with the rules and NER only.
    vault, (masked, found) = await _prepare_projection(
        _project(text), {}, {}, timeout=10.0, wait_for_slot=True
    )
    with vault:
        replacements = [
            MaskingReplacement(
                token=token,
                kind=(token_parts(token) or ("?", 0, ""))[0],
                original=text[start:end],
                start=start,
                end=end,
            )
            for start, end, token in found
        ]
    return MaskingPreviewRead(
        masked=masked,
        replacements=replacements,
        ner_enabled=active_profile()[0] is not None,
    )
