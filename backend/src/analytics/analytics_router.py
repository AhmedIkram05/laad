from __future__ import annotations
import logging
import math
from fastapi import APIRouter, Depends, HTTPException, Query
from typing import Optional
from datetime import datetime, timedelta, timezone
from psycopg2.extras import RealDictCursor

from backend.src.auth.auth_router import get_current_user, rate_limit_expensive
from backend.src.database.connection import get_conn, release_conn
from backend.src.cache import get_redis_client

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/analytics", tags=["analytics"])

EVENT_COUNTER_PREFIX = "stats:events:"
ANOMALY_COUNTER_PREFIX = "stats:anomaly:"

ALL_TIME_START = datetime(2000, 1, 1, tzinfo=timezone.utc)
MAX_TIMELINE_BUCKETS = 1000


def _resolve_timeline_window(
    hours: int, bucket_minutes: int
) -> tuple[datetime, int, int]:
    """Return the cutoff, bucket seconds, and effective bucket minutes.

    All-time requests (hours=0) are unbounded, so coarsen the bucket until the
    timeline fits within MAX_TIMELINE_BUCKETS.
    """
    now = datetime.now(timezone.utc)
    if hours == 0:
        cutoff_time = ALL_TIME_START
        span_seconds = (now - ALL_TIME_START).total_seconds()
    else:
        cutoff_time = now - timedelta(hours=hours)
        span_seconds = hours * 3600

    required_minutes = math.ceil(span_seconds / ((MAX_TIMELINE_BUCKETS - 1) * 60))
    effective_minutes = max(bucket_minutes, required_minutes, 1)
    return cutoff_time, effective_minutes * 60, effective_minutes


@router.get("/events")
def get_events_timeline(
    current_user: dict = Depends(get_current_user),
    _rate_limited: None = Depends(rate_limit_expensive),
    hours: int = Query(24, ge=0, le=168),
    bucket_minutes: int = Query(60, ge=5, le=1440),
    sources: Optional[str] = Query(
        None, description="Comma-separated sources: ATM_APP,HARDWARE,TERMINAL_HANDLER"
    ),
):
    """
    Returns time-bucketed event counts per source with anomaly markers.
    """
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cutoff_time, bucket_seconds, bucket_minutes = _resolve_timeline_window(
                hours, bucket_minutes
            )

            source_list = []
            if sources:
                source_list = [
                    s.strip().upper() for s in sources.split(",") if s.strip()
                ]

            if source_list:
                placeholders = ",".join(["%s"] * len(source_list))
                source_filter = f"AND source IN ({placeholders})"
            else:
                source_filter = ""
                source_list = []

            params = [bucket_seconds, bucket_seconds, cutoff_time] + source_list

            events_query = f"""
                WITH time_buckets AS (
                    SELECT
                        to_timestamp(
                            (EXTRACT(EPOCH FROM timestamp)::int / %s) * %s
                        ) as bucket_start,
                        source
                    FROM events
                    WHERE timestamp >= %s {source_filter}
                )
                SELECT
                    bucket_start,
                    source,
                    COUNT(*) as count
                FROM time_buckets
                GROUP BY bucket_start, source
                ORDER BY bucket_start, source
            """
            cur.execute(events_query, params)
            event_rows = cur.fetchall()

            anomaly_params = [bucket_seconds, bucket_seconds, cutoff_time]
            anomalies_query = """
                SELECT DISTINCT
                    to_timestamp(
                        (EXTRACT(EPOCH FROM detected_at)::int / %s) * %s
                    ) as bucket_start,
                    anomaly_type,
                    severity
                FROM anomalies
                WHERE detected_at >= %s
            """
            cur.execute(anomalies_query, anomaly_params)
            anomaly_rows = cur.fetchall()

            buckets = {}
            for row in event_rows:
                bucket_start = row["bucket_start"]
                source = row["source"]
                count = row["count"]
                key = (
                    bucket_start.isoformat()
                    if isinstance(bucket_start, datetime)
                    else str(bucket_start)
                )
                if key not in buckets:
                    buckets[key] = {
                        "bucket_start": key,
                        "sources": {},
                        "anomaly_markers": [],
                    }
                buckets[key]["sources"][source] = count

            anomaly_markers_by_bucket = {}
            for row in anomaly_rows:
                bucket_start = row["bucket_start"]
                anomaly_type = row["anomaly_type"]
                severity = row["severity"]
                key = (
                    bucket_start.isoformat()
                    if isinstance(bucket_start, datetime)
                    else str(bucket_start)
                )
                if key not in anomaly_markers_by_bucket:
                    anomaly_markers_by_bucket[key] = []
                anomaly_markers_by_bucket[key].append(
                    {"type": anomaly_type, "severity": severity}
                )

            # API-30: anomalies in buckets with no events still surface —
            # create an empty-sources bucket for marker-only keys, and
            # emit buckets in chronological order.
            for key, markers in anomaly_markers_by_bucket.items():
                if key not in buckets:
                    buckets[key] = {
                        "bucket_start": key,
                        "sources": {},
                        "anomaly_markers": [],
                    }
                buckets[key]["anomaly_markers"] = markers

            return {
                "time_series": [buckets[key] for key in sorted(buckets)],
                "parameters": {
                    "hours": hours,
                    "bucket_minutes": bucket_minutes,
                    "sources": source_list
                    or ["ATM_APP", "HARDWARE", "TERMINAL_HANDLER"],
                },
            }

    except Exception as e:
        logger.error("Events analytics endpoint failed: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Internal error")
    finally:
        release_conn(conn)


