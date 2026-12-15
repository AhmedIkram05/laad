"""Anomaly syncer - syncs detected anomalies from PostgreSQL to ChromaDB.

This module periodically queries the anomalies table and syncs all anomaly types
(A1-A7, UNKNOWN, NORMAL) to ChromaDB for RAG retrieval. This allows the RAG
diagnostic assistant to answer questions about any anomaly type across any ATM.

Previously this only synced UNKNOWN and NORMAL anomalies, which meant A1-A7
anomalies were invisible to the RAG — queries like "what are all the issues with
ATM 1" would miss most of the data.

The syncer:
- Runs on a configurable interval (default: 60 seconds)
- Queries all anomaly types not yet synced
- Formats each anomaly as a text chunk with ATM ID and details
- Upserts to ChromaDB with appropriate metadata (atm_id, severity, _anomaly_tag)

Usage:
    from backend.kafka.anomaly_syncer import AnomalySyncer
    syncer = AnomalySyncer()
    syncer.run()  # Run once
    # or
    syncer.start(interval=60)  # Run continuously
"""

from __future__ import annotations

import logging
import os
from collections import deque

from backend.src.cache import get_redis_client
from backend.src.database.connection import get_cursor
from backend.kafka.chroma_buffer import ChromaBuffer

log = logging.getLogger(__name__)


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return default


CHROMA_HOST = os.getenv("CHROMA_HOST", "localhost")
CHROMA_PORT = _env_int("CHROMA_PORT", 8001)

# Matches the 7-day default anomaly retention (retention_config): sync state
# only needs to outlive the row's stay in the table.
SYNC_STATE_TTL_SECONDS = 7 * 24 * 3600
SYNC_CURSOR_KEY = "anomaly:sync:cursor"
SYNC_PENDING_KEY = "anomaly:sync:pending"
SYNC_ATTEMPT_KEY_PREFIX = "anomaly:sync:attempts:"
SYNC_BATCH_SIZE = _env_int("ANOMALY_SYNC_BATCH_SIZE", 100)
MAX_SYNC_ATTEMPTS = _env_int("ANOMALY_SYNC_MAX_ATTEMPTS", 30)
SYNC_MEMORY_STATE_MAX = 10_000


