"""Unit tests for ChromaDB buffer."""

from __future__ import annotations
from unittest.mock import MagicMock, patch
from collections import defaultdict

import pytest
import time

from backend.kafka.chroma_buffer import ChromaBuffer, format_event_text

pytestmark = [pytest.mark.kafka, pytest.mark.chroma]


class TestFormatEventText:
    def test_basic_formatting(self):
        msg = {
            "timestamp": "2026-05-12T10:00:00+00:00",
            "source": "ATM_APP",
            "event_type": "ACTIVITY",
            "message": "User session active",
            "payload": {"location_code": "LOC-001"},
        }
        text = format_event_text(msg)
        assert "2026-05-12" in text
        assert "ATM_APP" in text
        assert "ACTIVITY" in text
        assert "User session active" in text
        assert "location_code=LOC-001" in text

    def test_payload_key_value_limit(self):
        msg = {
            "timestamp": "2026-05-12T10:00:00+00:00",
            "source": "ATM_APP",
            "event_type": "LOG",
            "message": "Test",
            "payload": {f"key{i}": f"val{i}" for i in range(20)},
        }
        text = format_event_text(msg)
        for i in range(5):
            assert f"key{i}=val{i}" in text
        for i in range(10, 20):
            assert f"key{i}=val{i}" not in text

    def test_missing_fields_handled_gracefully(self):
        msg = {}
        text = format_event_text(msg)
        assert "[UNKNOWN]" in text

    def test_null_payload_skipped(self):
        msg = {
            "timestamp": "2026-05-12T10:00:00+00:00",
            "source": "ATM_APP",
            "event_type": "LOG",
            "message": "Test",
            "payload": None,
        }
        text = format_event_text(msg)
        assert "Test" in text


class TestChromaBufferInit:
    def test_init_failure_graceful(self):
        with patch("backend.kafka.chroma_buffer._build_chroma_client") as mock_chroma:
            mock_chroma.side_effect = Exception("ChromaDB unavailable")
            buffer = ChromaBuffer()
            assert buffer._ready is False

    def test_init_success(self):
        mock_collection = MagicMock()
        mock_client = MagicMock()
        mock_client.get_or_create_collection.return_value = mock_collection

        with patch(
            "backend.kafka.chroma_buffer._build_chroma_client", return_value=mock_client
        ):
            with patch(
                "backend.kafka.chroma_buffer._build_embeddings",
                return_value=MagicMock(),
            ):
                with patch(
                    "backend.kafka.chroma_buffer._build_chunker",
                    return_value=MagicMock(),
                ):
                    buffer = ChromaBuffer()
                    assert buffer._ready is True
                    assert buffer._collection is mock_collection