@router.get("/metrics")
def get_metrics_timeline(
    current_user: dict = Depends(get_current_user),
    _rate_limited: None = Depends(rate_limit_expensive),
    hours: int = Query(24, ge=0, le=168),
    bucket_minutes: int = Query(60, ge=5, le=1440),
    sources: Optional[str] = Query(
        None, description="Comma-separated sources: KAFKA,PROMETHEUS,OS,CLOUD"
    ),
):
    """
    Returns time-bucketed metric averages per source with anomaly markers.
    """
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cutoff_time, bucket_seconds, bucket_minutes = _resolve_timeline_window(
                hours, bucket_minutes
            )

            source_list = []
            if sources:
                source_list = [
                    s.strip().upper() for s in sources.split(",") if s.strip()
                ]

            if source_list:
                placeholders = ",".join(["%s"] * len(source_list))
                source_filter = f"AND source IN ({placeholders})"
            else:
                source_filter = ""
                source_list = []

            params = [bucket_seconds, bucket_seconds, cutoff_time] + source_list

            metrics_query = f"""
                WITH time_buckets AS (
                    SELECT
                        to_timestamp(
                            (EXTRACT(EPOCH FROM timestamp)::int / %s) * %s
                        ) as bucket_start,
                        source,
                        metric_name,
                        AVG(metric_value) as avg_value
                    FROM metrics
                    WHERE timestamp >= %s {source_filter}
                    GROUP BY bucket_start, source, metric_name
                )
                SELECT
                    bucket_start,
                    source,
                    metric_name,
                    avg_value
                FROM time_buckets
                ORDER BY bucket_start, source, metric_name
            """
            cur.execute(metrics_query, params)
            metric_rows = cur.fetchall()

            anomaly_params = [bucket_seconds, bucket_seconds, cutoff_time]
            anomalies_query = """
                SELECT DISTINCT
                    to_timestamp(
                        (EXTRACT(EPOCH FROM detected_at)::int / %s) * %s
                    ) as bucket_start,
                    anomaly_type,
                    severity
                FROM anomalies
                WHERE detected_at >= %s
            """
            cur.execute(anomalies_query, anomaly_params)
            anomaly_rows = cur.fetchall()

            buckets = {}
            for row in metric_rows:
                bucket_start = row["bucket_start"]
                source = row["source"]
                metric_name = row["metric_name"]
                avg_value = (
                    float(row["avg_value"]) if row["avg_value"] is not None else 0.0
                )
                key = (
                    bucket_start.isoformat()
                    if isinstance(bucket_start, datetime)
                    else str(bucket_start)
                )
                if key not in buckets:
                    buckets[key] = {
                        "bucket_start": key,
                        "metrics": {},
                        "anomaly_markers": [],
                    }
                if source not in buckets[key]["metrics"]:
                    buckets[key]["metrics"][source] = {}
                buckets[key]["metrics"][source][metric_name] = round(avg_value, 2)

            anomaly_markers_by_bucket = {}
            for row in anomaly_rows:
                bucket_start = row["bucket_start"]
                anomaly_type = row["anomaly_type"]
                severity = row["severity"]
                key = (
                    bucket_start.isoformat()
                    if isinstance(bucket_start, datetime)
                    else str(bucket_start)
                )
                if key not in anomaly_markers_by_bucket:
                    anomaly_markers_by_bucket[key] = []
                anomaly_markers_by_bucket[key].append(
                    {"type": anomaly_type, "severity": severity}
                )

            # API-30: marker-only buckets (no metrics that hour) still
            # surface with an empty metrics map, in chronological order.
            for key, markers in anomaly_markers_by_bucket.items():
                if key not in buckets:
                    buckets[key] = {
                        "bucket_start": key,
                        "metrics": {},
                        "anomaly_markers": [],
                    }
                buckets[key]["anomaly_markers"] = markers

            return {
                "time_series": [buckets[key] for key in sorted(buckets)],
                "parameters": {
                    "hours": hours,
                    "bucket_minutes": bucket_minutes,
                    "sources": source_list or ["KAFKA", "PROMETHEUS", "OS", "CLOUD"],
                },
            }

    except Exception as e:
        logger.error("Metrics analytics endpoint failed: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Internal error")
    finally:
        release_conn(conn)


