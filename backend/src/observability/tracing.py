"""OpenTelemetry tracing bootstrap for LAAD services.

The SDK is always installed (parent-based always-on sampling); the exporter
chain is decided by the environment only:

- ``OTEL_EXPORTER_OTLP_ENDPOINT`` set -> OTLP/gRPC span exporter to that
  endpoint (docker-compose points this at the collector, see docs/adr/0001).
- unset -> no exporter: spans are discarded locally so pytest sessions stay
  silent.

Application containers only ever know OTLP env vars; the full exporter chain
lives in docker-compose.
"""

from __future__ import annotations

import atexit
import inspect
import logging
import os
from urllib.parse import urlsplit, urlunsplit

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.psycopg2 import Psycopg2Instrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.instrumentation.requests import RequestsInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

# Probe routes are pure noise: /health and /health/ready.
_EXCLUDED_URLS = "health,readiness"

# Span attributes that can carry full URLs (old/new semconv keys plus the
# request target). Query strings may hold API keys/tokens/PII (ML-30).
_URL_ATTRIBUTE_KEYS = frozenset({"http.url", "url.full", "http.target"})


def scrub_url(value: object) -> object:
    """Strip query, fragment, and userinfo from a URL-ish attribute value."""
    if not isinstance(value, str) or not value:
        return value
    try:
        parts = urlsplit(value)
    except ValueError:
        return value
    netloc = parts.netloc.rsplit("@", 1)[-1] if "@" in parts.netloc else parts.netloc
    if not parts.query and not parts.fragment and netloc == parts.netloc:
        return value
    return urlunsplit((parts.scheme, netloc, parts.path, "", ""))


def _scrub_attrs(attributes) -> dict:
    return {
        key: scrub_url(value) if key in _URL_ATTRIBUTE_KEYS else value
        for key, value in dict(attributes or {}).items()
    }


def _scrubbed_events(events):
    """Copy span events with URL attributes scrubbed (ML-30)."""
    if not events:
        return events
    out = []
    changed = False
    for event in events:
        attrs = getattr(event, "attributes", None)
        if not attrs:
            out.append(event)
            continue
        scrubbed = _scrub_attrs(attrs)
        if scrubbed == dict(attrs):
            out.append(event)
            continue
        changed = True
        try:
            out.append(
                event.__class__(
                    name=event.name, attributes=scrubbed, timestamp=event.timestamp
                )
            )
        except Exception:
            out.append(event)
    return tuple(out) if changed else events


def _scrubbed_span(span):
    """Return a copy of ``span`` with URL attributes scrubbed (ML-30).

    Span attributes AND event attributes are scrubbed (copies only — the
    original span/events are never mutated).
    """
    attributes = span.attributes or {}
    scrubbed = _scrub_attrs(attributes)
    events = _scrubbed_events(span.events)
    if scrubbed == dict(attributes) and events == span.events:
        return span
    kwargs = {
        "name": span.name,
        "context": span.context,
        "parent": span.parent,
        "resource": span.resource,
        "attributes": scrubbed,
        "events": events,
        "links": span.links,
        "kind": span.kind,
        "status": span.status,
        "start_time": span.start_time,
        "end_time": span.end_time,
    }
    # Instrumentation scope kwarg name differs across SDK versions.
    params = inspect.signature(ReadableSpan.__init__).parameters
    for key in ("instrumentation_scope", "instrumentation_info"):
        if key in params:
            kwargs[key] = getattr(span, key, None)
            break
    return ReadableSpan(**kwargs)


class _UrlScrubbingSpanExporter:
    """Exporter wrapper dropping URL query strings before export (ML-30).

    Auto-instrumentors (requests/FastAPI) set URL attributes after span
    start, so an on_start/on_end processor cannot reliably scrub them;
    scrubbing at export time covers every attribute-set path.
    """

    def __init__(self, delegate):
        self._delegate = delegate

    def export(self, spans):
        return self._delegate.export([_scrubbed_span(span) for span in spans])

    def shutdown(self):
        shutdown = getattr(self._delegate, "shutdown", None)
        if shutdown is not None:
            shutdown()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        flush = getattr(self._delegate, "force_flush", None)
        return True if flush is None else bool(flush(timeout_millis))


_configured = False
_provider: "TracerProvider | None" = None


