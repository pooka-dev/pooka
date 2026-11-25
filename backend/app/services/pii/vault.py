"""Per-conversation token ↔ value store, encrypted at rest."""

import json
import os
import re
from pathlib import Path

from app.core.crypto import decrypt_value, encrypt_value

# Opaque, model-friendly placeholder: [PII_PHONE_1], [PII_PERSON_2], …
TOKEN_RE = re.compile(r"\[PII_([A-Z]+)_(\d+)\]")


class PiiVault:
    """Maps detected values to stable tokens (the same value always gets the same token)."""

    def __init__(self, path: Path | None, key: str) -> None:
        self.path = path
        self._key = key
        self._by_token: dict[str, str] = {}
        self._by_value: dict[str, str] = {}
        self._kinds: dict[str, str] = {}
        self._counters: dict[str, int] = {}
        self._pattern: re.Pattern[str] | None = None
        self._load()

    # ---------------------------------------------------------------- store

    def _load(self) -> None:
        if self.path is None or not self.path.is_file():
            return
        data = json.loads(decrypt_value(self.path.read_text(), self._key))
        for entry in data.get("entries", []):
            self._remember(entry["token"], entry["kind"], entry["value"])

    def save(self) -> None:
        if self.path is None:
            return
        entries = [
            {"token": token, "kind": self._kinds[token], "value": value}
            for token, value in self._by_token.items()
        ]
        payload = encrypt_value(json.dumps({"entries": entries}, ensure_ascii=False), self._key)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(payload)
        os.replace(tmp, self.path)

    def _remember(self, token: str, kind: str, value: str) -> None:
        self._by_token[token] = value
        self._by_value[value] = token
        self._kinds[token] = kind
        match = TOKEN_RE.fullmatch(token)
        if match:
            self._counters[kind] = max(self._counters.get(kind, 0), int(match.group(2)))
        self._pattern = None

    # ---------------------------------------------------------------- tokens

    def __len__(self) -> int:
        return len(self._by_token)

    def clear(self) -> None:
        self._by_token.clear()
        self._by_value.clear()
        self._kinds.clear()
        self._counters.clear()
        self._pattern = None

    def token_for(self, kind: str, value: str) -> str:
        """The token for ``value``, creating one if it is new."""
        token = self._by_value.get(value)
        if token is None:
            number = self._counters.get(kind, 0) + 1
            token = f"[PII_{kind}_{number}]"
            self._remember(token, kind, value)
        return token

    def kind_of(self, token: str) -> str | None:
        return self._kinds.get(token)

    def replace_known(self, text: str) -> str:
        """Replace every known value in ``text`` with its token (longest value first)."""
        if not self._by_value or not text:
            return text
        if self._pattern is None:
            values = sorted(self._by_value, key=len, reverse=True)
            self._pattern = re.compile("|".join(re.escape(v) for v in values))
        return self._pattern.sub(lambda m: self._by_value[m.group(0)], text)

    def restore(self, text: str) -> str:
        """Replace known tokens with their values; unknown or altered tokens stay as they are."""
        if not self._by_token or not text:
            return text
        return TOKEN_RE.sub(lambda m: self._by_token.get(m.group(0), m.group(0)), text)
