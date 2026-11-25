"""Opt-in public web search; the provider receives only the inspected query."""

import asyncio
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import lxml.etree as etree
from lxml import html
from pydantic import BaseModel, Field

from app.core.exceptions import BadRequestError, ExternalServiceError
from app.services.protected_runtime import DocumentVault
from app.services.protected_runtime.ner import ner_spans


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=250)
    allow_external: bool = False


class PublicResult(BaseModel):
    title: str
    url: str


class SearchHandoff(BaseModel):
    browser_url: str


def parse_results(page: bytes) -> list[PublicResult]:
    rows = []
    seen = set()
    doc = html.fromstring(page)
    for elem in doc.xpath(
        '//a[contains(concat(" ", normalize-space(@class), " "), " result__a ")]'
    ):
        url = elem.get("href", "")
        parsed = urlsplit(url)
        if parsed.hostname in {"duckduckgo.com", "html.duckduckgo.com"} and parsed.path == "/l/":
            url = parse_qs(parsed.query).get("uddg", [""])[0]
            parsed = urlsplit(url)
        title = " ".join(elem.text_content().split())
        if (
            not title
            or not parsed.hostname
            or parsed.scheme not in {"http", "https"}
            or parsed.username is not None
            or parsed.password is not None
            or url in seen
        ):
            continue
        rows.append(PublicResult(title=title[:220], url=url))
        seen.add(url)
        if len(rows) == 8:
            break
    return rows


async def public_search(
    body: SearchRequest, terms: dict[str, str], aliases: dict[str, str]
) -> list[PublicResult] | SearchHandoff:
    if not body.allow_external or not body.query.strip():
        raise BadRequestError("검색어와 DuckDuckGo 전송 동의를 확인하세요.")

    def inspect() -> None:
        with DocumentVault(terms, aliases) as vault:
            if vault.mask(body.query, entities=ner_spans(body.query)) != body.query:
                raise BadRequestError("검색어에서 개인정보 또는 보호 용어를 제거하세요.")

    try:
        async with asyncio.timeout(3):
            await asyncio.to_thread(inspect)
        handoff = SearchHandoff(
            browser_url="https://duckduckgo.com/?" + urlencode({"q": body.query})
        )
        async with (
            asyncio.timeout(12),
            httpx.AsyncClient(trust_env=False, follow_redirects=False) as client,
            client.stream(
                "GET", "https://html.duckduckgo.com/html/", params={"q": body.query}
            ) as response,
        ):
            if response.status_code in {202, 403, 429}:
                return handoff
            response.raise_for_status()
            data = bytearray()
            async for chunk in response.aiter_bytes(16384):
                data.extend(chunk)
                if len(data) > 1_000_000:
                    raise ValueError
        return (parse_results(bytes(data)) if data else []) or handoff
    except (httpx.HTTPError, TimeoutError, ValueError, etree.ParserError) as exc:
        raise ExternalServiceError("공개 자료 검색을 완료하지 못했습니다.") from exc
