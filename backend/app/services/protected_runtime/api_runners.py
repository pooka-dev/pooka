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
from typing import TYPE_CHECKING, Any, Literal

import httpx
import httpx2

from app.core.exceptions import ExternalServiceError, ValidationError
from app.schemas.runtime import ApiEngine, ApiKeyStatus, CliEffort
from pipeline.runtime.cli import MASKED_VALUE_NOTICE

if TYPE_CHECKING:
    from pydantic_ai.models import Model
    from pydantic_ai.usage import RunUsage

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
    "You are the chat assistant in POOKA, a desktop workspace. Answer in the user's language.\n\n"
    + MASKED_VALUE_NOTICE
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


@dataclass(frozen=True)
class TurnUsage:
    """Token counts the provider reported for one turn, normalized by PydanticAI.

    `input_tokens` includes cache reads and writes (Anthropic reports them apart) and
    `output_tokens` includes reasoning (Google reports `thoughtsTokenCount` apart), so
    their sum matches OpenAI's `total_tokens` and Google's `totalTokenCount`.
    """

    engine: ApiEngine
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    @classmethod
    def reported(cls, engine: ApiEngine, model: str, usage: "RunUsage") -> "TurnUsage | None":
        """None when the provider sent no token counts, so nothing is shown or saved."""
        if not usage.input_tokens and not usage.output_tokens:
            return None
        return cls(
            engine=engine,
            model=model,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_read_tokens=usage.cache_read_tokens,
            cache_write_tokens=usage.cache_write_tokens,
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "engine": self.engine,
            "model": self.model,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "cache_write_tokens": self.cache_write_tokens,
        }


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
async def _client(
    engine: ApiEngine, key: str, timeout: float, *, transport: Any = None
) -> AsyncGenerator[Any]:
    """The provider's SDK client on its pinned host, ignoring proxy and endpoint variables.

    `transport` replaces the network in tests (an `httpx2` transport for Anthropic and OpenAI,
    an `httpx` one for Google); the host stays pinned.
    """
    base_url = PROVIDERS[engine].base_url
    if engine == "anthropic":
        from anthropic import AsyncAnthropic

        async with AsyncAnthropic(
            api_key=key,
            base_url=base_url,
            max_retries=0,
            http_client=httpx2.AsyncClient(timeout=timeout, trust_env=False, transport=transport),
        ) as client:
            yield client
        return
    if engine == "openai":
        from openai import AsyncOpenAI

        async with AsyncOpenAI(
            api_key=key,
            base_url=base_url,
            max_retries=0,
            http_client=httpx2.AsyncClient(timeout=timeout, trust_env=False, transport=transport),
        ) as client:
            yield client
        return
    from google import genai
    from google.genai import types as genai_types

    http = httpx.AsyncClient(timeout=timeout, trust_env=False, transport=transport)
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


# Error codes that mean the account's credits, quota or spend limit ran out, so waiting does
# not help. OpenAI sends them with a 429 like a rate limit; Gemini's daily quota is a 429 too.
_QUOTA_CODES = frozenset(
    {
        "billing_error",
        "insufficient_quota",
        "billing_hard_limit_reached",
        "credit_balance_exhausted",
        "organization_spend_limit_exceeded",
        "project_spend_limit_exceeded",
        "api_key_spend_limit_exceeded",
        "organization_usage_limit_exceeded",
        "quota_exceeded",
        "payment_required",
    }
)


def _error_codes(exc: BaseException) -> tuple[set[str], bool]:
    """The provider's error `type`, `code`, `status` and `reason` values, and whether a Gemini
    quota violation names a daily quota. Only these fixed identifiers are read, never messages."""
    codes: set[str] = set()
    daily = False
    for body in (getattr(exc, "body", None), getattr(exc, "details", None)):
        error = body.get("error", body) if isinstance(body, dict) else None
        if not isinstance(error, dict):
            continue
        for name in ("type", "code", "status"):
            if isinstance(value := error.get(name), str):
                codes.add(value)
        for detail in error.get("details") or []:
            if not isinstance(detail, dict):
                continue
            if isinstance(reason := detail.get("reason"), str):
                codes.add(reason)
            for violation in detail.get("violations") or []:
                quota = violation.get("quotaId") if isinstance(violation, dict) else None
                daily = daily or (isinstance(quota, str) and "PerDay" in quota)
    for name in ("type", "code", "status"):
        if isinstance(value := getattr(exc, name, None), str):
            codes.add(value)
    return codes, daily


