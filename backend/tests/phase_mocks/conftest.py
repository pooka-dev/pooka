"""The offline phase suites must use injected services even on error paths."""

import os
import socket
import subprocess
from collections.abc import Callable, Iterator
from typing import NoReturn

import pytest


@pytest.fixture(autouse=True)
def block_live_io(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    attempted: list[str] = []

    def reject(operation: str) -> Callable[..., NoReturn]:
        def blocked(*args: object, **kwargs: object) -> NoReturn:
            attempted.append(operation)
            raise AssertionError(f"Use a phase mock for {operation}")

        return blocked

    for method in ("connect", "connect_ex", "bind", "sendto", "sendmsg"):
        if hasattr(socket.socket, method):
            monkeypatch.setattr(socket.socket, method, reject(f"socket.{method}"))
    for lookup in ("getaddrinfo", "gethostbyaddr", "gethostbyname", "gethostbyname_ex"):
        monkeypatch.setattr(socket, lookup, reject(f"socket.{lookup}"))
    monkeypatch.setattr(subprocess.Popen, "__init__", reject("subprocess.Popen"))
    for method in ("system", "posix_spawn", "posix_spawnp", "startfile"):
        if hasattr(os, method):
            monkeypatch.setattr(os, method, reject(f"os.{method}"))

    yield
    # A product might catch the exception and return a normal-looking failure response.
    assert not attempted, f"The phase attempted live I/O: {', '.join(attempted)}"
