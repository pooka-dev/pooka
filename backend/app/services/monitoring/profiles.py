"""The ego lite profile, and its signed-in sessions, that a user's page reads and schedules use.

A profile from Chrome or another browser is brought in with ego lite's own import, so the user's
existing sign-ins work without POOKA reading that browser's files. Everything stays on the device.
"""

import asyncio
import json
import os
import shutil
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ExternalServiceError, NotFoundError, ValidationError
from app.repositories import user as user_repo
from app.schemas.browser_profile import (
    BrowserProfiles,
    EgoProfile,
    ImportableProfile,
    ProfileChoice,
    ProfileImport,
)
from app.services.monitoring.browser import _stop, child_environment

_LIST_SECONDS = 20.0
# ego lite keeps one profile store; a new profile is found by comparing lists, so one import at a time.
_IMPORTING = asyncio.Lock()
# Importing copies the source profile's data; a large profile takes a while.
_IMPORT_SECONDS = 180.0
_OUTPUT_LIMIT = 1_000_000
_LIST_SCRIPT = (
    "const rows = (await profiles()).map((p) => ({ id: p.id, name: p.name, default: p.isDefault === true }));\n"
    'console.log("POOKA_PROFILES " + JSON.stringify(rows));\n'
)


async def _ego(*args: str, stdin: str = "", seconds: float) -> tuple[int, str]:
    binary = shutil.which("ego-browser")
    if not binary:
        raise NotFoundError(
            message="ego lite를 찾지 못했습니다. ego lite를 설치한 뒤 다시 시도하세요."
        )
    proc = await asyncio.create_subprocess_exec(
        binary,
        *args,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env=child_environment(),
        start_new_session=os.name == "posix",
    )
    try:
        async with asyncio.timeout(seconds):
            output, _ = await proc.communicate(stdin.encode())
    except TimeoutError as exc:
        _stop(proc)
        raise ExternalServiceError(
            message="ego lite가 제한 시간 안에 응답하지 않았습니다."
        ) from exc
    return proc.returncode or 0, output[:_OUTPUT_LIMIT].decode(errors="replace")


async def list_profiles() -> list[EgoProfile]:
    code, output = await _ego("nodejs", stdin=_LIST_SCRIPT, seconds=_LIST_SECONDS)
    for line in output.splitlines():
        if not code and line.startswith("POOKA_PROFILES "):
            rows = json.loads(line.removeprefix("POOKA_PROFILES "))
            return [EgoProfile.model_validate(row) for row in rows if isinstance(row, dict)]
    raise ExternalServiceError(
        message="ego lite 프로필 목록을 읽지 못했습니다. ego lite를 연 뒤 다시 시도하세요."
    )


def _json(output: str) -> dict[str, Any]:
    start = output.find("{")
    try:
        value = json.loads(output[start:]) if start >= 0 else None
    except json.JSONDecodeError:
        value = None
    return value if isinstance(value, dict) else {}


async def importable_profiles() -> list[ImportableProfile]:
    code, output = await _ego("import", "list", seconds=_LIST_SECONDS)
    data = _json(output)
    if code or data.get("success") is not True:
        return []
    rows = []
    for source in data.get("browser_sources") or []:
        if not isinstance(source, dict) or not isinstance(source.get("browser_source"), str):
            continue
        for item in source.get("profiles") or []:
            if not isinstance(item, dict) or not isinstance(item.get("dir_name"), str):
                continue
            rows.append(
                ImportableProfile(
                    browser=source["browser_source"],
                    browser_name=str(source.get("display_name") or source["browser_source"]),
                    profile=item["dir_name"],
                    name=str(item.get("display_name") or item["dir_name"]),
                    email=item.get("email") or None,
                )
            )
    return rows


class BrowserProfileService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def _user(self, owner: UUID):
        user = await user_repo.get_by_id(self.db, owner)
        if user is None:
            raise NotFoundError(
                message="사용자를 찾지 못했습니다.", details={"user_id": str(owner)}
            )
        return user

    async def read(self, owner: UUID) -> BrowserProfiles:
        user = await self._user(owner)
        if not shutil.which("ego-browser"):
            return BrowserProfiles(available=False, chosen=user.browser_profile)
        profiles, importable = await asyncio.gather(list_profiles(), importable_profiles())
        return BrowserProfiles(
            available=True, chosen=user.browser_profile, profiles=profiles, importable=importable
        )

    async def choose(self, owner: UUID, choice: ProfileChoice) -> BrowserProfiles:
        user = await self._user(owner)
        if choice.profile is not None and choice.profile not in {
            profile.id for profile in await list_profiles()
        }:
            raise ValidationError(
                message="ego lite에 없는 프로필입니다. 목록을 새로 불러온 뒤 다시 고르세요.",
                details={"profile": choice.profile},
            )
        await user_repo.update(
            self.db, db_user=user, update_data={"browser_profile": choice.profile}
        )
        return await self.read(owner)

    async def import_profile(self, owner: UUID, body: ProfileImport) -> BrowserProfiles:
        """Import one detected profile into ego lite and read with it from now on."""
        user = await self._user(owner)
        if not any(
            row.browser == body.browser and row.profile == body.profile
            for row in await importable_profiles()
        ):
            raise ValidationError(message="가져올 수 있는 프로필 목록에 없습니다.")
        if _IMPORTING.locked():
            raise ValidationError(
                message="다른 프로필을 가져오는 중입니다. 끝난 뒤 다시 시도하세요."
            )
        async with _IMPORTING:
            before = {profile.id for profile in await list_profiles()}
            # Never --clear-existing-profiles: the user's other ego lite profiles stay.
            code, output = await _ego(
                "import",
                "--browser",
                body.browser,
                "--profile",
                body.profile,
                "--no-default",
                seconds=_IMPORT_SECONDS,
            )
            if code or _json(output).get("success") is False:
                raise ExternalServiceError(
                    message="ego lite가 프로필을 가져오지 못했습니다. 원래 브라우저를 닫은 뒤 다시 시도하세요."
                )
            try:
                added = [profile for profile in await list_profiles() if profile.id not in before]
            except ExternalServiceError as exc:
                raise ExternalServiceError(
                    message="가져오기는 끝났지만 ego lite 프로필 목록을 다시 읽지 못했습니다. "
                    "목록을 새로 불러와 가져온 프로필을 고르세요."
                ) from exc
        if len(added) != 1:
            raise ValidationError(
                message="가져오기는 끝났지만 새로 생긴 ego lite 프로필을 찾지 못했습니다. "
                "목록에서 가져온 프로필을 직접 고르세요."
            )
        await user_repo.update(self.db, db_user=user, update_data={"browser_profile": added[0].id})
        return await self.read(owner)
