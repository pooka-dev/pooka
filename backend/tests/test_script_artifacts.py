"""React and script artifacts (P04): storage, export formats and the runner-facing description."""

from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.exceptions import BadRequestError
from app.db.base import Base
from app.db.models.conversation import Conversation
from app.db.models.user import User
from app.services.artifacts import (
    build_artifact_tools,
    export_artifact_to_downloads,
    save_artifact_version,
)
from app.services.artifacts.service import export_formats_for_kind

APP = b"export default function App() { return <p className='p-4'>hi</p>; }\n"


@pytest.fixture
async def room_db(tmp_path: Path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'a.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    user_id, room = uuid4(), uuid4()
    async with factory() as db:
        db.add(User(id=user_id, email="react@test.local", hashed_password="x", is_active=True))
        db.add(Conversation(id=room, user_id=user_id, title="React room"))
        await db.commit()
    ws = tmp_path / "ws"
    ws.mkdir()
    yield factory, room, ws
    await engine.dispose()


def test_react_artifacts_export_as_one_html_file_or_jsx_source():
    assert export_formats_for_kind("react") == ["html", "jsx"]


@pytest.mark.anyio
async def test_a_react_artifact_is_stored_as_jsx_and_exports_its_source(room_db):
    factory, room, ws = room_db
    async with factory() as db:
        art, ver = await save_artifact_version(
            db, room=room, workspace=ws, title="매출 차트", kind="react", data=APP
        )
        assert ver.rel_path.endswith(".jsx")
        dest, name = await export_artifact_to_downloads(
            db, workspace=ws, artifact=art, version_num=1, fmt="jsx"
        )

    assert name.endswith(".jsx")
    assert dest.read_bytes() == APP


@pytest.mark.anyio
async def test_react_html_export_writes_the_file_the_app_built(room_db):
    factory, room, ws = room_db
    async with factory() as db:
        art, _ = await save_artifact_version(
            db, room=room, workspace=ws, title="매출 차트", kind="react", data=APP
        )
        with pytest.raises(BadRequestError):
            await export_artifact_to_downloads(
                db, workspace=ws, artifact=art, version_num=1, fmt="html"
            )
        with pytest.raises(BadRequestError):
            await export_artifact_to_downloads(
                db,
                workspace=ws,
                artifact=art,
                version_num=1,
                fmt="html",
                rendered=b"<script>alert(1)</script>",
            )
        built = b"<!doctype html><html><head></head><body>ok</body></html>"
        dest, name = await export_artifact_to_downloads(
            db, workspace=ws, artifact=art, version_num=1, fmt="html", rendered=built
        )

    assert name.endswith(".html")
    assert dest.read_bytes() == built


@pytest.mark.anyio
async def test_a_new_version_in_another_kind_becomes_a_new_artifact(room_db):
    factory, room, ws = room_db
    async with factory() as db:
        html_art, _ = await save_artifact_version(
            db, room=room, workspace=ws, title="표", kind="html", data=b"<table></table>"
        )
        react_art, ver = await save_artifact_version(
            db,
            room=room,
            workspace=ws,
            title="표",
            kind="react",
            data=APP,
            artifact_id=html_art.id,
        )

    assert react_art.id != html_art.id
    assert react_art.kind == "react" and ver.version == 1
    assert html_art.kind == "html" and html_art.current_version == 1


def test_runners_are_told_what_react_artifacts_may_use(tmp_path):
    tool = next(
        t
        for t in build_artifact_tools(workspace_dir=tmp_path, room=uuid4())
        if t.name == "create_artifact"
    )
    assert "react" in tool.input_schema["properties"]["kind"]["enum"]
    for name in ("'react'", "'recharts'", "'lucide-react'", "Tailwind", "no network requests"):
        assert name in tool.description


@pytest.mark.anyio
async def test_repeating_a_kind_change_reuses_that_kinds_artifact(room_db):
    factory, room, ws = room_db
    async with factory() as db:
        html_art, _ = await save_artifact_version(
            db, room=room, workspace=ws, title="표", kind="html", data=b"<table></table>"
        )
        first, _ = await save_artifact_version(
            db, room=room, workspace=ws, title="표", kind="react", data=APP, artifact_id=html_art.id
        )
        second, ver = await save_artifact_version(
            db, room=room, workspace=ws, title="표", kind="react", data=APP, artifact_id=html_art.id
        )
        third, _ = await save_artifact_version(
            db, room=room, workspace=ws, title="표", kind="react", data=APP
        )

    assert first.id == second.id == third.id
    assert ver.version == 2
