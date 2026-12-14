"""OpenTelemetry tracing (optional) with export to console, any OTLP backend, or Langfuse.

Langfuse ingests OpenTelemetry traces on ``/api/public/otel`` with HTTP Basic auth
(public key : secret key), so the same instrumentation serves Jaeger, Grafana Tempo,
Honeycomb or Langfuse without a vendor SDK in the hot path. When tracing is disabled,
``span`` is a zero-cost no-op context manager.
"""

from __future__ import annotations

import base64
import contextlib
from collections.abc import Iterator
from typing import Any

from finintel.config import Settings
from finintel.logging_utils import get_logger

log = get_logger(__name__)
_tracer: Any = None


def langfuse_otlp_config(settings: Settings) -> tuple[str, dict[str, str]] | None:
    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        return None
    token = base64.b64encode(
        f"{settings.langfuse_public_key}:{settings.langfuse_secret_key.get_secret_value()}".encode()
    ).decode()
    endpoint = settings.langfuse_host.rstrip("/") + "/api/public/otel/v1/traces"
    return endpoint, {"Authorization": f"Basic {token}"}


def setup_tracing(settings: Settings) -> bool:
    """Configure the global tracer provider. Returns True if tracing is active."""
    global _tracer
    if not settings.otel_enabled:
        _tracer = None
        return False
    from opentelemetry import trace
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter, SimpleSpanProcessor

    provider = TracerProvider(resource=Resource.create({"service.name": settings.otel_service_name}))
    lf = langfuse_otlp_config(settings)
    if settings.otel_exporter == "otlp" or lf:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        endpoint, headers = lf if lf else (settings.otel_endpoint, {})
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint, headers=headers)))
        log.info("otel_exporter", extra={"endpoint": endpoint, "langfuse": bool(lf)})
    if settings.otel_exporter == "console":
        provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
    trace.set_tracer_provider(provider)
    _tracer = trace.get_tracer("finintel")
    return True


def _clean(attrs: dict | None) -> dict:
    out: dict[str, Any] = {}
    for k, v in (attrs or {}).items():
        if v is None:
            continue
        out[k] = v if isinstance(v, (str, bool, int, float)) else str(v)[:500]
    return out


@contextlib.contextmanager
def span(name: str, attributes: dict | None = None) -> Iterator[Any]:
    if _tracer is None:
        yield None
        return
    with _tracer.start_as_current_span(name, attributes=_clean(attributes)) as s:
        yield s


def set_attributes(s: Any, attributes: dict) -> None:
    if s is not None:
        s.set_attributes(_clean(attributes))