@router.get("/metrics/list")
def get_available_metrics(
    current_user: dict = Depends(get_current_user),
):
    """
    Returns list of unique metric names available in the database.
    """
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT DISTINCT metric_name
                FROM metrics
                ORDER BY metric_name
            """)
            rows = cur.fetchall()
            return {"metrics": [row["metric_name"] for row in rows]}
    except Exception as e:
        logger.error("Metrics list endpoint failed: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Internal error")
    finally:
        release_conn(conn)


def increment_event_counter(source: str, hour: str) -> None:
    """Increment the event counter for a source in a given hour bucket.

    Increment + expire run in one pipeline (API-40) so a crash between
    them cannot leave a permanent key without a TTL.
    """
    client = get_redis_client()
    if client is None:
        return
    try:
        key = f"{EVENT_COUNTER_PREFIX}{source}:{hour}"
        pipe = client.pipeline()
        pipe.incr(key)
        pipe.expire(key, 86400 * 7)
        pipe.execute()
    except Exception as e:
        logger.warning(f"Failed to increment event counter: {e}")


def increment_anomaly_counter(anomaly_type: str, hour: str) -> None:
    """Increment the anomaly counter for a type in a given hour bucket."""
    client = get_redis_client()
    if client is None:
        return
    try:
        key = f"{ANOMALY_COUNTER_PREFIX}type:{hour}"
        pipe = client.pipeline()
        pipe.zincrby(key, 1, anomaly_type)
        pipe.expire(key, 86400 * 7)
        pipe.execute()
    except Exception as e:
        logger.warning(f"Failed to increment anomaly counter: {e}")


@router.get("/stats/realtime")
def get_realtime_stats(
    current_user: dict = Depends(get_current_user),
    _rate_limited: None = Depends(rate_limit_expensive),
    hours: int = Query(24, ge=0, le=168),
):
    """Get real-time analytics stats from Redis counters.

    Returns event counts by source, anomaly type frequency, and the
    monitored-entity count (``unique_atms``: rows in the atms table —
    the former HyperLogLog tracking was dead code and has been removed,
    API-41).
    Falls back to PostgreSQL queries when Redis counters are empty or unavailable.
    When hours=0, returns all-time stats directly from the database.
    """
    client = get_redis_client()
    events_by_source = {}
    anomaly_types = {}
    unique_atms = 0

    all_time = hours == 0

    # For time-bounded queries, try Redis counters first
    if not all_time and client is not None:
        try:
            cutoff_time = datetime.now(timezone.utc) - timedelta(hours=hours)
            # SCAN instead of KEYS: non-blocking, safe on production Redis
            event_keys = list(client.scan_iter(f"{EVENT_COUNTER_PREFIX}*"))
            if event_keys:
                values = client.mget(event_keys)
                for key, value in zip(event_keys, values):
                    if not value:
                        continue
                    parts = key.replace(EVENT_COUNTER_PREFIX, "").split(":")
                    source = parts[0]
                    # Filter by hour bucket from key: stats:events:{source}:{hour}
                    if len(parts) > 1:
                        try:
                            key_hour = datetime.strptime(
                                parts[1], "%Y-%m-%dT%H"
                            ).replace(tzinfo=timezone.utc)
                            if cutoff_time and key_hour < cutoff_time:
                                continue
                        except ValueError:
                            continue
                    events_by_source[source] = events_by_source.get(source, 0) + int(
                        value
                    )

            anomaly_keys = list(client.scan_iter(f"{ANOMALY_COUNTER_PREFIX}type:*"))
            # Filter by hour bucket from key: stats:anomaly:type:{hour}
            fresh_keys = []
            for key in anomaly_keys:
                hour_str = key.replace(f"{ANOMALY_COUNTER_PREFIX}type:", "")
                try:
                    key_hour = datetime.strptime(hour_str, "%Y-%m-%dT%H").replace(
                        tzinfo=timezone.utc
                    )
                    if cutoff_time and key_hour < cutoff_time:
                        continue
                except ValueError:
                    continue
                fresh_keys.append(key)
            if fresh_keys:
                # One pipelined round-trip instead of a zrange per key.
                pipe = client.pipeline()
                for key in fresh_keys:
                    pipe.zrange(key, 0, -1, withscores=True)
                for entries in pipe.execute():
                    for atype, score in entries:
                        anomaly_types[atype] = anomaly_types.get(atype, 0) + int(score)
        except Exception as e:
            logger.warning(f"Redis stats failed, falling back to DB: {e}")

    # DB fallback: each section falls back independently. Redis may
    # return partial data (e.g. event counters but no anomaly
    # counters), so the whole DB query must not be skipped just
    # because one section was populated by Redis.
    cutoff = (
        datetime.now(timezone.utc) - timedelta(hours=hours) if not all_time else None
    )

    if all_time or not events_by_source:
        conn = get_conn()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                if cutoff is not None:
                    cur.execute(
                        "SELECT source, COUNT(*) as cnt FROM events WHERE timestamp >= %s GROUP BY source",
                        (cutoff,),
                    )
                else:
                    cur.execute(
                        "SELECT source, COUNT(*) as cnt FROM events GROUP BY source",
                    )
                for row in cur.fetchall():
                    events_by_source[row["source"]] = (
                        events_by_source.get(row["source"], 0) + row["cnt"]
                    )

                # Also count metric sources (increment_event_counter is called from both event and metric handlers)
                if cutoff is not None:
                    cur.execute(
                        "SELECT source, COUNT(*) as cnt FROM metrics WHERE timestamp >= %s GROUP BY source",
                        (cutoff,),
                    )
                else:
                    cur.execute(
                        "SELECT source, COUNT(*) as cnt FROM metrics GROUP BY source",
                    )
                for row in cur.fetchall():
                    events_by_source[row["source"]] = (
                        events_by_source.get(row["source"], 0) + row["cnt"]
                    )
        except Exception as e:
            logger.error(f"DB fallback for realtime stats failed: {e}", exc_info=True)
        finally:
            release_conn(conn)

    if all_time or not anomaly_types:
        conn = get_conn()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                if cutoff is not None:
                    cur.execute(
                        "SELECT anomaly_type, COUNT(*) as cnt FROM anomalies WHERE detected_at >= %s GROUP BY anomaly_type",
                        (cutoff,),
                    )
                else:
                    cur.execute(
                        "SELECT anomaly_type, COUNT(*) as cnt FROM anomalies GROUP BY anomaly_type",
                    )
                for row in cur.fetchall():
                    anomaly_types[row["anomaly_type"]] = row["cnt"]
        except Exception as e:
            logger.error(f"DB fallback for realtime stats failed: {e}", exc_info=True)
        finally:
            release_conn(conn)

    # Always count total monitored entities (ATMs + Servers) from the atms table
    conn = None
    try:
        conn = get_conn()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT COUNT(*) as cnt FROM atms")
            row = cur.fetchone()
            unique_atms = row["cnt"] if row else 0
    except Exception as e:
        logger.error(f"Failed to count monitored entities: {e}", exc_info=True)
    finally:
        if conn is not None:
            release_conn(conn)

    return {
        "events_by_source": events_by_source,
        "anomaly_types": anomaly_types,
        "unique_atms": unique_atms,
    }


@router.get("/entities")
def list_entities(current_user: dict = Depends(get_current_user)):
    """Return all ATM and server entity IDs from the atms table."""
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                "SELECT atm_id, os_version, location_code FROM atms ORDER BY atm_id"
            )
            rows = cur.fetchall()
        return {"entities": [dict(r) for r in rows]}
    except Exception as e:
        logger.error(f"Failed to fetch entities: {e}", exc_info=True)
        return {"entities": []}
    finally:
        release_conn(conn)
