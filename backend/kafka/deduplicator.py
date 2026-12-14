"""Kafka message deduplicator with Redis-backed persistence.

Primary: per-message Redis keys (`SET <id> 1 EX ttl NX`) — the TTL is bounded
per key, so memory stays capped, and `check_and_mark()` does the whole
check+mark in a single round-trip.

Fallback: in-memory LRU OrderedDict — used when Redis is unavailable. When
Redis is down the availability is re-probed periodically (and immediately
after any Redis operation failure) instead of being cached for the life of
the process.

Usage:
    dedup = Deduplicator(max_size=10_000, ttl_seconds=3600)
    if dedup.check_and_mark(message_id):
        continue  # duplicate
"""

from __future__ import annotations

import logging
import time
from collections import OrderedDict
from typing import Iterable, Optional


from backend.src.cache import get_redis_client

logger = logging.getLogger(__name__)

DEDUP_TTL_SECONDS = 3600
# Re-probe cadence while Redis is believed down, and cool-down after an
# in-flight operation fails (avoids hammering a flapping Redis per message).
_REDIS_PROBE_INTERVAL_S = 60.0
_REDIS_RETRY_PROBE_S = 5.0


class Deduplicator:
    """Hybrid deduplicator: Redis per-message keys (primary) + in-memory LRU (fallback)."""

    def __init__(self, max_size: int = 10_000, ttl_seconds: int = DEDUP_TTL_SECONDS):
        self._seen: OrderedDict[str, None] = OrderedDict()
        self._max_size = max_size
        self._ttl_seconds = ttl_seconds
        self._key_prefix = "kafka:dedup:id"
        self._use_redis: Optional[bool] = None
        self._probe_after: Optional[float] = None

    def _is_redis_available(self) -> bool:
        """Check if Redis is available for deduplication.

        An explicit False is sticky only when it was pinned (tests) or the
        re-probe window has not elapsed yet; Redis being down never pins the
        fallback for the life of the process.
        """
        if self._use_redis is True:
            return True
        if self._use_redis is False:
            if self._probe_after is None:
                return False
            if time.monotonic() < self._probe_after:
                return False

        client = get_redis_client()
        if client is not None:
            try:
                client.ping()
                self._use_redis = True
                self._probe_after = None
                return True
            except Exception:
                pass
        self._use_redis = False
        self._probe_after = time.monotonic() + _REDIS_PROBE_INTERVAL_S
        return False

    def _mark_redis_unavailable(self) -> None:
        self._use_redis = False
        self._probe_after = time.monotonic() + _REDIS_RETRY_PROBE_S

    def _key(self, message_id: str, topic: str | None) -> str:
        ns = topic or "id"
        return f"kafka:dedup:{ns}:{message_id}"

    def _check_and_mark_memory(self, message_id: str) -> bool:
        duplicate = message_id in self._seen
        if duplicate:
            self._seen.move_to_end(message_id)
        else:
            self._seen[message_id] = None
            while len(self._seen) > self._max_size:
                self._seen.popitem(last=False)
        return duplicate

    def check_and_mark(self, message_id, topic: str | None = None) -> bool:
        """Mark message_id as seen and report whether it was already seen.

        Returns True when message_id was seen before (duplicate). One Redis
        round-trip on the happy path (SET NX EX returns None when the key
        already existed).

        KAF-18: ids are normalised with str() so int 123 and "123" share one
        mark, and keys are namespaced by topic when given so an id reused
        across topics does not silently skip the second message.
        """
        if not message_id:
            return False
        message_id = str(message_id)
        if self._is_redis_available():
            try:
                client = get_redis_client()
                if client is not None:
                    created = client.set(
                        self._key(message_id, topic),
                        1,
                        nx=True,
                        ex=self._ttl_seconds,
                    )
                    return not created
            except Exception as e:
                logger.warning(
                    f"Redis dedup check failed, falling back to in-memory: {e}"
                )
                self._mark_redis_unavailable()
        ns = topic or "id"
        return self._check_and_mark_memory(f"{ns}:{message_id}")

    def is_duplicate(self, message_id, topic: str | None = None) -> bool:
        """Check if a message_id has been seen before (without marking it)."""
        if not message_id:
            return False
        message_id = str(message_id)
        if self._is_redis_available():
            try:
                client = get_redis_client()
                if client is not None:
                    return bool(client.exists(self._key(message_id, topic)))
            except Exception as e:
                logger.warning(
                    f"Redis dedup check failed, falling back to in-memory: {e}"
                )
                self._mark_redis_unavailable()

        ns = topic or "id"
        return f"{ns}:{message_id}" in self._seen

    def mark_seen(self, message_id, topic: str | None = None) -> None:
        """Mark a message_id as seen (idempotent)."""
        if not message_id:
            return
        message_id = str(message_id)
        if self._is_redis_available():
            try:
                client = get_redis_client()
                if client is not None:
                    client.set(
                        self._key(message_id, topic),
                        1,
                        ex=self._ttl_seconds,
                    )
            except Exception as e:
                logger.warning(
                    f"Redis dedup mark_seen failed, falling back to in-memory: {e}"
                )
                self._mark_redis_unavailable()

        ns = topic or "id"
        mem_key = f"{ns}:{message_id}"
        if mem_key in self._seen:
            self._seen.move_to_end(mem_key)
        else:
            self._seen[mem_key] = None
            if len(self._seen) > self._max_size:
                self._seen.popitem(last=False)

    def mark_batch(self, message_ids: Iterable, topic: str | None = None) -> None:
        """Mark many message_ids as seen (idempotent, one Redis round-trip).

        Used after a poll batch has been flushed to Postgres: marks must not
        land before the data is durable, or redelivered messages would be
        wrongly skipped as duplicates.
        """
        ids = [str(mid) for mid in message_ids if mid]
        if not ids:
            return
        if self._is_redis_available():
            try:
                client = get_redis_client()
                if client is not None:
                    pipe = client.pipeline(transaction=False)
                    for mid in ids:
                        pipe.set(self._key(mid, topic), 1, ex=self._ttl_seconds)
                    pipe.execute()
                    return
            except Exception as e:
                logger.warning(
                    f"Redis dedup mark_batch failed, falling back to in-memory: {e}"
                )
                self._mark_redis_unavailable()
        ns = topic or "id"
        for mid in ids:
            self._check_and_mark_memory(f"{ns}:{mid}")