def _key_problem(engine: ApiEngine, exc: BaseException) -> str:
    """Why a key check failed, from the status codes each provider documents.

    Anthropic: 401 authentication_error, 402 billing_error, 403 permission_error, 429
    rate_limit_error, 529 overloaded_error. OpenAI: 401 invalid key, 403 unsupported region,
    429 rate limit or a quota code such as `insufficient_quota`, 503 overloaded. Gemini: 400
    INVALID_ARGUMENT with reason API_KEY_INVALID, 400 FAILED_PRECONDITION (billing or region),
    403 PERMISSION_DENIED, 429 RESOURCE_EXHAUSTED (a daily quota when a violation says PerDay).
    """
    code = _status_code(exc)
    if isinstance(exc, TimeoutError) or code is None:
        return "network"
    codes, daily = _error_codes(exc)
    if code == 401 or "API_KEY_INVALID" in codes:
        return "invalid"
    if code == 402 or codes & _QUOTA_CODES or daily:
        return "quota"
    if code == 403:
        return "forbidden"
    if code == 429:
        return "rate_limited"
    if engine == "google" and code == 400:
        precondition = codes & {"FAILED_PRECONDITION", "failed_precondition"}
        return "precondition" if precondition else "invalid"
    if code in (500, 502, 503, 504, 529):
        return "unavailable"
    return "provider"


def _rejection(engine: ApiEngine, exc: BaseException) -> ApiKeyRejected:
    # The provider's own message is not shown: some providers echo request details.
    provider = PROVIDERS[engine]
    reason = _key_problem(engine, exc)
    messages = {
        "network": f"{provider.host}에 연결하지 못했습니다. 네트워크 연결을 확인하세요.",
        "invalid": "키가 올바르지 않습니다. 공급자 콘솔에서 키를 확인하세요.",
        "quota": "크레딧이나 사용 한도가 소진됐습니다. 공급자 콘솔에서 결제와 한도를 확인하세요.",
        "forbidden": (
            "이 키로는 모델 목록을 볼 권한이 없습니다. 조직 정책, 키 권한, 지원 지역을 확인하세요."
        ),
        "rate_limited": "요청 한도에 걸렸습니다. 잠시 뒤 다시 시도하세요.",
        "precondition": (
            "이 프로젝트의 결제 설정이나 지역에서는 쓸 수 없습니다. 공급자 콘솔을 확인하세요."
        ),
        "unavailable": (
            f"{provider.label}가 일시적으로 응답하지 않습니다. 잠시 뒤 다시 시도하세요."
        ),
    }
    message = messages.get(
        reason, f"{provider.label}가 키를 확인하지 못했습니다(HTTP {_status_code(exc)})."
    )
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
                connection.rejected = _key_problem(engine, exc) in ("invalid", "forbidden")
                logger.info("Could not list %s models.", engine)
    return connection.models or [PROVIDERS[engine].default_model]


def _model(engine: ApiEngine, model_id: str, client: Any) -> "Model":
    if engine == "anthropic":
        from pydantic_ai.models.anthropic import AnthropicModel
        from pydantic_ai.providers.anthropic import AnthropicProvider

        return AnthropicModel(model_id, provider=AnthropicProvider(anthropic_client=client))
    if engine == "openai":
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.providers.openai import OpenAIProvider

        return OpenAIChatModel(model_id, provider=OpenAIProvider(openai_client=client))
    from pydantic_ai.models.google import GoogleModel
    from pydantic_ai.providers.google import GoogleProvider

    return GoogleModel(model_id, provider=GoogleProvider(client=client))


