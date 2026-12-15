"""Unit tests for the tracing bootstrap (ML-29)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def reset_tracing_state():
    import backend.src.observability.tracing as tracing

    tracing._configured = False
    tracing._provider = None
    yield
    tracing._configured = False
    tracing._provider = None


class TestSetupTracingFlag:
    def test_configured_set_only_after_success(self):
        import backend.src.observability.tracing as tracing

        fake_provider = MagicMock()
        with (
            patch.object(tracing, "Resource") as mock_resource,
            patch.object(tracing, "TracerProvider", return_value=fake_provider),
            patch.object(tracing.trace, "set_tracer_provider"),
            patch.object(tracing, "RedisInstrumentor"),
            patch.object(tracing, "Psycopg2Instrumentor"),
            patch.object(tracing, "RequestsInstrumentor"),
            patch.object(tracing, "_install_log_filter"),
        ):
            mock_resource.create.return_value = MagicMock()
            tracing.setup_tracing("svc-under-test", log_filter=False)

        assert tracing._configured is True
        assert tracing._provider is fake_provider

    def test_failed_setup_leaves_flag_unset_for_retry(self):
        import backend.src.observability.tracing as tracing

        with (
            patch.object(tracing, "Resource") as mock_resource,
            patch.object(tracing, "TracerProvider", side_effect=RuntimeError("boom")),
        ):
            mock_resource.create.return_value = MagicMock()
            with pytest.raises(RuntimeError):
                tracing.setup_tracing("svc-under-test", log_filter=False)

        assert tracing._configured is False

    def test_second_call_is_noop(self):
        import backend.src.observability.tracing as tracing

        tracing._configured = True
        with patch.object(tracing, "TracerProvider") as mock_provider:
            tracing.setup_tracing("svc-under-test", log_filter=False)
        mock_provider.assert_not_called()


class TestFlushTracing:
    def test_flush_and_shutdown_called(self):
        import backend.src.observability.tracing as tracing

        fake = MagicMock()
        tracing._provider = fake
        tracing._flush_tracing()
        fake.force_flush.assert_called_once()
        fake.shutdown.assert_called_once()

    def test_flush_noop_without_provider(self):
        import backend.src.observability.tracing as tracing

        tracing._flush_tracing()  # must not raise


class TestUrlScrubbing:
    """ML-30: URL query strings (possible keys/PII) never reach the exporter."""

    def test_scrub_url_strips_query_and_fragment(self):
        import backend.src.observability.tracing as tracing

        assert (
            tracing.scrub_url("https://api.example.com/v1/x?key=secret&pii=1#frag")
            == "https://api.example.com/v1/x"
        )
        assert tracing.scrub_url("/path?token=abc") == "/path"
        assert tracing.scrub_url("https://h/p") == "https://h/p"
        assert tracing.scrub_url(123) == 123

    def test_exporter_wrapper_scrubs_span_url_attributes(self):
        import backend.src.observability.tracing as tracing
        from opentelemetry.sdk.trace import ReadableSpan

        span = ReadableSpan(
            name="GET",
            attributes={
                "http.url": "https://h/p?api_key=secret",
                "url.full": "https://h/q?token=secret",
                "http.target": "/r?x=1",
                "http.method": "GET",
            },
        )
        delegate = MagicMock()
        delegate.export.return_value = "ok"
        wrapper = tracing._UrlScrubbingSpanExporter(delegate)

        assert wrapper.export([span]) == "ok"
        exported = delegate.export.call_args.args[0][0]
        assert exported.attributes["http.url"] == "https://h/p"
        assert exported.attributes["url.full"] == "https://h/q"
        assert exported.attributes["http.target"] == "/r"
        assert exported.attributes["http.method"] == "GET"
        # Original span untouched
        assert span.attributes["http.url"] == "https://h/p?api_key=secret"

    def test_setup_wraps_otlp_exporter_when_endpoint_set(self):
        import backend.src.observability.tracing as tracing

        fake_provider = MagicMock()
        with (
            patch.dict(
                "os.environ", {"OTEL_EXPORTER_OTLP_ENDPOINT": "http://otlp:4317"}
            ),
            patch.object(tracing, "Resource"),
            patch.object(tracing, "TracerProvider", return_value=fake_provider),
            patch.object(tracing.trace, "set_tracer_provider"),
            patch.object(tracing, "OTLPSpanExporter") as mock_exporter,
            patch.object(tracing, "BatchSpanProcessor") as mock_batch,
            patch.object(tracing, "RedisInstrumentor"),
            patch.object(tracing, "Psycopg2Instrumentor"),
            patch.object(tracing, "RequestsInstrumentor"),
            patch.object(tracing, "_install_log_filter"),
        ):
            tracing.setup_tracing("svc-under-test", log_filter=False)

        wrapped = mock_batch.call_args.args[0]
        assert isinstance(wrapped, tracing._UrlScrubbingSpanExporter)
        assert wrapped._delegate is mock_exporter.return_value
        fake_provider.add_span_processor.assert_called_once()