class TestChromaBufferAddEvent:
    def test_not_ready_does_nothing(self):
        with patch("backend.kafka.chroma_buffer._build_chroma_client") as mock_chroma:
            mock_chroma.side_effect = Exception("fail")
            buffer = ChromaBuffer()
            buffer.add_event("ATM-GB-0001", "some text", "2026-05-12T10:00:00Z")
            assert len(buffer._buffers) == 0

    def test_add_event_accumulates_in_buffer(self):
        mock_collection = MagicMock()
        mock_client = MagicMock()
        mock_client.get_or_create_collection.return_value = mock_collection

        mock_chunker = MagicMock()
        mock_chunker.create_documents.return_value = []

        with patch(
            "backend.kafka.chroma_buffer._build_chroma_client", return_value=mock_client
        ):
            with patch(
                "backend.kafka.chroma_buffer._build_embeddings",
                return_value=MagicMock(),
            ):
                with patch(
                    "backend.kafka.chroma_buffer._build_chunker",
                    return_value=mock_chunker,
                ):
                    with patch("backend.kafka.chroma_buffer.WINDOW_SIZE", 3):
                        buffer = ChromaBuffer()
                        buffer._ready = True
                        buffer._client = mock_client
                        buffer._collection = mock_collection
                        buffer._buffers = defaultdict(list)
                        buffer._chunker = mock_chunker

                        buffer.add_event(
                            "ATM-GB-0001", "event 1", "2026-05-12T10:00:00Z"
                        )
                        buffer.add_event(
                            "ATM-GB-0001", "event 2", "2026-05-12T10:01:00Z"
                        )
                        assert len(buffer._buffers["ATM-GB-0001"]) == 2

    def test_add_event_triggers_flush_at_window_size(self):
        mock_collection = MagicMock()
        mock_client = MagicMock()
        mock_client.get_or_create_collection.return_value = mock_collection

        mock_chunker = MagicMock()
        mock_doc = MagicMock()
        mock_doc.page_content = "chunked text"
        mock_chunker.create_documents.return_value = [mock_doc]

        with patch(
            "backend.kafka.chroma_buffer._build_chroma_client", return_value=mock_client
        ):
            with patch(
                "backend.kafka.chroma_buffer._build_embeddings",
                return_value=MagicMock(),
            ):
                with patch(
                    "backend.kafka.chroma_buffer._build_chunker",
                    return_value=mock_chunker,
                ):
                    with patch("backend.kafka.chroma_buffer.WINDOW_SIZE", 2):
                        buffer = ChromaBuffer()
                        buffer._ready = True
                        buffer._client = mock_client
                        buffer._collection = mock_collection
                        buffer._buffers = defaultdict(list)
                        buffer._chunker = mock_chunker

                        buffer.add_event(
                            "ATM-GB-0001", "event 1", "2026-05-12T10:00:00Z"
                        )
                        assert len(buffer._buffers["ATM-GB-0001"]) == 1

                        buffer.add_event(
                            "ATM-GB-0001", "event 2", "2026-05-12T10:01:00Z"
                        )
                        assert len(buffer._buffers["ATM-GB-0001"]) == 2
                        # The flush runs on a background thread; wait for it.
                        buffer._flush_thread.join(timeout=5)
                        assert "ATM-GB-0001" not in buffer._buffers
                        mock_collection.upsert.assert_called_once()