def _flush_tracing() -> None:
    """Flush buffered spans at exit so the BatchSpanProcessor queue drains."""
    if _provider is None:
        return
    try:
        _provider.force_flush()
        _provider.shutdown()
    except Exception:
        logging.getLogger(__name__).debug("tracing flush failed", exc_info=True)


class TraceContextLogFilter(logging.Filter):
    """Append ``trace_id=<hex> span_id=<hex>`` of the current span to a record.

    Dashes when no span is active. Attached at handler level so it also fires
    for records propagated up to the root logger; safe if applied twice.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if getattr(record, "trace_context_added", False):
            return True
        record.trace_context_added = True

        span_ctx = trace.get_current_span().get_span_context()
        if span_ctx.is_valid:
            body = (
                f"{record.getMessage()} "
                f"trace_id={span_ctx.trace_id:032x} span_id={span_ctx.span_id:016x}"
            )
        else:
            body = f"{record.getMessage()} trace_id=- span_id=-"
        record.msg = body
        record.args = None
        return True


def instrument_fastapi(app) -> None:
    """Instrument a FastAPI app after construction. Safe to call twice."""
    FastAPIInstrumentor.instrument_app(app, excluded_urls=_EXCLUDED_URLS)


def setup_tracing(service_name: str, log_filter: bool = True) -> None:
    """Bootstrap tracing once: SDK + env-decided exporter + instrumentors.

    ``service.name`` comes from ``OTEL_SERVICE_NAME`` when set, else the
    ``service_name`` argument. Instrumentors cover FastAPI apps passed via
    :func:`instrument_fastapi`, plus Redis, psycopg2, requests, and the
    GenAI/LLM hop.
    """
    global _configured, _provider
    if _configured:
        return

    resource = Resource.create(
        {"service.name": os.getenv("OTEL_SERVICE_NAME", service_name)}
    )
    provider = TracerProvider(resource=resource)
    _provider = provider
    if os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        # ML-30: scrub query strings from URL span attributes at export.
        provider.add_span_processor(
            BatchSpanProcessor(_UrlScrubbingSpanExporter(OTLPSpanExporter()))
        )
    trace.set_tracer_provider(provider)
    atexit.register(_flush_tracing)

    RedisInstrumentor().instrument()
    Psycopg2Instrumentor().instrument()
    RequestsInstrumentor().instrument()

    # Guarded: the OpenLLMetry packages track langchain/pydantic churn and are
    # the likeliest import-time casualties — degrade to a warning, never crash.
    try:
        from opentelemetry.instrumentation.langchain import LangchainInstrumentor

        class _LangchainNoGraphWraps(LangchainInstrumentor):
            """Langchain instrumentor without the LangGraph component wraps.

            OpenLLMetry 0.62.3's ``_wrap_langgraph_components`` (Pregel
            stream/astream + Command + middleware hooks + agent factory wraps)
            silently kills agent middleware dispatch on the ASYNC path for
            langchain 1.3.x — ``_CapMiddleware.after_model`` and friends never
            execute, so cap enforcement and per-model counting die while the
            serving path itself keeps running (verified in isolation; the
            callback-manager and OpenAI function wraps are unaffected and are
            kept here). Skipped rather than reproducing all five internal
            wrap groups by hand, so the rest of the instrumentor stays
            up-to-date upstream.
            """

            def _wrap_langgraph_components(self, tracer):
                pass

        from opentelemetry.instrumentation.openai import OpenAIInstrumentor

        OpenAIInstrumentor().instrument()
        _LangchainNoGraphWraps().instrument()
    except Exception as exc:
        logging.getLogger(__name__).warning("GenAI instrumentors skipped: %s", exc)

    if log_filter:
        _install_log_filter()

    # Set only after setup succeeded: a failed bootstrap must stay retryable
    # on the next setup_tracing call instead of silently disabling tracing.
    _configured = True


def _install_log_filter() -> None:
    """Attach the trace filter to existing root handlers (or the root logger).

    Handler-level filters apply to records propagated to root from named
    loggers as well; a root-logger-level filter alone would not fire for them.
    """
    root = logging.getLogger()
    trace_filter = TraceContextLogFilter()
    handlers = [
        handler
        for handler in root.handlers
        if not any(isinstance(f, TraceContextLogFilter) for f in handler.filters)
    ]
    if handlers:
        for handler in handlers:
            handler.addFilter(trace_filter)
    else:
        root.addFilter(trace_filter)
