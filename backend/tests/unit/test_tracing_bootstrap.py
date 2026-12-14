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