class TestChromaBufferFlush:
    def test_flush_all_emits_all_buffers(self):
        mock_collection = MagicMock()
        mock_client = MagicMock()
        mock_client.get_or_create_collection.return_value = mock_collection

        mock_chunker = MagicMock()
        mock_doc = MagicMock()
        mock_doc.page_content = "chunked text"
        mock_chunker.create_documents.return_value = [mock_doc]

        with patch(
            "backend.kafka.chroma_buffer._build_chroma_client", return_value=mock_client
        ):
            with patch(
                "backend.kafka.chroma_buffer._build_embeddings",
                return_value=MagicMock(),
            ):
                with patch(
                    "backend.kafka.chroma_buffer._build_chunker",
                    return_value=mock_chunker,
                ):
                    buffer = ChromaBuffer()
                    buffer._ready = True
                    buffer._client = mock_client
                    buffer._collection = mock_collection
                    buffer._buffers = defaultdict(list)
                    buffer._buffers["ATM-GB-0001"] = [
                        {
                            "text": "text1",
                            "timestamp": "ts1",
                            "severity": None,
                            "anomaly_tag": None,
                        },
                        {
                            "text": "text2",
                            "timestamp": "ts2",
                            "severity": None,
                            "anomaly_tag": None,
                        },
                    ]
                    buffer._buffers["ATM-GB-0002"] = [
                        {
                            "text": "text3",
                            "timestamp": "ts3",
                            "severity": None,
                            "anomaly_tag": None,
                        },
                    ]
                    buffer._chunker = mock_chunker

                    buffer.flush_all()

                    assert "ATM-GB-0001" not in buffer._buffers
                    assert "ATM-GB-0002" not in buffer._buffers
                    assert mock_collection.upsert.call_count == 2

    def test_flush_all_handles_empty_buffers(self):
        mock_collection = MagicMock()
        mock_client = MagicMock()
        mock_client.get_or_create_collection.return_value = mock_collection

        with patch(
            "backend.kafka.chroma_buffer._build_chroma_client", return_value=mock_client
        ):
            with patch(
                "backend.kafka.chroma_buffer._build_embeddings",
                return_value=MagicMock(),
            ):
                with patch(
                    "backend.kafka.chroma_buffer._build_chunker",
                    return_value=MagicMock(),
                ):
                    buffer = ChromaBuffer()
                    buffer._ready = True
                    buffer._client = mock_client
                    buffer._collection = mock_collection
                    buffer._buffers = defaultdict(list)

                    buffer.flush_all()
                    mock_collection.upsert.assert_not_called()

    def test_flush_all_handles_upsert_error(self):
        mock_collection = MagicMock()
        mock_collection.upsert.side_effect = Exception("ChromaDB error")
        mock_client = MagicMock()
        mock_client.get_or_create_collection.return_value = mock_collection

        mock_chunker = MagicMock()
        mock_doc = MagicMock()
        mock_doc.page_content = "text"
        mock_chunker.create_documents.return_value = [mock_doc]

        with patch(
            "backend.kafka.chroma_buffer._build_chroma_client", return_value=mock_client
        ):
            with patch(
                "backend.kafka.chroma_buffer._build_embeddings",
                return_value=MagicMock(),
            ):
                with patch(
                    "backend.kafka.chroma_buffer._build_chunker",
                    return_value=mock_chunker,
                ):
                    buffer = ChromaBuffer()
                    buffer._ready = True
                    buffer._client = mock_client
                    buffer._collection = mock_collection
                    buffer._buffers = defaultdict(list)
                    buffer._buffers["ATM-GB-0001"] = [("text", "ts")]
                    buffer._chunker = mock_chunker

                    buffer.flush_all()
                    assert "ATM-GB-0001" in buffer._buffers
                    assert buffer._buffers["ATM-GB-0001"] == [("text", "ts")]

    def test_failed_flush_retries_after_cooldown_or_when_forced(self):
        mock_collection = MagicMock()
        mock_collection.upsert.side_effect = Exception("ChromaDB error")
        mock_client = MagicMock()
        mock_client.get_or_create_collection.return_value = mock_collection

        mock_chunker = MagicMock()
        mock_doc = MagicMock()
        mock_doc.page_content = "text"
        mock_chunker.create_documents.return_value = [mock_doc]

        with patch(
            "backend.kafka.chroma_buffer._build_chroma_client", return_value=mock_client
        ):
            with patch(
                "backend.kafka.chroma_buffer._build_embeddings",
                return_value=MagicMock(),
            ):
                with patch(
                    "backend.kafka.chroma_buffer._build_chunker",
                    return_value=mock_chunker,
                ):
                    buffer = ChromaBuffer()
                    buffer._ready = True
                    buffer._collection = mock_collection
                    buffer._buffers = defaultdict(list)
                    buffer._buffers["ATM-GB-0001"] = [
                        {
                            "text": "text",
                            "timestamp": "ts",
                            "severity": None,
                            "anomaly_tag": None,
                        }
                    ]
                    buffer._chunker = mock_chunker

                    assert buffer.flush_all() is False
                    assert len(buffer._buffers["ATM-GB-0001"]) == 1

                    # Within the retry cooldown a normal flush is skipped...
                    assert buffer.flush_all() is False
                    assert mock_collection.upsert.call_count == 1

                    # ...but a forced flush retries immediately.
                    assert buffer.flush_all(force=True) is False
                    assert mock_collection.upsert.call_count == 2

    def test_partial_failure_keeps_only_failed_atm(self):
        mock_collection = MagicMock()

        def upsert(**kwargs):
            if kwargs["metadatas"][0]["atm_id"] == "ATM-GB-0002":
                raise Exception("ChromaDB error")

        mock_collection.upsert.side_effect = upsert
        mock_client = MagicMock()
        mock_client.get_or_create_collection.return_value = mock_collection

        buffer = ChromaBuffer.__new__(ChromaBuffer)
        buffer._ready = True
        buffer._collection = mock_collection
        buffer._chunker = None
        buffer._buffers = defaultdict(list)
        buffer._retry_at = {}
        buffer._last_flush = 0.0
        buffer._buffers["ATM-GB-0001"] = [
            {"text": "ok", "timestamp": "ts", "severity": None, "anomaly_tag": None}
        ]
        buffer._buffers["ATM-GB-0002"] = [
            {"text": "fail", "timestamp": "ts", "severity": None, "anomaly_tag": None}
        ]

        assert buffer.flush_all() is False
        assert "ATM-GB-0001" not in buffer._buffers
        assert len(buffer._buffers["ATM-GB-0002"]) == 1

    def test_buffer_cap_drops_oldest_events(self):
        buffer = ChromaBuffer.__new__(ChromaBuffer)
        buffer._ready = True
        buffer._collection = MagicMock()
        buffer._chunker = None
        buffer._buffers = defaultdict(list)
        buffer._retry_at = {}
        buffer._last_flush = 0.0

        with patch("backend.kafka.chroma_buffer.MAX_BUFFERED_EVENTS", 3):
            with patch("backend.kafka.chroma_buffer.WINDOW_SIZE", 10):
                for i in range(4):
                    buffer.add_event("ATM-GB-0001", f"event {i}", f"ts{i}")

        assert buffer._buffered_count() == 3
        assert [e["text"] for e in buffer._buffers["ATM-GB-0001"]] == [
            "event 1",
            "event 2",
            "event 3",
        ]

    def test_empty_chunks_retain_events(self):
        buffer = ChromaBuffer.__new__(ChromaBuffer)
        buffer._ready = True
        buffer._collection = MagicMock()
        buffer._chunker = MagicMock()
        buffer._chunker.create_documents.return_value = []
        buffer._buffers = defaultdict(list)
        buffer._retry_at = {}
        buffer._last_flush = 0.0
        buffer._buffers["ATM-GB-0001"] = [
            {"text": "x", "timestamp": "t", "severity": None, "anomaly_tag": None}
        ]

        assert buffer._flush_atm_once("ATM-GB-0001") is False
        assert "ATM-GB-0001" in buffer._buffers
        buffer._collection.upsert.assert_not_called()

    def test_flush_if_due_flushes_partial_window_after_interval(self, monkeypatch):
        import backend.kafka.chroma_buffer as cb

        clock = [0.0]
        monkeypatch.setattr(cb.time, "monotonic", lambda: clock[0])

        buffer = ChromaBuffer.__new__(ChromaBuffer)
        buffer._ready = True
        buffer._collection = MagicMock()
        buffer._chunker = None
        buffer._buffers = defaultdict(list)
        buffer._retry_at = {}
        buffer._last_flush = 0.0
        buffer._buffers["ATM-GB-0001"] = [
            {
                "text": "partial",
                "timestamp": "ts",
                "severity": None,
                "anomaly_tag": None,
            }
        ]

        clock[0] = 59.0
        assert buffer.flush_if_due(60) is True
        assert "ATM-GB-0001" in buffer._buffers

        clock[0] = 60.0
        assert buffer.flush_if_due(60) is True
        # The flush runs on a background thread; wait for it.
        buffer._flush_thread.join(timeout=5)
        assert "ATM-GB-0001" not in buffer._buffers
        buffer._collection.upsert.assert_called_once()


