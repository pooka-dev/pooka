"""Sample text masked with the CLI chat rules on the device, for the settings playground."""

from pydantic import BaseModel, ConfigDict, Field

MASKING_PREVIEW_LIMIT = 4_000


class MaskingPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str = Field(min_length=1, max_length=MASKING_PREVIEW_LIMIT)


class MaskingReplacement(BaseModel):
    token: str
    kind: str
    original: str
    start: int
    end: int


class MaskingPreviewRead(BaseModel):
    masked: str
    replacements: list[MaskingReplacement]
    ner_enabled: bool
    limit: int = MASKING_PREVIEW_LIMIT