def _run_error(engine: ApiEngine, exc: BaseException) -> ExternalServiceError:
    """A fixed message for PydanticAI's provider-neutral error categories."""
    from pydantic_ai.exceptions import (
        ModelAuthenticationError,
        ModelContextWindowExceededError,
        ModelHTTPError,
        ModelNotFoundError,
        ModelQuotaExceededError,
        ModelRateLimitError,
        ModelUnavailableError,
    )

    provider = PROVIDERS[engine]
    status = exc.status_code if isinstance(exc, ModelHTTPError) else None
    if isinstance(exc, ModelAuthenticationError) and status == 403:
        message = (
            f"{provider.label} 키에 이 요청 권한이 없습니다. 조직 정책과 지원 지역을 확인하세요."
        )
    elif isinstance(exc, ModelAuthenticationError):
        message = f"{provider.label} 키가 거부됐습니다. 설정에서 키를 다시 연결하세요."
        # Like a refused listing: the runner shows as not ready until a new key is connected.
        if connection := _connections.get(engine):
            connection.rejected = True
    elif isinstance(exc, ModelQuotaExceededError):
        message = f"{provider.label} 사용 한도나 결제 상태를 확인하세요."
    elif isinstance(exc, ModelRateLimitError):
        message = f"{provider.label} 요청 한도에 걸렸습니다. 잠시 뒤 다시 보내세요."
    elif isinstance(exc, ModelContextWindowExceededError):
        message = "보낸 내용이 모델의 입력 한도를 넘었습니다. 최근 대화 포함이나 첨부를 줄이세요."
    elif isinstance(exc, ModelNotFoundError):
        message = f"{provider.label}에서 이 모델을 찾지 못했습니다. 모델을 다시 선택하세요."
    elif isinstance(exc, ModelUnavailableError):
        message = f"{provider.label}가 일시적으로 혼잡합니다. 잠시 뒤 다시 보내세요."
    elif isinstance(exc, ModelHTTPError):
        message = f"{provider.label}가 요청을 처리하지 못했습니다(HTTP {exc.status_code})."
    else:
        message = f"{provider.label}에 연결하지 못했습니다."
    return ExternalServiceError(message=message, details={"engine": engine})


def _agent_class() -> Any:
    if "Agent" in globals():
        return globals()["Agent"]
    from pydantic_ai import Agent

    globals()["Agent"] = Agent
    return Agent


def __getattr__(name: str) -> Any:
    if name == "Agent":
        return _agent_class()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def _bind_gateway_tools(gateway: Any) -> list[Any]:
    """Wrap allowed ToolGateway definitions as PydanticAI Tool callables."""
    from pydantic_ai import Tool

    def _make_handler(name: str) -> Any:
        async def _invoke(**kwargs: Any) -> str:
            ok, output = await gateway.execute(name, kwargs)
            return output if ok else f"[ERROR] {output}"

        _invoke.__name__ = name
        return _invoke

    return [
        Tool.from_schema(
            function=_make_handler(definition.name),
            name=definition.name,
            description=definition.description,
            json_schema=definition.input_schema,
            takes_ctx=False,
        )
        for definition in gateway.allowed_tools()
    ]


async def stream_api(
    engine: ApiEngine,
    _binary: str,
    _cwd: str,
    text: str,
    effort: CliEffort,
    *,
    model: str | None = None,
    fast: bool = False,
    gateway: Any | None = None,
    extra_instructions: str | None = None,
) -> AsyncGenerator[str | TurnUsage]:
    """Stream one pseudonymized turn (with optional multi-turn gateway tool loop) as text deltas,
    then yield total token usage across all turns when the run completes cleanly."""
    connection = _connections.get(engine)
    if connection is None:
        raise ExternalServiceError(message=f"{PROVIDERS[engine].label} 키를 먼저 연결하세요.")
    model_id = model or (await available_models(engine))[0]
    try:
        from pydantic_ai.settings import ModelSettings

        instructions = (
            f"{_INSTRUCTIONS}\n\n{extra_instructions}" if extra_instructions else _INSTRUCTIONS
        )
        tools = _bind_gateway_tools(gateway) if gateway is not None else []
        agent_kwargs: dict[str, Any] = {
            "instructions": instructions,
            "model_settings": ModelSettings(thinking=_EFFORTS.get(effort, "medium")),
        }
        if tools:
            agent_kwargs["tools"] = tools

        async with _client(engine, connection.key, _RUN_TIMEOUT) as client:
            # No max_tokens: PydanticAI sizes it above the thinking budget each model needs.
            agent: Any = _agent_class()(_model(engine, model_id, client), **agent_kwargs)
            async with agent.run_stream(text) as result:
                async for delta in result.stream_text(delta=True, debounce_by=None):
                    if delta:
                        yield delta
                usage = TurnUsage.reported(engine, model_id, result.usage)
            if usage is not None:
                yield usage
    except ExternalServiceError:
        raise
    except Exception as exc:
        # Provider and SDK messages are not shown: they can repeat request details.
        raise _run_error(engine, exc) from None