def test_flush_if_due_is_non_blocking(monkeypatch):
    import backend.kafka.chroma_buffer as cb

    buffer = ChromaBuffer.__new__(ChromaBuffer)
    buffer._ready = True
    buffer._collection = MagicMock()
    buffer._chunker = MagicMock()
    buffer._chunker.create_documents.return_value = [MagicMock()]
    buffer._buffers = defaultdict(list)
    buffer._retry_at = {}
    buffer._last_flush = 0.0
    buffer._buffers["ATM-GB-0001"] = [
        {
            "text": "partial",
            "timestamp": "ts",
            "severity": None,
            "anomaly_tag": None,
        }
    ]

    calls = []

    def slow_flush(atm_id, force=True):
        calls.append(atm_id)
        time.sleep(2)
        return True

    with patch.object(buffer, "_flush_atm_once", side_effect=slow_flush):
        monkeypatch.setattr(cb.time, "monotonic", lambda: 100.0)
        start = time.monotonic()
        assert buffer.flush_if_due(60) is True
        # Must return immediately; the flush happens on a background thread.
        assert time.monotonic() - start < 1.0
        assert buffer._flush_thread.is_alive()
        buffer._flush_thread.join(timeout=5)
        assert calls == ["ATM-GB-0001"]


def test_add_event_auto_flush_is_non_blocking(monkeypatch):
    buffer = ChromaBuffer.__new__(ChromaBuffer)
    buffer._ready = True
    buffer._collection = MagicMock()
    buffer._chunker = MagicMock()
    buffer._chunker.create_documents.return_value = [MagicMock()]
    buffer._buffers = defaultdict(list)
    buffer._retry_at = {}
    buffer._last_flush = 0.0

    calls = []

    def slow_flush(atm_id, force=True):
        calls.append(atm_id)
        time.sleep(2)
        buffer._buffers.pop(atm_id, None)  # Clear buffer like _flush_atm_once would
        buffer._collection.upsert(documents=[], ids=[], metadatas=[])  # Call upsert
        return True

    with patch.object(buffer, "_flush_atm_once", side_effect=slow_flush):
        with patch("backend.kafka.chroma_buffer.WINDOW_SIZE", 2):
            start = time.monotonic()
            buffer.add_event("ATM-GB-0001", "e1", "ts1")
            buffer.add_event("ATM-GB-0001", "e2", "ts2")
            # Must return immediately; the flush happens on a background thread.
            assert time.monotonic() - start < 1.0
            assert "ATM-GB-0001" in buffer._buffers
            assert buffer._flush_thread.is_alive()
            buffer._flush_thread.join(timeout=5)
            assert "ATM-GB-0001" not in buffer._buffers
            buffer._collection.upsert.assert_called_once()


