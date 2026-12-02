"""ego lite profiles a user can read with, and browser profiles ego lite can import."""

from pydantic import BaseModel, ConfigDict, Field


class EgoProfile(BaseModel):
    id: str
    name: str
    default: bool = False


class ImportableProfile(BaseModel):
    browser: str
    browser_name: str
    profile: str
    name: str
    email: str | None = None


class BrowserProfiles(BaseModel):
    available: bool
    chosen: str | None = None
    profiles: list[EgoProfile] = Field(default_factory=list)
    importable: list[ImportableProfile] = Field(default_factory=list)


class ProfileChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # None reads with ego lite's own default profile.
    profile: str | None = Field(default=None, min_length=1, max_length=200)


class ProfileImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    browser: str = Field(min_length=1, max_length=40, pattern=r"^[a-z]+$")
    profile: str = Field(min_length=1, max_length=200)
