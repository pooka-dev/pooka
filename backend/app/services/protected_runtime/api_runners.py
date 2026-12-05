"""Chat runners that call a model provider with the user's own API key.

The desktop app keeps each key encrypted in the OS keychain and hands it to this process at
start-up or when the user saves it. The key lives only in this process's memory: it is not
written to SQLite, logs, analytics or any CLI child's environment, and responses show its last
four characters at most.
"""

import asyncio
import logging
import re
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx
import httpx2
from anthropic import AsyncAnthropic
from google import genai
from google.genai import types as genai_types
from openai import AsyncOpenAI
from pydantic_ai import Agent
from pydantic_ai.exceptions import (
    ModelAuthenticationError,
    ModelHTTPError,
    ModelQuotaExceededError,
    ModelRateLimitError,
)
from pydantic_ai.models import Model
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.models.google import GoogleModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.providers.google import GoogleProvider
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.settings import ModelSettings

from app.core.exceptions import ExternalServiceError, ValidationError
from app.schemas.runtime import ApiEngine, ApiKeyStatus, CliEffort

logger = logging.getLogger(__name__)

ApiEffort = Literal["low", "medium", "high"]
_EFFORTS: dict[str, ApiEffort] = {"low": "low", "medium": "medium", "high": "high"}
API_EFFORTS: tuple[ApiEffort, ...] = tuple(_EFFORTS.values())
_KEY_MIN = 20
_KEY_MAX = 512
_LIST_SECONDS = 10.0
_RUN_TIMEOUT = 120.0
# A failed model listing is not retried on every Runtime Doctor poll.
_LIST_RETRY_SECONDS = 60.0
_INSTRUCTIONS = (
    "You are the chat assistant in POOKA, a desktop workspace. Names, numbers and other private "
    "values in the conversation may be replaced with placeholder tokens. Keep every placeholder "
    "token exactly as written, and do not ask what it stands for. Answer in the user's language."
)


@dataclass(frozen=True)
class ApiProvider:
    label: str
    host: str
    # Pinned so that inherited SDK variables (`OPENAI_BASE_URL`, `ANTHROPIC_BASE_URL`, Vertex AI
    # switches) or proxies cannot send the key and chat anywhere but the host the screen shows.
    base_url: str
    console_url: str
    # The release's candidate: leads models without release dates, and stands in until the
    # key's list is read. The key's own list decides what is offered.
    default_model: str
    prefix: str
    excluded: tuple[str, ...] = ()


PROVIDERS: dict[ApiEngine, ApiProvider] = {
    "anthropic": ApiProvider(
        label="Anthropic API",
        host="api.anthropic.com",
        base_url="https://api.anthropic.com",
        console_url="https://platform.claude.com/settings/keys",
        default_model="claude-opus-5-5",
        prefix="claude-",
    ),
    "openai": ApiProvider(
        label="OpenAI API",
        host="api.openai.com",
        base_url="https://api.openai.com/v1",
        console_url="https://platform.openai.com/api-keys",
        default_model="gpt-5.6-sol",
        prefix="gpt-",
        # Audio, image and search models, and Responses-only models the chat API cannot run.
        excluded=(
            "audio",
            "realtime",
            "image",
            "tts",
            "transcribe",
            "search",
            "instruct",
            "-pro",
            "codex",
        ),
    ),
    "google": ApiProvider(
        label="Google API",
        host="generativelanguage.googleapis.com",
        base_url="https://generativelanguage.googleapis.com/",
        console_url="https://aistudio.google.com/apikey",
        default_model="gemini-4-argon",
        prefix="gemini-",
        excluded=("embedding", "image", "tts", "live", "audio"),
    ),
}


class ApiKeyRejected(ValidationError):
    """The provider refused the key, or the key could not be checked."""


@dataclass
class _Connection:
    key: str = field(repr=False)
    models: list[str] | None = None
    # A listing that failed: when to try again, and whether the provider refused the key.
    retry_at: float = 0.0
    rejected: bool = False


_connections: dict[ApiEngine, _Connection] = {}
_listing: dict[ApiEngine, asyncio.Lock] = {}


def _usable(engine: ApiEngine, model_id: str) -> bool:
    provider = PROVIDERS[engine]
    return model_id.startswith(provider.prefix) and not any(
        word in model_id for word in provider.excluded
    )