def test_flush_atm_timeout_is_bounded(monkeypatch):
    import backend.kafka.chroma_buffer as cb

    monkeypatch.setattr(cb, "CHROMA_FLUSH_TIMEOUT_S", 0.1)

    buffer = ChromaBuffer.__new__(ChromaBuffer)
    buffer._ready = True
    buffer._collection = MagicMock()
    buffer._chunker = MagicMock()
    buffer._buffers = defaultdict(list)
    buffer._retry_at = {}
    buffer._last_flush = 0.0
    buffer._buffers["ATM-GB-0001"] = [
        {"text": "x", "timestamp": "ts", "severity": None, "anomaly_tag": None}
    ]

    def slow_flush(atm_id, force=True):
        time.sleep(2)
        return True

    with patch.object(buffer, "_flush_atm_once", side_effect=slow_flush):
        start = time.monotonic()
        assert buffer.flush_atm("ATM-GB-0001") is False
        assert time.monotonic() - start < 1.0
    assert "ATM-GB-0001" in buffer._retry_at


def test_flush_all_timeout_is_bounded(monkeypatch):
    import backend.kafka.chroma_buffer as cb

    monkeypatch.setattr(cb, "CHROMA_FLUSH_TIMEOUT_S", 0.1)

    buffer = ChromaBuffer.__new__(ChromaBuffer)
    buffer._ready = True
    buffer._collection = MagicMock()
    buffer._chunker = MagicMock()
    buffer._buffers = defaultdict(list)
    buffer._retry_at = {}
    buffer._last_flush = 0.0
    buffer._buffers["ATM-GB-0001"] = [
        {"text": "x", "timestamp": "ts", "severity": None, "anomaly_tag": None}
    ]

    calls = []

    def slow_flush_all(force=False):
        calls.append(force)
        time.sleep(2)
        return True

    with patch.object(buffer, "_flush_all_once", side_effect=slow_flush_all):
        start = time.monotonic()
        assert buffer.flush_all(force=True) is False
        assert time.monotonic() - start < 1.0
        assert calls == [True]


def test_embeddings_uses_configured_timeout(monkeypatch):
    import backend.kafka.chroma_buffer as cb

    captured = {}

    class FakeEmbeddings:
        def __init__(self, model, base_url, sync_client_kwargs=None):
            captured["sync_client_kwargs"] = sync_client_kwargs or {}

    monkeypatch.setattr("langchain_ollama.OllamaEmbeddings", FakeEmbeddings)

    cb.OLLAMA_TIMEOUT_SECONDS = 7.0
    cb._build_embeddings()
    assert captured["sync_client_kwargs"] == {"timeout": 7.0}

    cb.OLLAMA_TIMEOUT_SECONDS = 10.0
    cb._build_embeddings()
    assert captured["sync_client_kwargs"] == {"timeout": 10.0}
