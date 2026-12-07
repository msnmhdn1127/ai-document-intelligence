"""Thin wrapper over the Anthropic SDK: structured output, refusal handling, cost/latency."""

import logging
import time
from dataclasses import dataclass
from typing import Any, Generic, Protocol, TypeVar

from pydantic import BaseModel

from app.config import get_settings

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# USD per million tokens: (input, output, cache read, cache write 5m).
# Source: Anthropic pricing, checked 2026-12. Keep in one place so cost-per-document is
# computed from real usage rather than estimated.
PRICING: dict[str, tuple[float, float, float, float]] = {
    "claude-fable-5-2": (8.00, 40.00, 0.20, 10.00),
    "claude-opus-5-5": (4.00, 20.00, 0.20, 5.00),
    "claude-opus-5": (5.00, 25.00, 0.50, 6.25),
    "claude-opus-4-8": (5.00, 25.00, 0.50, 6.25),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10, 2.50),
    "claude-sonnet-5": (2.00, 10.00, 0.20, 2.50),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
}

# Models that accept server-side refusal fallbacks (`fallbacks: "default"`).
_FALLBACK_MODELS = {
    "claude-fable-5-2",
    "claude-fable-5-1",
    "claude-opus-5-5",
    "claude-opus-5",
    "claude-sonnet-5-5",
}
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class LLMError(RuntimeError):
    pass


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.cache_read_tokens + other.cache_read_tokens,
            self.cache_write_tokens + other.cache_write_tokens,
        )


def cost_usd(model: str, usage: Usage) -> float:
    price = PRICING.get(model)
    if price is None:
        log.warning("no pricing for model %s; cost reported as 0", model)
        return 0.0
    p_in, p_out, p_cr, p_cw = price
    return (
        usage.input_tokens * p_in
        + usage.output_tokens * p_out
        + usage.cache_read_tokens * p_cr
        + usage.cache_write_tokens * p_cw
    ) / 1_000_000


@dataclass
class LLMResult(Generic[T]):
    parsed: T
    model: str
    usage: Usage
    latency_ms: float
    cost_usd: float


class MessagesClient(Protocol):
    """The slice of `anthropic.Anthropic().beta.messages` we use; fakes implement it in tests."""

    def parse(self, **kwargs: Any) -> Any: ...


_client: MessagesClient | None = None


def get_messages_client() -> MessagesClient:
    global _client
    if _client is None:
        import anthropic

        # Credentials resolve from ANTHROPIC_API_KEY or an `ant auth login` profile.
        _client = anthropic.Anthropic(max_retries=4).beta.messages
    return _client


def set_messages_client(client: MessagesClient | None) -> None:
    global _client
    _client = client


def structured_call(
    *,
    schema: type[T],
    system: str,
    messages: list[dict],
    max_tokens: int = 16000,
    effort: str | None = None,
    model: str | None = None,
    client: MessagesClient | None = None,
) -> LLMResult[T]:
    settings = get_settings()
    model = model or settings.anthropic_model
    client = client or get_messages_client()
    kwargs: dict[str, Any] = dict(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=messages,
        output_format=schema,
        thinking={"type": "adaptive"},
        output_config={"effort": effort or settings.anthropic_effort},
        timeout=settings.anthropic_timeout_s,
    )
    if model in _FALLBACK_MODELS:
        # If a safety classifier declines, the API re-runs the request on a fallback model.
        kwargs["betas"] = [FALLBACK_BETA]
        kwargs["fallbacks"] = "default"

    started = time.perf_counter()
    response = client.parse(**kwargs)
    latency_ms = (time.perf_counter() - started) * 1000

    u = response.usage
    usage = Usage(
        input_tokens=u.input_tokens,
        output_tokens=u.output_tokens,
        cache_read_tokens=getattr(u, "cache_read_input_tokens", None) or 0,
        cache_write_tokens=getattr(u, "cache_creation_input_tokens", None) or 0,
    )
    served_by = getattr(response, "model", None) or model

    if response.stop_reason == "refusal":
        raise LLMError("the model declined to process this document")
    if response.stop_reason == "max_tokens":
        raise LLMError(f"output truncated at max_tokens={max_tokens}")
    parsed = response.parsed_output
    if parsed is None:
        raise LLMError(f"no structured output (stop_reason={response.stop_reason})")

    return LLMResult(
        parsed=parsed,
        model=served_by,
        usage=usage,
        latency_ms=latency_ms,
        cost_usd=cost_usd(served_by, usage),
    )
