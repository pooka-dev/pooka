"""PiiGuard masks and restores one model turn, including its tool calls."""

import hashlib
import logging
import re
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.services.pii.local import LocalEntityDetector, LocalModelError
from app.services.pii.rules import detect
from app.services.pii.vault import TOKEN_RE, PiiVault

logger = logging.getLogger(__name__)

# A suffix that may be the start of a token: hold it back while streaming.
_PARTIAL_TOKEN_RE = re.compile(r"\[(?:P(?:I(?:I(?:_(?:[A-Z]+(?:_\d*)?)?)?)?)?)?$")


class PiiUnavailableError(RuntimeError):
    """Strict mode: the configured detection tier could not run, so nothing is sent."""


class PiiGuard:
    """Masks personal data before the model sees it and restores it afterwards."""

    def __init__(
        self,
        vault: PiiVault,
        *,
        local: LocalEntityDetector | None = None,
        strict: bool = False,
        block_images: bool = True,
    ) -> None:
        self.vault = vault
        self.local = local
        self.strict = strict
        self.block_images = block_images
        self._scanned: set[str] = set()
        self.degraded = False

    # --------------------------------------------------------------- detect

    def _register_rules(self, text: str) -> None:
        for match in detect(text):
            self.vault.token_for(match.kind, match.value)

    async def prepare(self, texts: Iterable[str]) -> None:
        """Find personal data in new text: rules always, the local model when enabled."""
        before = len(self.vault)
        for text in texts:
            if not text:
                continue
            self._register_rules(text)
            if self.local is None:
                continue
            digest = hashlib.sha256(text.encode()).hexdigest()
            if digest in self._scanned:
                continue
            try:
                for value, kind in await self.local.find(text):
                    self.vault.token_for(kind, value)
                self._scanned.add(digest)
            except LocalModelError as e:
                if self.strict:
                    raise PiiUnavailableError(str(e)) from e
                logger.warning("PII local model unavailable, rules only: %s", e)
                self.degraded = True
        if len(self.vault) != before:
            self.vault.save()

    # ----------------------------------------------------------------- mask

    def mask(self, text: str) -> str:
        if not text:
            return text
        self._register_rules(text)
        return self.vault.replace_known(text)

    def mask_obj(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.mask(value)
        if isinstance(value, list):
            return [self.mask_obj(v) for v in value]
        if isinstance(value, tuple):
            return tuple(self.mask_obj(v) for v in value)
        if isinstance(value, dict):
            masked = {self.mask_obj(k): self.mask_obj(v) for k, v in value.items()}
            if len(masked) != len(value):
                raise PiiUnavailableError("A protected object has conflicting field names.")
            return masked
        return value

    def tokens_in(self, text: str) -> Counter[str]:
        """Count of tokens by kind in already-masked ``text`` (for the user-facing notice)."""
        kinds: Counter[str] = Counter()
        for token in {m.group(0) for m in TOKEN_RE.finditer(text)}:
            kind = self.vault.kind_of(token)
            if kind:
                kinds[kind] += 1
        return kinds

    # -------------------------------------------------------------- restore

    def unmask(self, text: str) -> str:
        return self.vault.restore(text)

    def unmask_obj(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.unmask(value)
        if isinstance(value, list):
            return [self.unmask_obj(v) for v in value]
        if isinstance(value, tuple):
            return tuple(self.unmask_obj(v) for v in value)
        if isinstance(value, dict):
            return {self.unmask_obj(k): self.unmask_obj(v) for k, v in value.items()}
        return value

    def stream(self) -> "StreamUnmasker":
        return StreamUnmasker(self)


class StreamUnmasker:
    """Restores tokens in streamed text whose tokens may arrive split across chunks."""

    def __init__(self, guard: PiiGuard) -> None:
        self.guard = guard
        self._pending = ""

    def feed(self, chunk: str) -> str:
        text = self._pending + chunk
        held = _PARTIAL_TOKEN_RE.search(text)
        if held:
            self._pending = text[held.start() :]
            text = text[: held.start()]
        else:
            self._pending = ""
        return self.guard.unmask(text)

    def flush(self) -> str:
        text, self._pending = self._pending, ""
        return self.guard.unmask(text)


def build_guard(workspace: Path | None) -> PiiGuard | None:
    """The guard for a conversation, or None when PII protection is off."""
    if settings.PII_MODE == "off":
        return None
    vault = PiiVault(None, settings.SECRET_KEY)
    local = None
    if settings.PII_MODE == "local":
        try:
            local = LocalEntityDetector(
                base_url=settings.PII_LOCAL_BASE_URL,
                model=settings.PII_LOCAL_MODEL,
                timeout=settings.PII_LOCAL_TIMEOUT_SECONDS,
            )
        except LocalModelError as e:
            if settings.PII_STRICT:
                raise PiiUnavailableError(str(e)) from e
            logger.warning("PII local tier disabled: %s", e)
    return PiiGuard(
        vault, local=local, strict=settings.PII_STRICT, block_images=settings.PII_BLOCK_IMAGES
    )