def _version(model_id: str) -> tuple[tuple[int, int | str], ...]:
    return tuple(
        (1, int(part)) if part.isdigit() else (0, part) for part in re.findall(r"\d+|\D+", model_id)
    )


def _order(engine: ApiEngine, listed: list[tuple[str, float | None]]) -> list[str]:
    """Newest first by the provider's release date. Without dates (Google), the release's
    candidate leads, then stable models before previews, then higher version numbers."""
    created = {model_id: when or 0.0 for model_id, when in listed if _usable(engine, model_id)}
    candidate = PROVIDERS[engine].default_model
    return sorted(
        created,
        key=lambda model_id: (
            created[model_id],
            model_id == candidate,
            not any(word in model_id for word in ("preview", "exp")),
            _version(model_id),
        ),
        reverse=True,
    )


@asynccontextmanager
async def _client(engine: ApiEngine, key: str, timeout: float) -> AsyncGenerator[Any]:
    """The provider's SDK client on its pinned host, ignoring proxy and endpoint variables."""
    base_url = PROVIDERS[engine].base_url
    if engine == "anthropic":
        async with AsyncAnthropic(
            api_key=key,
            base_url=base_url,
            max_retries=0,
            http_client=httpx2.AsyncClient(timeout=timeout, trust_env=False),
        ) as client:
            yield client
        return
    if engine == "openai":
        async with AsyncOpenAI(
            api_key=key,
            base_url=base_url,
            max_retries=0,
            http_client=httpx2.AsyncClient(timeout=timeout, trust_env=False),
        ) as client:
            yield client
        return
    http = httpx.AsyncClient(timeout=timeout, trust_env=False)
    client = genai.Client(
        api_key=key,
        vertexai=False,
        http_options=genai_types.HttpOptions(base_url=base_url, httpx_async_client=http),
    )
    try:
        yield client
    finally:
        await client.aio.aclose()
        await http.aclose()


async def _list_models(engine: ApiEngine, key: str) -> list[tuple[str, float | None]]:
    """Ask the provider which models this key can use, with release times where it reports them.
    Listing models is not billed."""
    async with asyncio.timeout(_LIST_SECONDS), _client(engine, key, _LIST_SECONDS) as client:
        if engine == "anthropic":
            return [
                (model.id, model.created_at.timestamp())
                async for model in client.models.list(limit=100)
            ]
        if engine == "openai":
            return [(model.id, float(model.created)) async for model in client.models.list()]
        names: list[tuple[str, float | None]] = []
        async for model in await client.aio.models.list(config={"page_size": 100}):
            if model.name and "generateContent" in (model.supported_actions or ["generateContent"]):
                names.append((model.name.removeprefix("models/"), None))
        return names


def _status_code(exc: BaseException) -> int | None:
    for name in ("status_code", "code"):
        value = getattr(exc, name, None)
        if isinstance(value, int):
            return value
    return None


def _rejection(engine: ApiEngine, exc: BaseException) -> ApiKeyRejected:
    # The provider's own message is not shown: some providers echo request details.
    provider = PROVIDERS[engine]
    code = _status_code(exc)
    if isinstance(exc, TimeoutError) or code is None:
        message = f"{provider.host}에 연결하지 못했습니다. 네트워크 연결을 확인하세요."
        reason = "network"
    elif code in (400, 401):
        message = "키가 올바르지 않습니다. 공급자 콘솔에서 키를 확인하세요."
        reason = "invalid"
    elif code == 403:
        message = "이 키로는 모델 목록을 볼 권한이 없습니다. 조직 정책이나 키 권한을 확인하세요."
        reason = "forbidden"
    elif code == 429:
        message = "요청 한도에 걸렸습니다. 잠시 뒤 다시 시도하세요."
        reason = "rate_limited"
    else:
        message = f"{provider.label}가 키를 확인하지 못했습니다(HTTP {code})."
        reason = "provider"
    return ApiKeyRejected(message=message, details={"engine": engine, "reason": reason})


def _status(engine: ApiEngine) -> ApiKeyStatus:
    connection = _connections.get(engine)
    if connection is None:
        return ApiKeyStatus(engine=engine, connected=False)
    return ApiKeyStatus(
        engine=engine,
        connected=True,
        rejected=connection.rejected,
        hint=connection.key[-4:],
        models=connection.models,
    )


def key_status(engine: ApiEngine) -> ApiKeyStatus:
    return _status(engine)


