"""ChromaDB write buffer for the Kafka consumer.

Accumulates events per ATM in a window buffer. When the window
reaches WINDOW_SIZE events for a given ATM, it flushes:
  1. Concatenates the event texts into a single document
  2. Uses LangChain SemanticChunker (Ollama nomic-embed-text) to split
     the document into chunks for semantic boundaries
  3. Upserts the chunks into the ChromaDB collection. No explicit
     embedding function is passed, so ChromaDB's own default embedding
     function embeds the chunks (not nomic-embed-text).

The ChromaDB collection name is "atm_logs" — consistent with the
existing RAG assistant configuration.

Usage:
    buffer = ChromaBuffer()
    buffer.add_event(atm_id="ATM-GB-0001", text="Transaction completed...", timestamp="...")
    buffer.flush_all()
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import defaultdict
from typing import Any, Callable, Optional
from uuid import uuid4

log = logging.getLogger(__name__)


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float) -> float:
    try:
        value = float(os.getenv(name, str(default)))
        return value if value >= 0 else default
    except (TypeError, ValueError):
        return default


CHROMA_HOST = os.getenv("CHROMA_HOST", "localhost")
CHROMA_PORT = _env_int("CHROMA_PORT", 8001)
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
# Read timeout for Ollama embedding requests. A hung Ollama must not stall
# ingestion indefinitely.
OLLAMA_TIMEOUT_SECONDS = _env_float("OLLAMA_TIMEOUT_SECONDS", 10.0)
WINDOW_SIZE = _env_int("CHROMA_WINDOW_SIZE", 10)
MAX_BUFFERED_EVENTS = max(WINDOW_SIZE, _env_int("CHROMA_MAX_BUFFERED_EVENTS", 10_000))
# How long a Chroma flush (embedding + upsert) is allowed to block the poll
# loop or a shutdown before it is aborted. Events are retained for retry.
CHROMA_FLUSH_TIMEOUT_S = _env_float("CHROMA_FLUSH_TIMEOUT_S", 10.0)
OLLAMA_TIMEOUT_SECONDS = _env_float("OLLAMA_TIMEOUT_SECONDS", 10.0)
FLUSH_RETRY_SECONDS = _env_float("CHROMA_FLUSH_RETRY_SECONDS", 5.0)
COLLECTION_NAME = "atm_logs"

# Bound payload-derived text before it is embedded/returned as RAG
# context (audit KAF-31): producer-controlled values are untrusted, so
# each event text is capped at ingestion and each formatted payload
# value is capped when rendered. 2000 mirrors MAX_RAW_INPUT_CHARS in
# the Kafka handlers.
MAX_EVENT_TEXT_CHARS = 2000
MAX_PAYLOAD_VALUE_CHARS = 200


def _build_chroma_client():
    import chromadb

    return chromadb.HttpClient(host=CHROMA_HOST, port=CHROMA_PORT)


def _build_embeddings():
    from langchain_ollama import OllamaEmbeddings

    return OllamaEmbeddings(
        model="nomic-embed-text",
        base_url=OLLAMA_BASE_URL,
        sync_client_kwargs={"timeout": OLLAMA_TIMEOUT_SECONDS},
    )


def _build_chunker(embeddings):
    import warnings

    with warnings.catch_warnings():
        # langchain-experimental is sunset upstream with no maintained
        # drop-in for SemanticChunker; silence its import-time notice
        # (also covers langchain-community imports inside that chain).
        warnings.simplefilter("ignore", DeprecationWarning)
        from langchain_experimental.text_splitter import SemanticChunker

    return SemanticChunker(embeddings)


class ChromaBuffer:
    def __init__(self):
        self._buffers: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self._client = None
        self._collection = None
        self._embeddings = None
        self._chunker = None
        self._ready = False
        self._retry_at: dict[str, float] = {}
        self._last_flush = time.monotonic()
        # Flushes run in a single background worker thread so a slow/hung
        # Ollama or ChromaDB can never stall the poll loop or shutdown.
        self._flush_lock = threading.Lock()
        self._flush_thread: Optional[threading.Thread] = None
        self._init()

    def _ensure_flush_lock(self) -> None:
        if not hasattr(self, "_flush_lock"):
            self._flush_lock = threading.Lock()
            self._flush_thread: Optional[threading.Thread] = None

    def add_event(
        self,
        atm_id: str,
        text: str,
        timestamp: str,
        severity: Optional[str] = None,
        anomaly_tag: Optional[str] = None,
        flush: bool = True,
        message_id: Optional[str] = None,
    ) -> None:
        if not self._ready:
            return
        # Idempotent on message_id (KAF-16): a redelivered event whose
        # first copy is still buffered for this ATM is not buffered
        # twice. The consumer also defers this call until after the DB
        # flush succeeds; this guard covers the remaining redelivery
        # window while the event sits in the buffer.
        if message_id:
            buffered = self._buffers.get(atm_id) or []
            if any(e.get("message_id") == message_id for e in buffered):
                log.debug(
                    "Skipping duplicate chroma event (message_id=%s, atm_id=%s)",
                    message_id,
                    atm_id,
                )
                return
        # One malformed field must not drop the whole window (audit
        # KAF-36): keep only string severities (numbers are stringified,
        # anything else becomes None). Bound the text (audit KAF-31).
        if severity is not None and not isinstance(severity, str):
            severity = str(severity) if isinstance(severity, (int, float)) else None
        if not isinstance(text, str):
            text = str(text)
        text = text[:MAX_EVENT_TEXT_CHARS]
        self._buffers[atm_id].append(
            {
                "text": text,
                "timestamp": timestamp,
                "severity": severity,
                "anomaly_tag": anomaly_tag,
                "message_id": message_id,
            }
        )
        self._enforce_capacity()
        if flush and len(self._buffers[atm_id]) >= WINDOW_SIZE:
            self._schedule_flush(force=False)

    def _enforce_capacity(self) -> None:
        while self._buffered_count() > MAX_BUFFERED_EVENTS:
            for events in self._buffers.values():
                if events:
                    events.pop(0)
                    log.warning(
                        "Chroma buffer exceeded %d events; dropped the oldest event",
                        MAX_BUFFERED_EVENTS,
                    )
                    break
            else:
                return

    def _init(self) -> None:
        try:
            self._client = _build_chroma_client()
            try:
                self._embeddings = _build_embeddings()
                self._chunker = _build_chunker(self._embeddings)
            except Exception as embed_exc:
                log.warning(
                    "Ollama embeddings unavailable, using simple chunking fallback: %s",
                    embed_exc,
                )
                self._embeddings = None
                self._chunker = None
            self._collection = self._client.get_or_create_collection(
                name=COLLECTION_NAME,
                metadata={"hnsw:space": "cosine"},
            )
            self._ready = True
            log.info("ChromaBuffer initialised. Collection: %s", COLLECTION_NAME)
        except Exception as exc:
            log.warning("ChromaBuffer init failed — ChromaDB writes disabled: %s", exc)
            self._ready = False

    def _schedule_flush(self, force: bool = False) -> None:
        """Kick off a flush on a background worker thread, never blocking.

        At most one flush thread runs at a time; if one is already in flight
        the request is dropped and that in-flight flush covers the work.
        """
        self._ensure_flush_lock()
        with self._flush_lock:
            if self._flush_thread is not None and self._flush_thread.is_alive():
                return
            thread = threading.Thread(
                target=self._run_flush,
                args=(force,),
                daemon=True,
                name="chroma-flush",
            )
            self._flush_thread = thread
            thread.start()

    def _run_flush(self, force: bool) -> None:
        try:
            self.flush_all(force=force)
        except Exception as exc:  # keep the worker thread alive
            log.error("Chroma flush worker failed: %s", exc)

    def _buffered_count(self) -> int:
        return sum(len(events) for events in self._buffers.values())

    def _flush_atm_once(self, atm_id: str, force: bool = False) -> bool:
        """Flush one ATM's buffered events to ChromaDB (synchronous)."""
        events = self._buffers.get(atm_id)
        if not events:
            return True

        now = time.monotonic()
        if not force and self._retry_at.get(atm_id, 0.0) > now:
            return False

        try:
            last_ts = events[-1]["timestamp"]
            severities = [e.get("severity") for e in events if e.get("severity")]
            anomaly_tags = [
                e.get("anomaly_tag") for e in events if e.get("anomaly_tag")
            ]
            dominant_severity = (
                self._get_dominant_severity(severities) if severities else None
            )
            dominant_anomaly = (
                max(set(anomaly_tags), key=anomaly_tags.count) if anomaly_tags else None
            )

            text_with_prefix = "\n".join(f"ATM: {atm_id} | {e['text']}" for e in events)

            if self._chunker:
                chunks = self._chunker.create_documents([text_with_prefix])
                documents = [c.page_content for c in chunks] if chunks else []
            else:
                max_chunk = 500
                words = text_with_prefix.split()
                documents = []
                for i in range(0, len(words), max_chunk):
                    chunk = " ".join(words[i : i + max_chunk])
                    if chunk.strip():
                        documents.append(chunk)

            if not documents:
                self._retry_at[atm_id] = time.monotonic() + FLUSH_RETRY_SECONDS
                log.warning(
                    "ChromaDB produced no chunks for %s; retaining %d events",
                    atm_id,
                    len(events),
                )
                return False

            metadata_list = []
            for _ in documents:
                meta = {"atm_id": atm_id, "last_timestamp": last_ts}
                if dominant_severity:
                    meta["severity"] = dominant_severity
                if dominant_anomaly:
                    meta["_anomaly_tag"] = dominant_anomaly
                metadata_list.append(meta)

            self._collection.upsert(
                documents=documents,
                ids=[f"{atm_id}_{uuid4()}" for _ in documents],
                metadatas=metadata_list,
            )
            log.debug(
                "Flushed %d chunks to ChromaDB for %s (severity=%s, anomaly_tag=%s)",
                len(documents),
                atm_id,
                dominant_severity,
                dominant_anomaly,
            )
        except Exception as exc:
            self._retry_at[atm_id] = time.monotonic() + FLUSH_RETRY_SECONDS
            log.warning(
                "ChromaDB flush failed for %s; retaining %d events for retry: %s",
                atm_id,
                len(events),
                exc,
            )
            return False

        remaining = self._buffers.get(atm_id, [])
        del remaining[: len(events)]
        if not remaining:
            self._buffers.pop(atm_id, None)
        self._retry_at.pop(atm_id, None)
        return True

    def flush_atm(self, atm_id: str, force: bool = True) -> bool:
        """Flush one ATM on a background thread, bounded by CHROMA_FLUSH_TIMEOUT_S.

        Used by the anomaly syncer, which runs on the poll loop thread and
        must never block indefinitely on Ollama or ChromaDB.
        """
        self._ensure_flush_lock()
        result: dict[str, Optional[bool]] = {}

        def _target() -> None:
            try:
                result["value"] = self._flush_atm_once(atm_id, force=force)
            except Exception as exc:  # keep the worker thread alive
                log.error("Chroma flush-atm thread failed: %s", exc)
                result["value"] = False

        thread = threading.Thread(target=_target, daemon=True, name="chroma-flush-atm")
        with self._flush_lock:
            if self._flush_thread is not None and self._flush_thread.is_alive():
                # A flush is already in flight; this ATM's events are part of it.
                self._flush_thread.join(timeout=CHROMA_FLUSH_TIMEOUT_S)
                return bool(result.get("value", True))
            self._flush_thread = thread
            thread.start()
        thread.join(timeout=CHROMA_FLUSH_TIMEOUT_S)
        if thread.is_alive():
            log.error(
                "Chroma flush for %s did not complete within %ss; retaining events",
                atm_id,
                CHROMA_FLUSH_TIMEOUT_S,
            )
            self._retry_at[atm_id] = time.monotonic() + FLUSH_RETRY_SECONDS
            return False
        return bool(result.get("value", False))

    def discard_atm(self, atm_id: str) -> None:
        """Drop buffered events for an ATM after the caller persisted its own retry."""
        self._buffers.pop(atm_id, None)
        self._retry_at.pop(atm_id, None)

    def _get_dominant_severity(self, severities: list[str]) -> Optional[str]:
        priority = {"FATAL": 5, "CRITICAL": 4, "ERROR": 3, "WARNING": 2, "INFO": 1}
        max_priority = 0
        dominant = None
        for sev in severities:
            if not isinstance(sev, str):
                continue
            p = priority.get(sev.upper(), 0)
            if p > max_priority:
                max_priority = p
                dominant = sev
        return dominant

    def _flush_all_once(self, force: bool = False) -> bool:
        ok = True
        for atm_id in list(self._buffers.keys()):
            if not self._flush_atm_once(atm_id, force):
                ok = False
        return ok

    def flush_all(self, force: bool = False) -> bool:
        """Flush all ATMs on a background thread, bounded by CHROMA_FLUSH_TIMEOUT_S.

        Used at shutdown; the join bounds how long shutdown can block.
        """
        self._ensure_flush_lock()
        return self._run_flush_task(self._flush_all_once, force)

    def _run_flush_task(self, target: Callable[[bool], bool], force: bool) -> bool:
        self._ensure_flush_lock()
        result: dict[str, Optional[bool]] = {}

        def _target() -> None:
            try:
                result["value"] = target(force)
            except Exception as exc:  # keep the worker thread alive
                log.error("Chroma flush thread failed: %s", exc)
                result["value"] = False

        thread = threading.Thread(target=_target, daemon=True, name="chroma-flush")
        with self._flush_lock:
            if (
                self._flush_thread is not None
                and self._flush_thread.is_alive()
                and self._flush_thread is not threading.current_thread()
            ):
                # A flush is already in flight; its result covers this request.
                self._flush_thread.join(timeout=CHROMA_FLUSH_TIMEOUT_S)
                return bool(result.get("value", True))
            self._flush_thread = thread
            thread.start()
        thread.join(timeout=CHROMA_FLUSH_TIMEOUT_S)
        if thread.is_alive():
            log.error(
                "Chroma flush did not complete within %ss", CHROMA_FLUSH_TIMEOUT_S
            )
            return False
        return bool(result.get("value", False))

    def flush_if_due(self, interval_s: float) -> bool:
        self._ensure_flush_lock()
        if time.monotonic() - self._last_flush < interval_s:
            return True
        self._schedule_flush(force=False)
        self._last_flush = time.monotonic()
        return True


def format_event_text(msg: dict) -> str:
    parts = [
        f"{msg.get('timestamp', '')}",
        f"[{msg.get('source', 'UNKNOWN')}]",
        f"{msg.get('event_type', '')}:",
        msg.get("message", ""),
    ]
    payload = msg.get("payload") or {}
    if isinstance(payload, dict) and payload:
        # Cap each producer-controlled value (audit KAF-31) so a huge or
        # instruction-bearing payload cannot dominate the embedding/RAG
        # context unbounded.
        kv = ", ".join(
            f"{k}={str(v)[:MAX_PAYLOAD_VALUE_CHARS]}"
            for k, v in list(payload.items())[:5]
        )
        parts.append(f"| {kv}")
    return " ".join(str(p) for p in parts if p)[:MAX_EVENT_TEXT_CHARS]
