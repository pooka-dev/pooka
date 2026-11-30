"""Use the pinned VeilKit text API with the authenticated POOKA room vault."""

import re
from codecs import BOM_UTF8
from importlib.metadata import version

from pipeline.file_pseudonyms import (
    _MAX_TEXT,
    MAX_BYTES,
    RESERVED,
    TOKEN,
    Detector,
    FileProtectionError,
    Report,
    Vault,
    validate,
)

ENABLED = version("veilkit") == "0.1.1"
_MARKER = re.compile(r"\[\s*\[\s*veilkit\s*:", re.IGNORECASE)
_TOKEN = re.compile(r"\[\[veilkit:([0-9a-f]{32}):([1-9][0-9]{0,3})\]\]")
_RESTORABLE = re.compile(f"{_TOKEN.pattern}|{TOKEN.pattern}")


def uses_text_keyset(data: bytes) -> bool:
    return _MARKER.search(data.decode("utf-8", errors="replace")) is not None


class _TextKeysets:
    allow_file_snapshots = False

    def __init__(self, vault: Vault) -> None:
        self.vault = vault
        self.pending: dict[str, tuple[str, ...]] = {}

    def _save(self, keyset_id: str, originals: tuple[str, ...]) -> None:
        self.pending[keyset_id] = originals

    def _load(self, keyset_id: str) -> dict[str, str]:
        values = self.pending.get(keyset_id, self.vault.text_keysets.get(keyset_id, ()))
        return {str(index): value for index, value in enumerate(values, 1)}

    def original(self, token: re.Match[str]) -> str | None:
        values = self.pending.get(token[1], self.vault.text_keysets.get(token[1], ()))
        index = int(token[2]) - 1
        return values[index] if index < len(values) else None


def _verify_text(text: str, keysets: _TextKeysets, detect: Detector) -> int:
    cursor = changed = inspected = 0
    keyset_id = None
    for token in _TOKEN.finditer(text):
        gap = text[cursor : token.start()]
        inspected += len(gap)
        _verify_gap(gap, detect, inspected)
        cursor = token.end()
        if keysets.original(token) is None or (keyset_id is not None and keyset_id != token[1]):
            raise FileProtectionError("이 방에서 가명 사본의 검사 정보를 확인할 수 없습니다.")
        keyset_id = token[1]
        changed += 1
    _verify_gap(text[cursor:], detect, inspected + len(text) - cursor)
    return changed


def _verify_gap(text: str, detect: Detector, inspected: int) -> None:
    if inspected > _MAX_TEXT:
        raise FileProtectionError("검사할 텍스트가 파일당 한도를 초과했습니다.")
    if _MARKER.search(text) or RESERVED.search(text) or detect(text):
        raise FileProtectionError("가명 사본에 가려지지 않은 값이 남아 있습니다.")


def mask_text(data: bytes, vault: Vault, detect: Detector) -> tuple[bytes, Report] | None:
    from veilkit import PiiMatch, veil

    validate(data, ".txt")
    text = data.decode("utf-8-sig")
    if len(text) > _MAX_TEXT or RESERVED.search(text) or _MARKER.search(text):
        raise FileProtectionError("예약된 가명 표기가 있거나 검사할 텍스트가 한도를 초과했습니다.")
    spans = detect(text)
    if any(vault.has_shared_token(text[start:end]) for start, end in spans):
        return None

    def match(_: str) -> list[PiiMatch]:
        return [PiiMatch(start, end, "POOKA") for start, end in spans]

    keysets = _TextKeysets(vault)
    masked = veil(text, keysets, detector=match)
    changed = _verify_text(masked.text, keysets, detect)
    output = (BOM_UTF8 if data.startswith(BOM_UTF8) else b"") + masked.text.encode()
    validate(output, ".txt")
    vault.remember_text_keyset(masked.keyset_id, keysets.pending[masked.keyset_id])
    return output, Report(changed, 0)


def verify_text(data: bytes, vault: Vault, detect: Detector) -> None:
    validate(data, ".txt")
    _verify_text(data.decode("utf-8-sig"), _TextKeysets(vault), detect)


def restore_text(data: bytes, vault: Vault) -> tuple[bytes, Report]:
    from veilkit import unveil_with_spans

    validate(data, ".txt")
    text = data.decode("utf-8-sig")
    keysets = _TextKeysets(vault)
    expanded = len(data)
    changed = 0
    groups: dict[str, dict[str, None]] = {}
    originals: dict[str, str] = {}
    for token in _RESTORABLE.finditer(text):
        if token[1] is None:
            original = vault.entries.get(token[0])
            if original is not None:
                originals[token[0]] = original
        else:
            original = keysets.original(token)
            if original is not None:
                groups.setdefault(token[1], {})[token[0]] = None
        if original is not None:
            expanded += len(original.encode()) - len(token[0])
            changed += 1
    if expanded > MAX_BYTES:
        raise FileProtectionError("복원한 파일이 보호 크기 한도를 초과했습니다.")
    unresolved = sum(1 for _ in _MARKER.finditer(text)) - changed
    unresolved += sum(1 for _ in RESERVED.finditer(text))
    for keyset_id, tokens in groups.items():
        projected = unveil_with_spans(" ".join(tokens), keyset_id, keysets)
        originals.update(zip(tokens, (span.original for span in projected.spans), strict=True))
    restored = _RESTORABLE.sub(lambda token: originals.get(token[0], token[0]), text)
    output = (BOM_UTF8 if data.startswith(BOM_UTF8) else b"") + restored.encode()
    validate(output, ".txt")
    return output, Report(changed, unresolved)
