"""Reads and schedules use the user's chosen ego lite profile, or ego lite's own default one."""

import json
import shutil
import sys
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.exceptions import ValidationError
from app.schemas.browser_profile import ProfileChoice, ProfileImport
from app.services.monitoring import browser, profiles
from app.services.monitoring.profiles import BrowserProfileService

# Runs the product read script in Node with only the ego lite API replaced.
_PROBE = """\
import assert from "node:assert/strict";

const [list, expected] = JSON.parse(process.argv[1]);
let used = null;
const space = {
  spaceId: 1,
  page: () => ({
    goto: async () => {},
    cdp: async () => ({ identifier: "quiet" }),
    evaluate: async () => ({ text: "본문" }),
  }),
  tabs: async () => [],
  handOff: async () => {},
  finish: async () => {},
};
globalThis.profiles = async () => list;
globalThis.taskSpace = async (_name, options) => { used = options.profileId; return space; };
globalThis.takeOverTaskSpace = async () => space;
const chunks = [];
for await (const chunk of process.stdin) chunks.push(chunk);
await import("data:text/javascript;base64," + Buffer.concat(chunks).toString("base64"));
assert.equal(used, expected);
"""

PEOPLE = [{"id": "Profile 3", "name": "가족"}, {"id": "Profile 1", "name": "나", "isDefault": True}]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("listed", "chosen", "used", "status"),
    [
        (PEOPLE, None, "Profile 1", "COLLECTED"),
        (PEOPLE, "Profile 3", "Profile 3", "COLLECTED"),
        (PEOPLE, "Profile 9", None, "BROWSER_ERROR"),
        ([{"id": "only"}], None, "only", "COLLECTED"),
    ],
)
async def test_a_read_uses_the_chosen_or_default_profile_never_the_first_listed(
    monkeypatch: pytest.MonkeyPatch, listed: list, chosen: str | None, used: str | None, status: str
) -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is needed to run the read script")
    launch = browser.asyncio.create_subprocess_exec

    async def start(binary: str, command: str, **kwargs: Any):
        return await launch(
            node, "--input-type=module", "--eval", _PROBE, json.dumps([listed, used]), **kwargs
        )

    monkeypatch.setattr(
        browser.shutil, "which", lambda name: "ego" if name == "ego-browser" else None
    )
    monkeypatch.setattr(browser.asyncio, "create_subprocess_exec", start)

    result = await browser.capture_page(
        uuid4(), "https://example.com/", "main", None, ego_profile=chosen
    )

    assert result.status == status
    if status == "BROWSER_ERROR":
        assert result.reason == "no_profile"


def fake_ego(tmp_path: Path) -> tuple[Path, Path]:
    """ego-browser stand-in: lists profiles from a file and imports by appending one."""
    binary, state = tmp_path / "ego-browser", tmp_path / "state.json"
    state.write_text(json.dumps({"profiles": PEOPLE, "calls": []}))
    binary.write_text(
        f"#!{sys.executable}\n"
        + dedent(
            f"""
            import json, sys
            from pathlib import Path
            path = Path({str(state)!r})
            state = json.loads(path.read_text())
            args = sys.argv[1:]
            state["calls"].append(args)
            if args == ["nodejs"]:
                sys.stdin.read()
                rows = [{{"id": p["id"], "name": p["name"], "default": p.get("isDefault", False)}}
                        for p in state["profiles"]]
                print("POOKA_PROFILES " + json.dumps(rows))
            elif args == ["import", "list"]:
                print(json.dumps({{"success": True, "browser_sources": [{{
                    "browser_source": "chrome", "display_name": "Chrome",
                    "profiles": [{{"dir_name": "Default", "display_name": "업무", "email": "me@example.com"}}]}}]}}))
            elif args[0] == "import":
                state["profiles"].append({{"id": "Profile 4", "name": "업무 (Chrome)"}})
                print(json.dumps({{"success": True}}))
            path.write_text(json.dumps(state))
            """
        )
    )
    binary.chmod(0o700)
    return binary, state


@pytest.fixture
def ego(tmp_path, monkeypatch):
    binary, state = fake_ego(tmp_path)
    monkeypatch.setattr(profiles.shutil, "which", lambda name: str(binary))
    user = SimpleNamespace(id=uuid4(), browser_profile=None)

    async def update(db, *, db_user, update_data):
        for key, value in update_data.items():
            setattr(db_user, key, value)
        return db_user

    repo = SimpleNamespace(get_by_id=AsyncMock(return_value=user), update=update)
    monkeypatch.setattr(profiles, "user_repo", repo)
    return BrowserProfileService(AsyncMock()), user, state


@pytest.mark.anyio
async def test_profiles_list_the_default_and_importable_ones(ego) -> None:
    service, user, _ = ego
    listed = await service.read(user.id)
    assert listed.available and listed.chosen is None
    assert [(p.id, p.default) for p in listed.profiles] == [
        ("Profile 3", False),
        ("Profile 1", True),
    ]
    assert [(p.browser, p.profile, p.email) for p in listed.importable] == [
        ("chrome", "Default", "me@example.com")
    ]


@pytest.mark.anyio
async def test_only_a_listed_profile_can_be_chosen(ego) -> None:
    service, user, _ = ego
    with pytest.raises(ValidationError):
        await service.choose(user.id, ProfileChoice(profile="Profile 9"))
    assert (await service.choose(user.id, ProfileChoice(profile="Profile 3"))).chosen == "Profile 3"
    assert (await service.choose(user.id, ProfileChoice(profile=None))).chosen is None


@pytest.mark.anyio
async def test_an_import_keeps_other_profiles_and_reads_with_the_imported_one(ego) -> None:
    service, user, state = ego
    with pytest.raises(ValidationError):
        await service.import_profile(user.id, ProfileImport(browser="chrome", profile="Profile 7"))

    listed = await service.import_profile(
        user.id, ProfileImport(browser="chrome", profile="Default")
    )

    assert listed.chosen == "Profile 4" and user.browser_profile == "Profile 4"
    imports = [
        call
        for call in json.loads(state.read_text())["calls"]
        if call[:2] == ["import", "--browser"]
    ]
    assert imports == [["import", "--browser", "chrome", "--profile", "Default", "--no-default"]]


@pytest.mark.anyio
async def test_an_import_that_adds_no_profile_asks_the_user_to_choose(ego, tmp_path) -> None:
    service, user, state = ego
    script = (
        (tmp_path / "ego-browser")
        .read_text()
        .replace('state["profiles"].append({"id": "Profile 4", "name": "업무 (Chrome)"})', "pass")
    )
    (tmp_path / "ego-browser").write_text(script)

    with pytest.raises(ValidationError, match="직접 고르세요"):
        await service.import_profile(user.id, ProfileImport(browser="chrome", profile="Default"))
    assert user.browser_profile is None
