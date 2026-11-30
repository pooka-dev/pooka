"""Suspend narrowly supported Office external hyperlinks in qualification copies."""

import re
from collections.abc import Callable
from urllib.parse import urlsplit

from .errors import FileProtectionError

LinkTransform = Callable[[str, str, str], str]
PLACEHOLDER = re.compile(r"about:blank#pooka-link-[0-9a-f]{32}")
LINK_ERROR = "가명 사본의 외부 링크를 안전하게 확인할 수 없습니다."


def validate_target(target: str) -> None:
    try:
        uri = urlsplit(target)
        if (
            len(target) <= 8192
            and target.isprintable()
            and not any(char.isspace() or char == "\\" for char in target)
            and (
                (uri.scheme == "mailto" and not uri.netloc and uri.path)
                or (
                    uri.scheme in {"http", "https"}
                    and uri.hostname
                    and uri.username is None
                    and uri.password is None
                    and (uri.port is None or 0 < uri.port < 65536)
                )
            )
        ):
            return
    except ValueError:
        pass
    raise FileProtectionError(LINK_ERROR)
