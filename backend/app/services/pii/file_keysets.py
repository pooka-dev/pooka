"""Seal file token maps with VeilKit inside POOKA's room transaction."""

import base64
import hmac
import json
import os
import secrets
from itertools import chain
from uuid import UUID

from cryptography.fernet import InvalidToken

from app.core.crypto import decrypt_value, is_encrypted
from app.core.exceptions import BadRequestError
from pipeline.file_pseudonyms import (
    OFFICE_SCOPE_REFERENCE,
    TEXT_KEYSET_REFERENCE,
    TOKEN,
    XLSX_PATH_REFERENCE,
    Vault,
)
from pipeline.file_pseudonyms.known_values import OfficeScope

if os.environ.get("POOKA_BUNDLED_VEILKIT") == "1":
    from veilkit._keyset_crypto import _KEY_SALT_BYTES, _KeysetCipher
else:
    from app.services.pii._veilkit_keyset_crypto import _KEY_SALT_BYTES, _KeysetCipher

_PREFIX = "enc:veilkit-v1:"
_DOMAIN = b"pooka/file-pseudonym-keysets/v1"
_MAX_CIPHERTEXT = 4 * 1024 * 1024


def _cipher(secret: str, salt: bytes) -> _KeysetCipher:
    key = hmac.digest(secret.encode(), _DOMAIN, "sha256")
    return _KeysetCipher(key, salt, namespace=_DOMAIN)


def _keyset_id(room: UUID, revision: int) -> str:
    return f"{room.hex}:{revision}"


def _legacy_entries(ciphertext: str, room: UUID, secret: str) -> dict[str, str]:
    document = json.loads(decrypt_value(ciphertext, secret))
    if document["room"] != str(room) or document["version"] != 1:
        raise ValueError
    entries = document["tokens"]
    if not isinstance(entries, dict) or any(
        not isinstance(value, str) for value in entries.values()
    ):
        raise ValueError
    return entries


def _open(ciphertext: str, room: UUID, revision: int, secret: str) -> Vault:
    encoded = ciphertext.removeprefix(_PREFIX)
    data = base64.b64decode(encoded, validate=True)
    salt, payload = data[:_KEY_SALT_BYTES], data[_KEY_SALT_BYTES:]
    entries: dict[str, str] = {}
    paths: dict[str, str] = {}
    scopes: dict[str, OfficeScope] = {}
    text_keysets: dict[str, tuple[str, ...]] = {}
    for _, original in _cipher(secret, salt).open(_keyset_id(room, revision), payload):
        match = TOKEN.match(original)
        if match is not None and match[0] not in entries:
            entries[match[0]] = original[match.end() :]
            continue
        reference = XLSX_PATH_REFERENCE.match(original)
        if reference is not None and reference[0] not in paths:
            paths[reference[0]] = original[reference.end() :]
            continue
        reference = TEXT_KEYSET_REFERENCE.match(original)
        if reference is not None:
            values = json.loads(original[reference.end() :])
            if reference[1] in text_keysets or not isinstance(values, list):
                raise ValueError
            text_keysets[reference[1]] = tuple(values)
            continue
        reference = OFFICE_SCOPE_REFERENCE.match(original)
        if reference is None or reference[0] in scopes:
            raise ValueError
        fields = json.loads(original[reference.end() :])
        values, links, tokens = fields[:3]
        generated_ids = fields[3] if len(fields) == 4 else {}
        if (
            not isinstance(fields, list)
            or len(fields) not in {3, 4}
            or not isinstance(values, list)
            or not isinstance(links, dict)
            or not isinstance(tokens, list)
            or not all(isinstance(token, str) for token in tokens)
            or any(
                not isinstance(record, list)
                or len(record) != 3
                or not all(isinstance(value, str) and value for value in record)
                for record in links.values()
            )
        ):
            raise ValueError
        scopes[reference[0]] = OfficeScope(
            tuple(values),
            {link: tuple(record) for link, record in links.items()},
            frozenset(tokens),
            generated_ids,
        )
    return Vault(entries, excel_paths=paths, office_scopes=scopes, text_keysets=text_keysets)


def load_vault(ciphertext: str, *, room: UUID, revision: int, secret: str) -> Vault:
    try:
        if not is_encrypted(ciphertext) or len(ciphertext) > _MAX_CIPHERTEXT:
            raise ValueError
        if ciphertext.startswith(_PREFIX):
            return _open(ciphertext, room, revision, secret)
        return Vault(_legacy_entries(ciphertext, room, secret))
    except (InvalidToken, ValueError, KeyError, TypeError, RecursionError):
        raise BadRequestError(
            message="이 방의 복원 정보를 열 수 없습니다. 앱 저장소를 확인하세요."
        ) from None


def seal_vault(vault: Vault, *, room: UUID, revision: int, secret: str) -> str:
    salt = secrets.token_bytes(_KEY_SALT_BYTES)
    records = chain(
        vault.entries.items(),
        vault.excel_paths.items(),
        (
            ("pooka-veilkit-text-v1:" + key, json.dumps(values, ensure_ascii=False))
            for key, values in vault.text_keysets.items()
        ),
        (
            (
                key,
                json.dumps(
                    (scope.values, scope.links, sorted(scope.tokens), scope.generated_ids),
                    ensure_ascii=False,
                ),
            )
            for key, scope in vault.office_scopes.items()
        ),
    )
    entries = tuple((ordinal, key + value) for ordinal, (key, value) in enumerate(records, 1))
    try:
        payload = _cipher(secret, salt).seal(_keyset_id(room, revision), entries)
    except ValueError:
        raise BadRequestError(message="이 방의 복원 정보를 저장할 수 없습니다.") from None
    ciphertext = _PREFIX + base64.b64encode(salt + payload).decode("ascii")
    if len(ciphertext) > _MAX_CIPHERTEXT:
        raise BadRequestError(message="이 방의 복원 정보가 저장 한도를 넘습니다.")
    return ciphertext
