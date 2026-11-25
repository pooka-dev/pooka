"""Bounded loopback model configuration and HTTP client disconnect handling."""

import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar

import httpx
from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field

from app.services.protected_runtime.privacy import ProtectionError

T = TypeVar("T")


class LocalModelConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    base_url: str = Field(min_length=1, max_length=256)
    model: str = Field(max_length=256)


def loopback(value: str) -> str:
    try:
        url = httpx.URL(value)
        if (
            url.scheme not in {"http", "https"}
            or url.host not in {"localhost", "127.0.0.1", "::1"}
            or url.username
            or url.password
            or url.query
            or url.fragment
        ):
            raise ValueError
        if url.host == "localhost":
            url = url.copy_with(host="127.0.0.1")
        return str(url).rstrip("/")
    except (httpx.InvalidURL, ValueError):
        raise ProtectionError(message="추론 서버는 기기 루프백 주소로 설정하세요.") from None


async def until_disconnect(request: Request, work: Coroutine[Any, Any, T]) -> T:
    """Call only after request-body consumption. Cancels children if the peer disappears."""

    async def watch() -> None:
        while True:
            if (await request.receive())["type"] == "http.disconnect":
                return

    if await request.is_disconnected():
        work.close()
        raise asyncio.CancelledError
    task = asyncio.create_task(work)
    watcher = asyncio.create_task(watch())
    try:
        await asyncio.wait((watcher, task), return_when=asyncio.FIRST_COMPLETED)
        if task.done():
            return task.result()
        raise asyncio.CancelledError
    finally:
        for child in (watcher, task):
            if not child.done():
                child.cancel()
        await asyncio.gather(watcher, task, return_exceptions=True)
