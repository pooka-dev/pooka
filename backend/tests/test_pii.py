"""Personal-data pseudonymisation: detection, vault, streaming restore, agent integration."""

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.services.pii import PiiGuard, PiiUnavailableError, PiiVault, detect
from app.services.pii.local import LocalEntityDetector, LocalModelError

TEXT = (
    "홍길동 고객(010-1234-5678, hong@example.com) 주민번호 900101-1234567, "
    "카드 4111 1111 1111 1111, 사업자 220-81-62517, 국민은행 계좌 123-456-789012로 입금. "
    "서버 192.168.0.10, 여권번호 M12345678."
)


# ----------------------------------------------------------------- rules


def test_rules_find_structured_identifiers() -> None:
    found = {(m.kind, m.value) for m in detect(TEXT)}
    assert ("PHONE", "010-1234-5678") in found
    assert ("EMAIL", "hong@example.com") in found
    assert ("RRN", "900101-1234567") in found
    assert ("CARD", "4111 1111 1111 1111") in found
    assert ("BIZNO", "220-81-62517") in found
    assert ("ACCOUNT", "123-456-789012") in found
    assert ("IP", "192.168.0.10") in found
    assert ("PASSPORT", "M12345678") in found


@pytest.mark.parametrize(
    "text",
    [
        "주문번호 991399-1234567",  # month 13: not a registration number
        "카드 4111 1111 1111 1112",  # fails Luhn
        "사업자 220-81-62518",  # wrong checksum
        "주문 123-456-789012 배송",  # account-shaped, no banking keyword
        "모델 M12345678",  # passport-shaped, no keyword
        "고객센터 1588-1234, 버전 1.2.3.4.5",
    ],
)
def test_rules_ignore_lookalikes(text: str) -> None:
    assert not [
        m
        for m in detect(text)
        if m.kind in {"RRN", "CARD", "BIZNO", "ACCOUNT", "PASSPORT", "PHONE", "IP"}
    ]


# ----------------------------------------------------------------- vault


def test_vault_tokens_are_stable_and_encrypted_at_rest(tmp_path: Path) -> None:
    vault = PiiVault(tmp_path / ".pii-vault", "test-key")
    a = vault.token_for("PHONE", "010-1234-5678")
    assert vault.token_for("PHONE", "010-1234-5678") == a == "[PII_PHONE_1]"
    assert vault.token_for("PHONE", "010-9999-0000") == "[PII_PHONE_2]"
    vault.save()
    raw = (tmp_path / ".pii-vault").read_text()
    assert "010-1234-5678" not in raw and raw.startswith("enc:")
    reloaded = PiiVault(tmp_path / ".pii-vault", "test-key")
    assert reloaded.restore("call [PII_PHONE_2]") == "call 010-9999-0000"
    assert reloaded.token_for("PHONE", "010-5555-5555") == "[PII_PHONE_3]"


def test_mask_and_restore_round_trip() -> None:
    guard = PiiGuard(PiiVault(None, "k"))
    masked = guard.mask(TEXT)
    for value in ["010-1234-5678", "hong@example.com", "900101-1234567", "220-81-62517"]:
        assert value not in masked
    assert guard.unmask(masked) == TEXT
    # Altered or unknown tokens are left alone, never guessed.
    assert guard.unmask("[PII_PHONE_9] [PII_PHONE_1") == "[PII_PHONE_9] [PII_PHONE_1"


def test_stream_restore_handles_tokens_split_across_chunks() -> None:
    guard = PiiGuard(PiiVault(None, "k"))
    guard.mask("전화 010-1234-5678")
    stream = guard.stream()
    chunks = ["연락처는 [P", "II_PH", "ONE_1", "] 입니다. 가격은 [10", "%] 할인"]
    out = "".join(stream.feed(c) for c in chunks) + stream.flush()
    assert out == "연락처는 010-1234-5678 입니다. 가격은 [10%] 할인"


# ----------------------------------------------------------- local tier


class _FakeCompletions:
    def __init__(self, payload: Any = None, error: Exception | None = None) -> None:
        self.payload, self.error, self.calls = payload, error, 0

    async def create(self, **kwargs: Any) -> Any:
        self.calls += 1
        if self.error:
            raise self.error
        content = json.dumps(self.payload)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def _detector(completions: _FakeCompletions) -> LocalEntityDetector:
    detector = LocalEntityDetector(base_url="http://localhost:11434/v1", model="m", timeout=5)
    detector._client = SimpleNamespace(chat=SimpleNamespace(completions=completions))  # type: ignore[assignment]
    return detector


@pytest.mark.anyio
async def test_local_tier_adds_names_but_only_exact_substrings() -> None:
    completions = _FakeCompletions(
        {
            "entities": [
                {"text": "홍길동", "type": "PERSON"},
                {"text": "Kim Invented", "type": "PERSON"},
            ]
        }
    )
    guard = PiiGuard(PiiVault(None, "k"), local=_detector(completions))
    await guard.prepare(["홍길동 고객님 안녕하세요"])
    await guard.prepare(["홍길동 고객님 안녕하세요"])  # same text is scanned once
    assert guard.mask("홍길동 님") == "[PII_PERSON_1] 님"
    assert guard.vault.restore("[PII_PERSON_2]") == "[PII_PERSON_2]"
    assert completions.calls == 1


@pytest.mark.anyio
async def test_local_tier_failure_degrades_or_refuses() -> None:
    from openai import APIConnectionError

    error = APIConnectionError(request=SimpleNamespace(method="POST", url="x"))  # type: ignore[arg-type]
    lenient = PiiGuard(PiiVault(None, "k"), local=_detector(_FakeCompletions(error=error)))
    await lenient.prepare(["홍길동 010-1234-5678"])
    assert lenient.degraded and "010-1234-5678" not in lenient.mask("010-1234-5678")
    strict = PiiGuard(
        PiiVault(None, "k"), local=_detector(_FakeCompletions(error=error)), strict=True
    )
    with pytest.raises(PiiUnavailableError):
        await strict.prepare(["홍길동"])


def test_local_tier_requires_a_model_name() -> None:
    with pytest.raises(LocalModelError):
        LocalEntityDetector(base_url="http://localhost:11434/v1", model="", timeout=5)