class AnomalySyncer:
    """Syncs anomalies from PostgreSQL to ChromaDB."""

    def __init__(self):
        self._chroma_buffer = None
        self._synced_ids: set[int] = set()
        self._synced_order: deque[int] = deque()
        self._cursor: int | None = None
        self._pending_ids: set[int] = set()
        self._attempts: dict[int, int] = {}
        self._last_batch_max_id = 0
        self._init_chroma()

    def _init_chroma(self) -> None:
        """Initialize ChromaDB connection."""
        try:
            self._chroma_buffer = ChromaBuffer()
            log.info("AnomalySyncer initialized")
        except Exception as e:
            log.warning("ChromaDB unavailable for anomaly syncer: %s", e)
            self._chroma_buffer = None

    def _sync_state_key(self, anomaly_id: int) -> str:
        return f"anomaly:synced:{anomaly_id}"

    def _get_cursor(self) -> int:
        if self._cursor is not None:
            return self._cursor
        try:
            client = get_redis_client()
            raw = client.get(SYNC_CURSOR_KEY) if client is not None else None
            self._cursor = int(raw) if raw is not None else 0
        except Exception as e:
            log.warning("Redis sync cursor read failed, starting from 0: %s", e)
            self._cursor = 0
        return self._cursor

    def _set_cursor(self, anomaly_id: int) -> None:
        if anomaly_id <= self._get_cursor():
            return
        self._cursor = anomaly_id
        try:
            client = get_redis_client()
            if client is not None:
                client.set(SYNC_CURSOR_KEY, anomaly_id)
        except Exception as e:
            log.warning("Redis sync cursor write failed, in-memory only: %s", e)

    def _attempt_key(self, anomaly_id: int) -> str:
        return f"{SYNC_ATTEMPT_KEY_PREFIX}{anomaly_id}"

    def _load_pending(self) -> set[int]:
        ids = set(self._pending_ids)
        try:
            client = get_redis_client()
            if client is not None:
                ids |= {int(aid) for aid in client.smembers(SYNC_PENDING_KEY)}
        except Exception as e:
            log.warning("Redis pending-anomaly read failed: %s", e)
        self._pending_ids = ids
        return ids

    def _add_pending(self, anomaly_ids: list[int]) -> bool:
        """Persist failed ids for retry; return True when Redis accepted them."""
        if not anomaly_ids:
            return True
        self._pending_ids.update(anomaly_ids)
        try:
            client = get_redis_client()
            if client is None:
                return False
            client.sadd(SYNC_PENDING_KEY, *anomaly_ids)
            return True
        except Exception as e:
            log.warning("Redis pending-anomaly write failed, in-memory only: %s", e)
            return False

    def _remove_pending(self, anomaly_ids: list[int]) -> None:
        if not anomaly_ids:
            return
        self._pending_ids.difference_update(anomaly_ids)
        for anomaly_id in anomaly_ids:
            self._attempts.pop(anomaly_id, None)
        try:
            client = get_redis_client()
            if client is not None:
                client.srem(SYNC_PENDING_KEY, *anomaly_ids)
                for anomaly_id in anomaly_ids:
                    client.delete(self._attempt_key(anomaly_id))
        except Exception as e:
            log.warning("Redis pending-anomaly cleanup failed: %s", e)

    def _record_failures(self, anomaly_ids: list[int]) -> list[int]:
        """Increment failure counts and return ids that exhausted their retries."""
        dead_lettered: list[int] = []
        client = None
        try:
            client = get_redis_client()
        except Exception:
            client = None

        for anomaly_id in anomaly_ids:
            attempts = self._attempts.get(anomaly_id, 0) + 1
            if client is not None:
                try:
                    attempts = max(
                        attempts, int(client.incr(self._attempt_key(anomaly_id)))
                    )
                    client.expire(self._attempt_key(anomaly_id), SYNC_STATE_TTL_SECONDS)
                except Exception as e:
                    log.warning("Redis sync-attempt write failed: %s", e)
            self._attempts[anomaly_id] = attempts
            if attempts >= MAX_SYNC_ATTEMPTS:
                dead_lettered.append(anomaly_id)

        return dead_lettered

    def _already_synced(self, anomaly_ids: list[int]) -> set[int]:
        """Ids from anomaly_ids already synced to Chroma.

        Redis-backed so state survives restarts (no duplicate re-syncs with
        fresh chunk ids); falls back to the in-memory set when Redis is
        unavailable.
        """
        known = {i for i in anomaly_ids if i in self._synced_ids}
        if not anomaly_ids:
            return known
        try:
            client = get_redis_client()
            if client is None:
                return known
            # One round-trip for the whole batch (audit KAF-32) instead of
            # one EXISTS per id; fall back to per-key EXISTS only for
            # clients without MGET.
            keys = [self._sync_state_key(aid) for aid in anomaly_ids]
            try:
                values = client.mget(keys)
            except AttributeError:
                values = [client.exists(key) for key in keys]
            if values is None or len(values) != len(anomaly_ids):
                raise ValueError("unexpected MGET result length")
            return known | {aid for aid, value in zip(anomaly_ids, values) if value}
        except Exception as e:
            log.warning("Redis sync-state check failed, using in-memory: %s", e)
            return known

    def _mark_synced(self, anomaly_ids: list[int]) -> None:
        """Record anomaly ids as synced (Redis with retention-sized TTL + memory)."""
        for aid in anomaly_ids:
            if aid not in self._synced_ids:
                self._synced_ids.add(aid)
                self._synced_order.append(aid)
        while len(self._synced_order) > SYNC_MEMORY_STATE_MAX:
            self._synced_ids.discard(self._synced_order.popleft())
        try:
            client = get_redis_client()
            if client is None:
                return
            # One pipelined round-trip for the batch (audit KAF-32);
            # fall back to per-key SET for clients without pipelines.
            try:
                pipe = client.pipeline(transaction=False)
            except AttributeError:
                pipe = None
            if pipe is None:
                for aid in anomaly_ids:
                    client.set(self._sync_state_key(aid), 1, ex=SYNC_STATE_TTL_SECONDS)
            else:
                for aid in anomaly_ids:
                    pipe.set(self._sync_state_key(aid), 1, ex=SYNC_STATE_TTL_SECONDS)
                pipe.execute()
        except Exception as e:
            log.warning("Redis sync-state write failed, in-memory only: %s", e)

    def _get_unsynced_anomalies(self) -> list[dict]:
        """Query the next batch of unsynced anomalies in id order.

        Uses a persisted keyset cursor so older rows cannot be starved by the
        newest window. Rows with a NULL atm_id are never synced (ZSCORE
        anomalies carry no ATM and would pollute the index as "ATM: None").
        """
        cursor = self._get_cursor()
        self._last_batch_max_id = cursor
        query = """
            SELECT id, detected_at, anomaly_type, atm_id, severity, title, explanation
            FROM anomalies
            WHERE id > %s
              AND anomaly_type IS NOT NULL
              AND atm_id IS NOT NULL
            ORDER BY id ASC LIMIT %s
        """
        try:
            with get_cursor(commit=True) as cur:
                cur.execute(query, (cursor, SYNC_BATCH_SIZE))
                rows = cur.fetchall()
                if rows:
                    self._last_batch_max_id = max(row["id"] for row in rows)
                already = self._already_synced([row["id"] for row in rows])
                return [
                    {
                        "id": row["id"],
                        "detected_at": row["detected_at"],
                        "anomaly_type": row["anomaly_type"],
                        "atm_id": row["atm_id"],
                        "severity": row["severity"],
                        "title": row["title"],
                        "explanation": row["explanation"],
                    }
                    for row in rows
                    if row["id"] not in already
                ]
        except Exception as e:
            log.error("Failed to query anomalies: %s", e)
            return []

    def _get_pending_anomalies(self) -> list[dict] | None:
        anomaly_ids = sorted(self._load_pending())
        if not anomaly_ids:
            return []
        query = """
            SELECT id, detected_at, anomaly_type, atm_id, severity, title, explanation
            FROM anomalies
            WHERE id = ANY(%s)
              AND anomaly_type IS NOT NULL
              AND atm_id IS NOT NULL
            ORDER BY id ASC
        """
        try:
            with get_cursor(commit=True) as cur:
                cur.execute(query, (anomaly_ids,))
                return [
                    {
                        "id": row["id"],
                        "detected_at": row["detected_at"],
                        "anomaly_type": row["anomaly_type"],
                        "atm_id": row["atm_id"],
                        "severity": row["severity"],
                        "title": row["title"],
                        "explanation": row["explanation"],
                    }
                    for row in cur.fetchall()
                ]
        except Exception as e:
            log.error("Failed to query pending anomalies: %s", e)
            return None

    def _format_anomaly_text(self, anomaly: dict) -> str:
        """Format anomaly as text for ChromaDB embedding."""
        parts = [
            f"[{anomaly['anomaly_type']}] {anomaly.get('title', 'Unknown anomaly')}",
            f"ATM: {anomaly['atm_id']}",
            f"Detected: {anomaly['detected_at'].isoformat() if anomaly.get('detected_at') else 'N/A'}",
        ]

        explanation = anomaly.get("explanation")
        if explanation:
            if isinstance(explanation, str):
                parts.append(f"Details: {explanation[:500]}")
            elif isinstance(explanation, dict):
                details = ", ".join(f"{k}={v}" for k, v in explanation.items() if v)
                parts.append(f"Details: {details[:500]}")

        return " | ".join(parts)

    def sync_once(self) -> dict:
        """Run a single sync cycle. Returns summary of synced anomalies."""
        if not self._chroma_buffer or not self._chroma_buffer._ready:
            return {"synced": 0, "status": "chroma_unavailable"}

        anomalies = self._get_unsynced_anomalies()
        pending = self._get_pending_anomalies()
        if pending is not None:
            already = self._already_synced([a["id"] for a in pending])
            stale = [a["id"] for a in pending if a["id"] in already]
            pending = [a for a in pending if a["id"] not in already]
            self._remove_pending(stale)
            live = {a["id"] for a in pending}
            self._remove_pending(sorted(self._load_pending() - live))
        else:
            pending = []
        merged = {a["id"]: a for a in pending}
        for anomaly in anomalies:
            merged.setdefault(anomaly["id"], anomaly)
        anomalies = list(merged.values())

        if not anomalies:
            # The batch was entirely already-synced or removed by retention;
            # advance past it so it is not re-read forever.
            self._set_cursor(self._last_batch_max_id)
            return {"synced": 0, "status": "no_new_anomalies"}

        synced_count = 0
        failed_ids: list[int] = []
        by_atm: dict[str, list[int]] = {}
        for anomaly in anomalies:
            try:
                text = self._format_anomaly_text(anomaly)
                timestamp = (
                    anomaly["detected_at"].isoformat()
                    if anomaly.get("detected_at")
                    else "2026-01-01T00:00:00+00:00"
                )
                severity = anomaly.get("severity", "INFO")
                anomaly_type = anomaly["anomaly_type"]

                self._chroma_buffer.add_event(
                    atm_id=anomaly["atm_id"],
                    text=text,
                    timestamp=timestamp,
                    severity=severity,
                    anomaly_tag=anomaly_type,
                    flush=False,
                )
                by_atm.setdefault(anomaly["atm_id"], []).append(anomaly["id"])
            except Exception as e:
                failed_ids.append(anomaly["id"])
                log.warning("Failed to sync anomaly %d: %s", anomaly["id"], e)

        for atm_id, anomaly_ids in by_atm.items():
            if self._chroma_buffer.flush_atm(atm_id, force=True):
                self._mark_synced(anomaly_ids)
                self._remove_pending(anomaly_ids)
                synced_count += len(anomaly_ids)
            else:
                # The syncer retries from the DB pending set; drop the buffer
                # copy so a retry cannot upsert the same anomaly twice.
                self._chroma_buffer.discard_atm(atm_id)
                failed_ids.extend(anomaly_ids)
                log.warning(
                    "ChromaDB flush failed for %s; %d anomalies queued for retry",
                    atm_id,
                    len(anomaly_ids),
                )

        dead_lettered = self._record_failures(failed_ids)
        if dead_lettered:
            log.error(
                "Dropping %d anomalies after %d failed sync attempts: %s",
                len(dead_lettered),
                MAX_SYNC_ATTEMPTS,
                dead_lettered,
            )
            self._mark_synced(dead_lettered)
            self._remove_pending(dead_lettered)
            failed_ids = [aid for aid in failed_ids if aid not in dead_lettered]

        pending_ok = self._add_pending(failed_ids)
        if not failed_ids or pending_ok:
            self._set_cursor(self._last_batch_max_id)

        if not failed_ids:
            log.info("Synced %d anomalies to ChromaDB", synced_count)
            return {"synced": synced_count, "status": "success"}

        return {"synced": synced_count, "status": "retrying"}

    def run(self, interval: int = 60) -> None:
        """Run the syncer continuously.

        Args:
            interval: Seconds between sync cycles (default: 60)
        """
        import time

        log.info("Starting anomaly syncer (interval=%ds)", interval)
        while True:
            try:
                result = self.sync_once()
                log.debug("Anomaly syncer result: %s", result)
            except Exception as e:
                log.error("Anomaly syncer error: %s", e)
            time.sleep(interval)


def run_syncer(interval: int = 60) -> None:
    """Entry point for running the anomaly syncer as a standalone process."""
    syncer = AnomalySyncer()
    syncer.run(interval)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Sync anomalies to ChromaDB")
    parser.add_argument(
        "--interval", type=int, default=60, help="Sync interval in seconds"
    )
    args = parser.parse_args()
    run_syncer(args.interval)
