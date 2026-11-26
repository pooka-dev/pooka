import re

import pytest

from app.core.config import settings
from app.services.monitoring import summary
from app.services.protected_runtime.privacy import DocumentVault, ProtectionError, RestoredStream


@pytest.mark.parametrize(
    ("value", "suffix", "expected"),
    [
        ("한빛", "는", "은"),
        ("하나", "이", "가"),
        ("서울", "으로", "로"),
        ("서울", "를", "을"),
        ("한빛", "로", "으로"),
        ("하나", "과", "와"),
        ("서울", "가", "이"),
        ("하나", "는", "는"),
        ("ABC", "을", "을"),
        ("상점2", "이", "이"),
        ("서울(본점)", "는", "는"),
    ],
)
def test_particle_changes_only_in_completed_generated_korean_prose(value, suffix, expected):
    with DocumentVault({value: "ORG"}) as vault:
        token = vault.mask(value)
        raw = token + suffix + " 대상입니다."
        assert (
            vault.restore_generated_prose(raw, masked_source="")
            == value + expected + " 대상입니다."
        )
        assert vault.restore(raw) == value + suffix + " 대상입니다."
        stream = RestoredStream(vault)
        assert (
            stream.feed(token[:-1]) + stream.feed(token[-1:] + suffix) + stream.finish()
            == value + suffix
        )


def test_quoted_code_ambiguous_and_verbatim_source_particles_remain_exact():
    with DocumentVault({"서울": "ORG"}) as vault:
        token = vault.mask("서울")
        unsafe = [
            f"> {token}가 작성",
            f"{token}가 연속 인용",
            "",
            f'"{token}가 작성"',
            "“이전 문구",
            f"{token}가 작성”",
            "```text",
            f"{token}가 작성",
            "```",
            f"    {token}가 작성",
            f"`{token}가 작성`",
            f"{token}가량 및 {token}가123",
            f"{token}는 유지.",
        ]
        output = "\n".join([*unsafe, f"{token}가 갱신했습니다."])
        expected = "\n".join([*unsafe, f"{token}이 갱신했습니다."])
        assert vault.restore_generated_prose(
            output, masked_source=f"+{token}는 유지."
        ) == vault.restore(expected)
        for stray in (" [PII:XXX]", " [O9#ff]", " [O1#"):
            with pytest.raises(ProtectionError):
                vault.restore_generated_prose(output + stray, masked_source="")


@pytest.mark.anyio
async def test_monitoring_generated_summary_adjusts_only_after_protected_response(monkeypatch):
    monkeypatch.setattr(settings, "DOCUMENT_LOCAL_MODEL", "fixture")

    async def model(url, headers, payload):
        masked = payload["messages"][1]["content"]
        assert "한빛" not in masked
        token = re.search(r"\[O1#[0-9a-f]+\]", masked)[0]
        return f"{token}는 변경했습니다.\n> {token}는 공지."

    monkeypatch.setattr(summary, "complete_request", model)
    request = summary.SummaryRequest("local", False, "이전", "담당 한빛", {"한빛": "ORG"}, {}, None)
    assert await summary.summarize(request) == "한빛은 변경했습니다.\n> 한빛는 공지."