async def connect(engine: ApiEngine, key: str, *, verify: bool) -> ApiKeyStatus:
    """Hold a key for this run. A new key is checked against the provider before it is kept."""
    key = key.strip()
    if (
        not _KEY_MIN <= len(key) <= _KEY_MAX
        or any(ch.isspace() for ch in key)
        or not key.isprintable()
    ):
        raise ApiKeyRejected(
            message="API 키 형식이 아닙니다.", details={"engine": engine, "reason": "format"}
        )
    models = None
    if verify:
        try:
            models = _order(engine, await _list_models(engine, key))
        except Exception as exc:
            raise _rejection(engine, exc) from None
        if not models:
            raise ApiKeyRejected(
                message="이 키로 쓸 수 있는 대화 모델이 없습니다.",
                details={"engine": engine, "reason": "no_models"},
            )
    _connections[engine] = _Connection(key=key, models=models)
    return _status(engine)


def disconnect(engine: ApiEngine) -> ApiKeyStatus:
    _connections.pop(engine, None)
    return _status(engine)


def connected(engine: ApiEngine) -> bool:
    connection = _connections.get(engine)
    return connection is not None and not connection.rejected


async def available_models(engine: ApiEngine) -> list[str]:
    """The key's chat models, newest first. Listed once per key; a failure waits a minute."""
    connection = _connections.get(engine)
    if connection is None:
        return []
    async with _listing.setdefault(engine, asyncio.Lock()):
        if connection.models is None and time.monotonic() >= connection.retry_at:
            try:
                connection.models = (
                    _order(engine, await _list_models(engine, connection.key)) or None
                )
            except Exception as exc:
                connection.retry_at = time.monotonic() + _LIST_RETRY_SECONDS
                connection.rejected = _status_code(exc) in (401, 403)
                logger.info("Could not list %s models.", engine)
    return connection.models or [PROVIDERS[engine].default_model]


def _model(engine: ApiEngine, model_id: str, client: Any) -> Model:
    if engine == "anthropic":
        return AnthropicModel(model_id, provider=AnthropicProvider(anthropic_client=client))
    if engine == "openai":
        return OpenAIChatModel(model_id, provider=OpenAIProvider(openai_client=client))
    return GoogleModel(model_id, provider=GoogleProvider(client=client))


def _run_error(engine: ApiEngine, exc: BaseException) -> ExternalServiceError:
    provider = PROVIDERS[engine]
    if isinstance(exc, ModelAuthenticationError):
        message = f"{provider.label} 키가 거부됐습니다. 설정에서 키를 다시 연결하세요."
    elif isinstance(exc, ModelQuotaExceededError):
        message = f"{provider.label} 사용 한도나 결제 상태를 확인하세요."
    elif isinstance(exc, ModelRateLimitError):
        message = f"{provider.label} 요청 한도에 걸렸습니다. 잠시 뒤 다시 보내세요."
    elif isinstance(exc, ModelHTTPError):
        message = f"{provider.label}가 요청을 처리하지 못했습니다(HTTP {exc.status_code})."
    else:
        message = f"{provider.label}에 연결하지 못했습니다."
    return ExternalServiceError(message=message, details={"engine": engine})


async def stream_api(
    engine: ApiEngine,
    _binary: str,
    _cwd: str,
    text: str,
    effort: CliEffort,
    *,
    model: str | None = None,
    fast: bool = False,
) -> AsyncGenerator[str]:
    """Stream one pseudonymized turn as text deltas. The caller restores placeholders."""
    connection = _connections.get(engine)
    if connection is None:
        raise ExternalServiceError(message=f"{PROVIDERS[engine].label} 키를 먼저 연결하세요.")
    model_id = model or (await available_models(engine))[0]
    try:
        async with _client(engine, connection.key, _RUN_TIMEOUT) as client:
            # No max_tokens: PydanticAI sizes it above the thinking budget each model needs.
            agent: Agent[None, str] = Agent(
                _model(engine, model_id, client),
                instructions=_INSTRUCTIONS,
                model_settings=ModelSettings(thinking=_EFFORTS.get(effort, "medium")),
            )
            async with agent.run_stream(text) as result:
                async for delta in result.stream_text(delta=True, debounce_by=None):
                    if delta:
                        yield delta
    except ExternalServiceError:
        raise
    except Exception as exc:
        # Provider and SDK messages are not shown: they can repeat request details.
        raise _run_error(engine, exc) from None
