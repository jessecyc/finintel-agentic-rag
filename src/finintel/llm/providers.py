"""LLM provider abstraction with structured outputs, cost accounting and spending limits.

Providers
---------
* ``none``/mock – the default. The system runs fully deterministically (rule-based
  planner, extractive reader, template composer); no LLM is called.
* ``ScriptedLLM`` – returns canned JSON; used by tests to exercise every LLM code path
  (including malicious / malformed model output) without network access.
* ``AnthropicLLM`` – Claude via the official SDK with JSON-schema structured outputs.
  Refused unless ``FININTEL_ALLOW_PAID_APIS=true``; every call is pre-checked against the
  per-query and process-wide USD budgets.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel
from pydantic import ValidationError as PydanticValidationError

from finintel.config import Settings
from finintel.errors import (
    BudgetExceeded,
    ConfigurationError,
    OperationTimeout,
    ProviderUnavailable,
    UpstreamRateLimited,
    ValidationError,
)
from finintel.logging_utils import get_logger
from finintel.processing.text import estimate_tokens

log = get_logger(__name__)
T = TypeVar("T", bound=BaseModel)

# USD per 1M tokens (input, output). Anthropic first-party list prices, Nov 2026.
PRICING: dict[str, tuple[float, float]] = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-fable-5-2": (8.00, 40.00),
    "mock": (0.0, 0.0),
}
DEFAULT_PRICE = (8.00, 40.00)  # unknown models are costed conservatively


def price_for(model: str) -> tuple[float, float]:
    return PRICING.get(model, DEFAULT_PRICE)


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    pin, pout = price_for(model)
    return (input_tokens * pin + output_tokens * pout) / 1_000_000


@dataclass
class LLMUsage:
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    calls: int = 0
    replayed_latency_ms: float = 0.0  # original latency of responses served from a replay store

    def add(self, other: LLMUsage) -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cost_usd += other.cost_usd
        self.latency_ms += other.latency_ms
        self.calls += other.calls
        self.replayed_latency_ms += other.replayed_latency_ms

    def to_dict(self) -> dict:
        return {**self.__dict__, "cost_usd": round(self.cost_usd, 6)}


@dataclass
class SpendLedger:
    """Total-spend tracking with an optional JSON file so the cap holds across processes.

    Per-query budgets are checked by the caller; this ledger enforces the global cap
    (``FININTEL_MAX_COST_USD_TOTAL``). With ``path`` set, every recorded call is appended to
    the file's history and the running total is re-read before each check.
    """

    max_total_usd: float
    spent_usd: float = 0.0
    path: Path | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def __post_init__(self) -> None:
        self._load()

    def _load(self) -> None:
        if self.path is not None and self.path.exists():
            try:
                self.spent_usd = float(json.loads(self.path.read_text(encoding="utf-8")).get("spent_usd", 0.0))
            except (ValueError, OSError):
                pass

    def check(self, projected: float) -> None:
        with self._lock:
            self._load()
            if self.spent_usd + projected > self.max_total_usd:
                raise BudgetExceeded(
                    f"Spending limit reached: spent ${self.spent_usd:.4f} of ${self.max_total_usd:.2f}",
                    code="total_budget_exceeded",
                )

    def record(self, amount: float, model: str = "", input_tokens: int = 0, output_tokens: int = 0) -> None:
        with self._lock:
            self._load()
            self.spent_usd += amount
            if self.path is not None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                data: dict[str, Any] = {"spent_usd": 0.0, "calls": 0, "input_tokens": 0, "output_tokens": 0}
                if self.path.exists():
                    try:
                        data.update(json.loads(self.path.read_text(encoding="utf-8")))
                    except ValueError:
                        pass
                data.update(
                    spent_usd=round(self.spent_usd, 6),
                    calls=int(data["calls"]) + 1,
                    input_tokens=int(data["input_tokens"]) + input_tokens,
                    output_tokens=int(data["output_tokens"]) + output_tokens,
                    last_model=model,
                    updated_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                )
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
                tmp.replace(self.path)


class LLM(Protocol):
    name: str
    model: str
    is_paid: bool

    def complete_json(
        self, *, system: str, prompt: str, schema: type[T], max_tokens: int | None = None, budget_usd: float | None = None
    ) -> tuple[T, LLMUsage]: ...


def strict_json_schema(model: type[BaseModel]) -> dict:
    """Pydantic schema -> strict JSON schema (refs inlined, closed objects, all required)."""
    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return resolve(defs[node["$ref"].split("/")[-1]])
            out = {k: resolve(v) for k, v in node.items() if k not in ("title", "default")}
            if out.get("type") == "object" and "properties" in out:
                out["additionalProperties"] = False
                out["required"] = list(out["properties"].keys())
            return out
        if isinstance(node, list):
            return [resolve(n) for n in node]
        return node

    return resolve(raw)


class ScriptedLLM:
    """Deterministic test double: responses come from a callable or a queue."""

    is_paid = False

    def __init__(self, responder: Callable[[str, str, type[BaseModel]], Any] | list[Any], model: str = "scripted"):
        self.name = "scripted"
        self.model = model
        self._responder = responder
        self.calls: list[dict] = []

    def complete_json(
        self, *, system: str, prompt: str, schema: type[T], max_tokens: int | None = None, budget_usd: float | None = None
    ) -> tuple[T, LLMUsage]:
        self.calls.append({"system": system, "prompt": prompt, "schema": schema.__name__})
        if callable(self._responder):
            payload = self._responder(system, prompt, schema)
        else:
            if not self._responder:
                raise ProviderUnavailable("scripted LLM has no more responses")
            payload = self._responder.pop(0)
        if isinstance(payload, Exception):
            raise payload
        text = payload if isinstance(payload, str) else json.dumps(payload)
        try:
            obj = schema.model_validate_json(text)
        except PydanticValidationError as exc:
            raise ValidationError(f"model output failed schema validation: {exc.errors()[:2]}", code="bad_llm_output") from exc
        usage = LLMUsage(self.model, estimate_tokens(system + prompt), estimate_tokens(text), 0.0, 0.0, 1)
        return obj, usage


class AnthropicLLM:
    is_paid = True

    def __init__(self, settings: Settings, ledger: SpendLedger, client: Any | None = None):
        if not settings.allow_paid_apis:
            raise ConfigurationError(
                "Paid LLM providers are disabled. Set FININTEL_ALLOW_PAID_APIS=true (and spending limits) to opt in."
            )
        self.settings = settings
        self.ledger = ledger
        self.use_fallbacks = settings.llm_refusal_fallback
        self.name = "anthropic"
        self.model = settings.llm_model
        if client is None:
            import anthropic

            api_key = settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key else None
            # base_url is explicit so a host process's ANTHROPIC_BASE_URL (e.g. a developer proxy)
            # is never inherited by the application.
            client = anthropic.Anthropic(
                api_key=api_key,
                base_url=settings.anthropic_base_url,
                timeout=settings.llm_timeout_seconds,
                max_retries=2,
            )
        self.client = client

    def _projected_cost(self, system: str, prompt: str, max_tokens: int) -> float:
        return cost_usd(self.model, estimate_tokens(system + prompt) + 50, max_tokens)

    def complete_json(
        self, *, system: str, prompt: str, schema: type[T], max_tokens: int | None = None, budget_usd: float | None = None
    ) -> tuple[T, LLMUsage]:
        import anthropic

        max_tokens = max_tokens or self.settings.llm_max_output_tokens
        projected = self._projected_cost(system, prompt, max_tokens)
        if budget_usd is not None and projected > budget_usd:
            raise BudgetExceeded(f"Projected LLM cost ${projected:.4f} exceeds remaining query budget ${budget_usd:.4f}")
        self.ledger.check(projected)
        kwargs: dict[str, Any] = dict(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={
                "format": {"type": "json_schema", "schema": strict_json_schema(schema)},
                "effort": self.settings.llm_effort,
            },
        )
        started = time.perf_counter()
        try:
            try:
                if self.use_fallbacks:
                    resp = self.client.beta.messages.create(
                        **kwargs, betas=["server-side-fallback-2026-07-01"], fallbacks="default"
                    )
                else:
                    resp = self.client.messages.create(**kwargs)
            except anthropic.BadRequestError as exc:
                # Accounts/platforms without the refusal-fallback beta: retry once without it.
                if not (self.use_fallbacks and "fallback" in str(exc.message).lower()):
                    raise
                log.warning("refusal_fallback_unavailable", extra={"model": self.model})
                self.use_fallbacks = False
                resp = self.client.messages.create(**kwargs)
        except anthropic.RateLimitError as exc:
            raise UpstreamRateLimited("Claude API rate limited after retries") from exc
        except anthropic.APITimeoutError as exc:
            raise OperationTimeout("Claude API request timed out") from exc
        except anthropic.AuthenticationError as exc:
            raise ConfigurationError("Claude API authentication failed; check ANTHROPIC_API_KEY") from exc
        except anthropic.BadRequestError as exc:
            raise ValidationError(f"Claude API rejected the request: {exc.message}", code="llm_bad_request") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderUnavailable(f"Claude API error {exc.status_code}") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderUnavailable("Claude API unreachable") from exc
        latency = (time.perf_counter() - started) * 1000
        in_tok = int(getattr(resp.usage, "input_tokens", 0) or 0)
        out_tok = int(getattr(resp.usage, "output_tokens", 0) or 0)
        usage = LLMUsage(getattr(resp, "model", self.model), in_tok, out_tok, cost_usd(self.model, in_tok, out_tok), latency, 1)
        self.ledger.record(usage.cost_usd, self.model, in_tok, out_tok)
        if resp.stop_reason == "refusal":
            raise ProviderUnavailable("Model declined the request", code="llm_refusal")
        if resp.stop_reason == "max_tokens":
            raise ValidationError("Model output truncated (max_tokens)", code="llm_truncated")
        text = next((b.text for b in resp.content if getattr(b, "type", None) == "text"), "")
        try:
            return schema.model_validate_json(text), usage
        except PydanticValidationError as exc:
            raise ValidationError("model output failed schema validation", code="bad_llm_output") from exc


class ReplayLLM:
    """Evaluation wrapper: an identical request gets the recorded response instead of a new sample.

    Two configurations that differ only after the model call (the citation-verification ablation)
    then see the same plan and the same draft, so their difference is the verifier's effect and
    not sampling noise. It also makes an interrupted run resumable without paying twice. Recorded
    tokens, cost and latency are reported as originally measured; only real calls reach the spend
    ledger. Not used by the API or UI.
    """

    def __init__(self, inner: LLM, directory: Path, effort: str = ""):
        self.inner = inner
        self.dir = directory
        self.effort = effort
        self.name, self.model, self.is_paid = inner.name, inner.model, inner.is_paid
        self.hits = self.misses = 0

    def _path(self, system: str, prompt: str, schema: type[BaseModel], max_tokens: int | None) -> Path:
        payload = json.dumps([self.model, self.effort, system, prompt, strict_json_schema(schema), max_tokens], sort_keys=True)
        return self.dir / f"{hashlib.sha256(payload.encode()).hexdigest()[:32]}.json"

    def complete_json(
        self, *, system: str, prompt: str, schema: type[T], max_tokens: int | None = None, budget_usd: float | None = None
    ) -> tuple[T, LLMUsage]:
        path = self._path(system, prompt, schema, max_tokens)
        if path.exists():
            rec = json.loads(path.read_text(encoding="utf-8"))
            usage = LLMUsage(**rec["usage"])
            usage.replayed_latency_ms = usage.latency_ms
            self.hits += 1
            return schema.model_validate(rec["output"]), usage
        out, usage = self.inner.complete_json(
            system=system, prompt=prompt, schema=schema, max_tokens=max_tokens, budget_usd=budget_usd
        )
        self.misses += 1
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"output": out.model_dump(mode="json"), "usage": usage.__dict__}), encoding="utf-8")
        tmp.replace(path)
        return out, usage


_LEDGER: SpendLedger | None = None


def get_llm(settings: Settings, provider: str | None = None, model: str | None = None) -> LLM | None:
    """Return a configured LLM, or None for deterministic (mock) mode."""
    global _LEDGER
    provider = provider or settings.llm_provider
    if provider in ("mock", "none", None):
        return None
    if provider == "anthropic":
        if _LEDGER is None:
            _LEDGER = SpendLedger(settings.max_cost_usd_total, path=settings.data_dir / "llm_spend.json")
        s = settings if model is None else settings.model_copy(update={"llm_model": model})
        return AnthropicLLM(s, _LEDGER)
    raise ConfigurationError(f"unknown LLM provider {provider!r}")
