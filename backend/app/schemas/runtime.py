from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AliasChoice(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    alias: str = Field(min_length=1, max_length=256)
    canonical: str = Field(min_length=1, max_length=256)
    kind: Literal["ORG", "PER", "ADDR", "TERM"] = "ORG"
