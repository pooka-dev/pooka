"""Optional tier: a local model finds names, addresses and organisations.

Talks to any OpenAI-compatible endpoint on the machine (Ollama, LM Studio,
vLLM, llama.cpp server). Nothing here leaves the server: the endpoint is
expected to be local, and only text the guard is about to protect is sent.
"""

import json
import logging

import httpx

logger = logging.getLogger(__name__)

ENTITY_KINDS = {"PERSON", "ADDRESS", "ORG"}
_CHUNK_CHARS = 3000

_SYSTEM = (
    "You find personal data in text. List every personal name, street/postal address and "
    "organisation name that appears in the user's text. Copy each one exactly as written. "
    'Reply with JSON only: {"entities": [{"text": "<exact substring>", "type": "PERSON|ADDRESS|ORG"}]}. '
    'If there are none, reply {"entities": []}.'
)


class LocalModelError(RuntimeError):
    """The local model could not be reached or did not answer usefully."""


class LocalEntityDetector:
    def __init__(self, *, base_url: str, model: str, timeout: float) -> None:
        if not model:
            raise LocalModelError("PII_LOCAL_MODEL is not set.")
        try:
            url = httpx.URL(base_url)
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
        except (ValueError, httpx.InvalidURL):
            raise LocalModelError("PII_LOCAL_BASE_URL must point to loopback.") from None
        import openai

        self.model = model
        self._client = openai.AsyncOpenAI(
            base_url=str(url),
            api_key="local",
            timeout=timeout,
            max_retries=0,
            http_client=httpx.AsyncClient(timeout=timeout, trust_env=False, follow_redirects=False),
        )

    async def close(self) -> None:
        await self._client.close()

    async def find(self, text: str) -> list[tuple[str, str]]:
        """(substring, kind) pairs found in ``text``; only exact substrings are kept."""
        found: list[tuple[str, str]] = []
        for start in range(0, len(text), _CHUNK_CHARS):
            chunk = text[start : start + _CHUNK_CHARS]
            if chunk.strip():
                found.extend(await self._find_chunk(chunk))
        seen: set[str] = set()
        unique = []
        for value, kind in found:
            if value not in seen:
                seen.add(value)
                unique.append((value, kind))
        return unique

    async def _find_chunk(self, chunk: str) -> list[tuple[str, str]]:
        import openai

        try:
            response = await self._client.chat.completions.create(
                model=self.model,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": _SYSTEM},
                    {"role": "user", "content": chunk},
                ],
            )
            content = response.choices[0].message.content or ""
            entities = json.loads(content)["entities"]
            if not isinstance(entities, list):
                raise LocalModelError("Local detector returned invalid entities.")
        except (
            openai.OpenAIError,
            json.JSONDecodeError,
            AttributeError,
            IndexError,
            KeyError,
            TypeError,
        ) as e:
            raise LocalModelError("Local detector request failed.") from e
        result = []
        for entity in entities:
            if (
                not isinstance(entity, dict)
                or not isinstance(entity.get("text"), str)
                or entity.get("type") not in ENTITY_KINDS
            ):
                raise LocalModelError("Local detector returned an invalid entity.")
            value = str(entity.get("text", "")).strip()
            kind = str(entity.get("type", "")).upper()
            # Only text that is really there: a model that invents or rewrites
            # a value must not plant tokens for strings the user never wrote.
            if kind in ENTITY_KINDS and len(value) >= 2 and value in chunk:
                result.append((value, kind))
        return result
