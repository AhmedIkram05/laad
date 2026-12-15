"""Anomalies router.

Endpoints:
    GET   /anomalies                    — paginated, filterable anomaly list (supports grouping)
    GET   /anomalies/{id}               — fetch one anomaly by id (detail page identity)
    PATCH /anomalies/{id}/resolve       — mark anomaly inactive
    PATCH /anomalies/{id}/star          — toggle starred
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from psycopg2.extras import RealDictCursor

from backend.src.auth.auth_router import get_current_user, get_db_connection
from backend.src.cache import get_redis_client

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/anomalies", tags=["anomalies"])

CACHE_TTL = 15
CACHE_PREFIX = "anomaly:list:"


class FeedbackRequest(BaseModel):
    rating: str  # 'LIKE' or 'DISLIKE'


def _get_cache_key(params: dict) -> str:
    """Generate a cache key from query parameters."""
    param_str = json.dumps(params, sort_keys=True)
    param_hash = hashlib.sha256(param_str.encode()).hexdigest()[:16]
    return f"{CACHE_PREFIX}{param_hash}"


def _get_cached_result(params: dict) -> Optional[dict]:
    """Get cached anomaly list result."""
    client = get_redis_client()
    if client is None:
        return None
    try:
        key = _get_cache_key(params)
        cached = client.get(key)
        if cached:
            logger.info(f"Anomaly list cache hit for {key}")
            return json.loads(cached)
        return None
    except Exception as e:
        logger.warning(f"Anomaly cache get failed: {e}")
        return None


def _cache_result(params: dict, result: dict) -> None:
    """Cache anomaly list result."""
    client = get_redis_client()
    if client is None:
        return
    try:
        key = _get_cache_key(params)
        client.set(key, json.dumps(result), ex=CACHE_TTL)
    except Exception as e:
        logger.warning(f"Anomaly cache set failed: {e}")


def _invalidate_anomaly_cache() -> None:
    """Invalidate all anomaly list cache entries."""
    client = get_redis_client()
    if client is None:
        return
    try:
        keys = client.keys(f"{CACHE_PREFIX}*")
        if keys:
            client.delete(*keys)
            logger.info(f"Invalidated {len(keys)} anomaly cache entries")
    except Exception as e:
        logger.warning(f"Anomaly cache invalidation failed: {e}")


@router.get("")
def listAnomalies(
    atm_id: Optional[str] = Query(None),
    severity: Optional[str] = Query(None),
    is_active: Optional[int] = Query(None),
    anomaly_type: Optional[str] = Query(None),
    from_date: Optional[datetime] = Query(None),
    to_date: Optional[datetime] = Query(None),
    group_by: Optional[str] = Query(None),
    detection_source: Optional[str] = Query(
        None, description="Filter by detection source: ML_ENSEMBLE, ZSCORE, HEURISTIC"
    ),
    is_starred: Optional[int] = Query(
        None, description="Filter by starred state: 1=starred, 0=unstarred"
    ),
    entity_type: Optional[str] = Query(
        None,
        description="Filter by entity type: 'atm' (ATM-GB-*) or 'server' (ATM-SERVER-*)",
    ),
    sort_by: Optional[str] = Query(
        default="score",
        description="Sort by: score (default, criticality), detected_at (most recent), severity",
    ),
    # Default caps the unbounded fetchall: the UI paginates client-side and
    # previously received the entire anomalies table when limit was omitted.
    limit: Optional[int] = Query(
        default=200,
        ge=0,
        le=1000,
        description="Max rows to return (default 200, max 1000); pass explicitly to override",
    ),
    offset: int = Query(default=0, ge=0),
    currentUser: dict = Depends(get_current_user),
    conn=Depends(get_db_connection),
):
    """Returns a paginated, filterable list of anomalies.
    Supports grouping modes: `atm`, `atm_anomaly`, `title_atm`.
    Default sort is by criticality score (score), not by most recent.
    Unknown anomalies (UNKNOWN type) are ranked lowest (score=0 + severity + age).
    Results are cached in Redis for {CACHE_TTL} seconds.
    """
    cache_params = {
        "atm_id": atm_id,
        "severity": severity,
        "is_active": is_active,
        "anomaly_type": anomaly_type,
        "from_date": from_date,
        "to_date": to_date,
        "group_by": group_by,
        "detection_source": detection_source,
        "is_starred": is_starred,
        "entity_type": entity_type,
        "sort_by": sort_by,
        "limit": limit,
        "offset": offset,
    }
    cached = _get_cached_result(cache_params)
    if cached:
        return cached

    # Filter specs as (clause_template, values). {a} is the table-alias
    # prefix ("" unqualified for the main query, e.g. "a2." inside a
    # representative-row subquery) so the same filters can be replayed there.
    filter_specs: list[tuple[str, list]] = []

    if atm_id:
        filter_specs.append(("{a}atm_id = %s", [atm_id]))
    if severity:
        filter_specs.append(("{a}severity = %s", [severity.upper()]))
    if is_active is not None:
        filter_specs.append(("{a}is_active = %s", [is_active]))
    if anomaly_type:
        filter_specs.append(("{a}anomaly_type = %s", [anomaly_type.upper()]))
    if from_date is not None and to_date is not None and from_date > to_date:
        raise HTTPException(status_code=422, detail="from_date must be <= to_date")
    if from_date:
        filter_specs.append(("{a}detected_at >= %s", [from_date]))
    if to_date:
        filter_specs.append(("{a}detected_at <= %s", [to_date]))
    if detection_source:
        source_normalized = detection_source.upper()
        if source_normalized == "CLASSIFIER":
            source_normalized = "ML_ENSEMBLE"
        elif source_normalized in ("SIGNAL_CORRELATOR", "SIGNALCORRELATOR"):
            source_normalized = "HEURISTIC"

        if source_normalized == "ML_ENSEMBLE":
            filter_specs.append(
                (
                    "({a}explanation::jsonb)->>'source' IN (%s, %s)",
                    ["ML_ENSEMBLE", "CLASSIFIER"],
                )
            )
        elif source_normalized == "HEURISTIC":
            filter_specs.append(
                (
                    "({a}explanation::jsonb)->>'source' IN (%s, %s)",
                    ["HEURISTIC", "SIGNAL_CORRELATOR"],
                )
            )
        else:
            filter_specs.append(
                ("({a}explanation::jsonb)->>'source' = %s", [source_normalized])
            )
    if is_starred is not None:
        filter_specs.append(("{a}is_starred = %s", [is_starred]))
    if entity_type:
        if entity_type.lower() == "atm":
            filter_specs.append(("{a}atm_id LIKE %s", ["ATM-GB-%"]))
        elif entity_type.lower() == "server":
            filter_specs.append(("{a}atm_id LIKE %s", ["ATM-SERVER-%"]))

    def _where(alias: str) -> tuple[str, list]:
        clauses = ["1=1"]
        p: list = []
        for tmpl, vals in filter_specs:
            clauses.append(tmpl.format(a=alias))
            p.extend(vals)
        return " AND ".join(clauses), p

    where_sql, params = _where("")
    # Representative-row subqueries must respect the same active filters as
    # the grouped query (API-09); replay _where per subquery alias.
    rep_where = {alias: _where(alias + ".") for alias in ("a2", "a3", "a4", "a5", "a6")}

    if group_by:
        gb = group_by.lower()

        if gb in ("atm", "by_atm", "group_by_atm"):
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT COUNT(*) FROM (SELECT 1 FROM anomalies WHERE {where_sql} GROUP BY atm_id)",
                    params or None,
                )
                countRow = cur.fetchone()
            total = countRow[0] if countRow else 0

            query = f"""
                WITH groups AS (
                    SELECT
                        atm_id,
                        COUNT(*) AS count,
                        MAX(detected_at) AS latest,
                        MAX(CASE UPPER(severity)
                            WHEN 'CRITICAL' THEN 5 WHEN 'MAJOR' THEN 4
                            WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2
                            WHEN 'LOW' THEN 1 ELSE 0
                        END) AS max_severity_rank
                    FROM anomalies
                    WHERE {where_sql}
                    GROUP BY atm_id
                )
                SELECT
                    g.atm_id AS group_id,
                    g.atm_id,
                    g.count,
                    g.latest,
                    (
                        SELECT a2.id FROM anomalies a2
                        WHERE a2.atm_id = g.atm_id AND {rep_where["a2"][0]}
                        ORDER BY CASE UPPER(a2.severity)
                            WHEN 'CRITICAL' THEN 5 WHEN 'MAJOR' THEN 4
                            WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2
                            WHEN 'LOW' THEN 1 ELSE 0
                        END DESC, a2.detected_at DESC
                        LIMIT 1
                    ) AS representative_id
                FROM groups g
                ORDER BY g.latest DESC
                LIMIT %s OFFSET %s
            """
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(query, params + rep_where["a2"][1] + [limit, offset])
                rows = cur.fetchall()
            result = {
                "total": total,
                "limit": limit,
                "offset": offset,
                "data": [dict(r) for r in rows],
            }
            _cache_result(cache_params, result)
            return result
        if gb in ("atm_anomaly", "atm-anomaly", "atm_anom"):
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT COUNT(*) FROM (SELECT 1 FROM anomalies WHERE {where_sql} GROUP BY atm_id, anomaly_type)",
                    params or None,
                )
                countRow = cur.fetchone()
            total = countRow[0] if countRow else 0

            query = f"""
                WITH groups AS (
                    SELECT
                        atm_id,
                        anomaly_type,
                        COUNT(*) AS count,
                        MAX(detected_at) AS latest_detected_at,
                        MAX(CASE UPPER(severity)
                            WHEN 'CRITICAL' THEN 5 WHEN 'MAJOR' THEN 4
                            WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2
                            WHEN 'LOW' THEN 1 ELSE 0
                        END) AS max_severity_rank
                    FROM anomalies
                    WHERE {where_sql}
                    GROUP BY atm_id, anomaly_type
                )
                SELECT
                    (g.atm_id || '__' || g.anomaly_type) AS group_id,
                    g.atm_id,
                    g.anomaly_type,
                    g.count,
                    g.latest_detected_at,
                    (
                        SELECT a2.id FROM anomalies a2
                        WHERE a2.atm_id = g.atm_id AND a2.anomaly_type = g.anomaly_type AND {rep_where["a2"][0]}
                        ORDER BY CASE UPPER(a2.severity)
                            WHEN 'CRITICAL' THEN 5 WHEN 'MAJOR' THEN 4
                            WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2
                            WHEN 'LOW' THEN 1 ELSE 0
                        END DESC, a2.detected_at DESC
                        LIMIT 1
                    ) AS representative_id,
                    (
                        SELECT a3.title FROM anomalies a3
                        WHERE a3.atm_id = g.atm_id AND a3.anomaly_type = g.anomaly_type AND {rep_where["a3"][0]}
                        ORDER BY CASE UPPER(a3.severity)
                            WHEN 'CRITICAL' THEN 5 WHEN 'MAJOR' THEN 4
                            WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2
                            WHEN 'LOW' THEN 1 ELSE 0
                        END DESC, a3.detected_at DESC
                        LIMIT 1
                    ) AS title,
                    (
                        SELECT a4.severity FROM anomalies a4
                        WHERE a4.atm_id = g.atm_id AND a4.anomaly_type = g.anomaly_type AND {rep_where["a4"][0]}
                        ORDER BY CASE UPPER(a4.severity)
                            WHEN 'CRITICAL' THEN 5 WHEN 'MAJOR' THEN 4
                            WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2
                            WHEN 'LOW' THEN 1 ELSE 0
                        END DESC, a4.detected_at DESC
                        LIMIT 1
                    ) AS representative_severity,
                    (
                        SELECT a5.correlation_id FROM anomalies a5
                        WHERE a5.atm_id = g.atm_id AND a5.anomaly_type = g.anomaly_type AND {rep_where["a5"][0]}
                        ORDER BY CASE UPPER(a5.severity)
                            WHEN 'CRITICAL' THEN 5 WHEN 'MAJOR' THEN 4
                            WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2
                            WHEN 'LOW' THEN 1 ELSE 0
                        END DESC, a5.detected_at DESC
                        LIMIT 1
                    ) AS correlation_id,
                    (
                        SELECT a6.is_starred FROM anomalies a6
                        WHERE a6.atm_id = g.atm_id AND a6.anomaly_type = g.anomaly_type AND {rep_where["a6"][0]}
                        ORDER BY CASE UPPER(a6.severity)
                            WHEN 'CRITICAL' THEN 5 WHEN 'MAJOR' THEN 4
                            WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2
                            WHEN 'LOW' THEN 1 ELSE 0
                        END DESC, a6.detected_at DESC
                        LIMIT 1
                    ) AS is_starred
                FROM groups g
                ORDER BY g.latest_detected_at DESC
                LIMIT %s OFFSET %s
            """
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    query,
                    params
                    + rep_where["a2"][1]
                    + rep_where["a3"][1]
                    + rep_where["a4"][1]
                    + rep_where["a5"][1]
                    + rep_where["a6"][1]
                    + [limit, offset],
                )
                rows = cur.fetchall()
            result = {
                "total": total,
                "limit": limit,
                "offset": offset,
                "data": [dict(r) for r in rows],
            }
            _cache_result(cache_params, result)
            return result

        # group_by=title_atm — one row per title + ATM combo
        if gb in ("title_atm", "title-atm", "by_title_atm", "title"):
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT COUNT(*) FROM (SELECT 1 FROM anomalies WHERE {where_sql} GROUP BY title, atm_id)",
                    params or None,
                )
                countRow = cur.fetchone()
            total = countRow[0] if countRow else 0

            query = f"""
                WITH groups AS (
                    SELECT
                        title,
                        atm_id,
                        COUNT(*) AS count,
                        MAX(detected_at) AS latest
                    FROM anomalies
                    WHERE {where_sql}
                    GROUP BY title, atm_id
                )
                SELECT
                    (g.title || '::' || g.atm_id) AS group_id,
                    g.title,
                    g.atm_id,
                    g.count,
                    g.latest,
                    (
                        SELECT a2.id FROM anomalies a2
                        WHERE a2.atm_id = g.atm_id AND a2.title = g.title AND {rep_where["a2"][0]}
                        ORDER BY CASE UPPER(a2.severity)
                            WHEN 'CRITICAL' THEN 5 WHEN 'MAJOR' THEN 4
                            WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2
                            WHEN 'LOW' THEN 1 ELSE 0
                        END DESC, a2.detected_at DESC
                        LIMIT 1
                    ) AS representative_id
                FROM groups g
                ORDER BY g.latest DESC
                LIMIT %s OFFSET %s
            """
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(query, params + rep_where["a2"][1] + [limit, offset])
                rows = cur.fetchall()
            result = {
                "total": total,
                "limit": limit,
                "offset": offset,
                "data": [dict(r) for r in rows],
            }
            _cache_result(cache_params, result)
            return result

    # Default — raw paginated anomalies, no grouping
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT COUNT(*) FROM (SELECT 1 FROM anomalies WHERE {where_sql})",
            params or None,
        )
        countRow = cur.fetchone()
    total = countRow[0] if countRow else 0

    # Build ORDER BY clause based on sort_by parameter
    # Score calculation: operation gravity (A1=7..A7=1, UNKNOWN=0) + severity (CRITICAL=5..LOW=1, aligned with the grouped/sort_by=severity CASEs above) + age bonus
    # Canonical severity order (API-44, matching the grouped queries above):
    # CRITICAL > MAJOR > HIGH > MEDIUM > LOW > WARNING/other.
    if sort_by == "detected_at":
        order_clause = "detected_at DESC"
    elif sort_by == "severity":
        order_clause = """CASE UPPER(severity)
            WHEN 'CRITICAL' THEN 5 WHEN 'MAJOR' THEN 4
            WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2
            WHEN 'LOW' THEN 1 ELSE 0
        END DESC, detected_at DESC"""
    else:  # sort_by == "score" (default)
        # Score = operation_gravity + severity_rank + age_score
        # Age score: >48h=3, >24h=2, >6h=1, else=0
        order_clause = """(
            CASE anomaly_type
                WHEN 'A1' THEN 7 WHEN 'A4' THEN 6 WHEN 'A3' THEN 5
                WHEN 'A2' THEN 4 WHEN 'A6' THEN 3 WHEN 'A5' THEN 2
                WHEN 'A7' THEN 1 ELSE 0
            END +
            CASE UPPER(severity)
                WHEN 'CRITICAL' THEN 5 WHEN 'MAJOR' THEN 4
                WHEN 'HIGH' THEN 3 WHEN 'MEDIUM' THEN 2
                WHEN 'LOW' THEN 1 ELSE 0
            END +
            CASE
                WHEN detected_at < NOW() - INTERVAL '48 hours' THEN 3
                WHEN detected_at < NOW() - INTERVAL '24 hours' THEN 2
                WHEN detected_at < NOW() - INTERVAL '6 hours' THEN 1
                ELSE 0
            END
        ) DESC, detected_at DESC"""

    if limit is not None:
        query = f"SELECT * FROM anomalies WHERE {where_sql} ORDER BY {order_clause} LIMIT %s OFFSET %s"
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(query, params + [limit, offset])
            rows = cur.fetchall()
    else:
        query = f"SELECT * FROM anomalies WHERE {where_sql} ORDER BY {order_clause} OFFSET %s"
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(query, params + [offset])
            rows = cur.fetchall()
    result = {
        "total": total,
        "limit": limit,
        "offset": offset,
        "data": [dict(r) for r in rows],
    }
    _cache_result(cache_params, result)
    return result


@router.get("/{anomalyId}")
def getAnomaly(
    anomalyId: int,
    currentUser: dict = Depends(get_current_user),
    conn=Depends(get_db_connection),
):
    """Return one anomaly by id.

    The detail page must be able to resolve the exact record an operator
    clicked; selecting the first row of a type is ambiguous when several ATMs
    share that type.
    """
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT * FROM anomalies WHERE id = %s", (anomalyId,))
        row = cur.fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Anomaly not found")
    return dict(row)


@router.patch("/{anomalyId}/resolve")
def resolveAnomaly(
    anomalyId: int,
    currentUser: dict = Depends(get_current_user),
    conn=Depends(get_db_connection),
):
    """Marks an anomaly as resolved (is_active = 0). Idempotent: resolving
    an already-resolved anomaly leaves it resolved."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT id, is_active FROM anomalies WHERE id = %s", (anomalyId,))
        row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Anomaly not found")

    with conn.cursor() as cur:
        cur.execute("UPDATE anomalies SET is_active = 0 WHERE id = %s", (anomalyId,))
    conn.commit()
    _invalidate_anomaly_cache()
    logger.info(f"Anomaly {anomalyId} resolved (is_active=0) by '{currentUser['sub']}'")
    return {
        "id": anomalyId,
        "is_active": 0,
        "message": "Anomaly resolved",
    }


@router.patch("/{anomalyId}/activate")
def activateAnomaly(
    anomalyId: int,
    currentUser: dict = Depends(get_current_user),
    conn=Depends(get_db_connection),
):
    """Re-opens a resolved anomaly (is_active = 1). Idempotent counterpart
    to /resolve, used when an operator un-completes an anomaly."""
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT id, is_active FROM anomalies WHERE id = %s", (anomalyId,))
        row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Anomaly not found")

    with conn.cursor() as cur:
        cur.execute("UPDATE anomalies SET is_active = 1 WHERE id = %s", (anomalyId,))
    conn.commit()
    _invalidate_anomaly_cache()
    logger.info(
        f"Anomaly {anomalyId} re-activated (is_active=1) by '{currentUser['sub']}'"
    )
    return {
        "id": anomalyId,
        "is_active": 1,
        "message": "Anomaly re-activated",
    }


@router.patch("/{anomalyId}/star")
def toggleStar(
    anomalyId: int,
    currentUser: dict = Depends(get_current_user),
    conn=Depends(get_db_connection),
):
    """Toggles the starred state of an anomaly.
    Any logged-in user can star — no admin required.
    """
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT id, is_starred FROM anomalies WHERE id = %s", (anomalyId,))
        row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Anomaly not found")
    newStarred = 0 if row["is_starred"] else 1
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE anomalies SET is_starred = %s WHERE id = %s",
            (newStarred, anomalyId),
        )
    conn.commit()
    _invalidate_anomaly_cache()
    logger.info(f"Anomaly {anomalyId} starred={newStarred} by '{currentUser['sub']}'")
    return {"id": anomalyId, "is_starred": newStarred}


@router.patch("/{anomalyId}/feedback")
def setFeedback(
    anomalyId: int,
    body: FeedbackRequest,
    currentUser: dict = Depends(get_current_user),
    conn=Depends(get_db_connection),
):
    """Record feedback (LIKE=confirm, DISLIKE=false positive) on an anomaly.

    Each user holds at most one current rating per anomaly: submitting
    the opposite rating deletes the prior row (API-31). The stored
    ``feedback_rating``/``false_positive_count`` are then recomputed from
    the per-user ``anomaly_feedback`` rows — LIKE only when LIKEs are at
    least DISLIKEs, otherwise DISLIKE — instead of last-writer-wins.
    """
    rating = body.rating.upper()
    if rating not in ("LIKE", "DISLIKE"):
        raise HTTPException(status_code=400, detail="Rating must be LIKE or DISLIKE")

    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(
            "SELECT id, anomaly_type, atm_id, false_positive_count FROM anomalies WHERE id = %s",
            (anomalyId,),
        )
        row = cur.fetchone()

        cur.execute("SELECT id FROM users WHERE username = %s", (currentUser["sub"],))
        user_row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Anomaly not found")
    if not user_row:
        raise HTTPException(status_code=403, detail="Authenticated user not found")

    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        # One current rating per user: drop the opposite-type row first.
        cur.execute(
            """
            DELETE FROM anomaly_feedback
            WHERE user_id = %s AND anomaly_id = %s AND feedback_type <> %s
            """,
            (user_row["id"], anomalyId, rating),
        )
        cur.execute(
            """
            INSERT INTO anomaly_feedback (user_id, anomaly_id, feedback_type)
            VALUES (%s, %s, %s)
            ON CONFLICT (user_id, anomaly_id, feedback_type) DO NOTHING
            """,
            (user_row["id"], anomalyId, rating),
        )
        new_feedback = cur.rowcount == 1
        # Recompute the stored aggregates from per-user rows (API-31).
        cur.execute(
            """
            SELECT
                COUNT(*) FILTER (WHERE feedback_type = 'LIKE') AS likes,
                COUNT(*) FILTER (WHERE feedback_type = 'DISLIKE') AS dislikes
            FROM anomaly_feedback
            WHERE anomaly_id = %s
            """,
            (anomalyId,),
        )
        agg = cur.fetchone()
        likes = agg["likes"] or 0
        fp_count = agg["dislikes"] or 0
        stored_rating = "LIKE" if likes >= fp_count and likes > 0 else "DISLIKE"
        cur.execute(
            """
            UPDATE anomalies
            SET feedback_rating = %s,
                false_positive_count = %s
            WHERE id = %s
            RETURNING false_positive_count
            """,
            (stored_rating, fp_count, anomalyId),
        )
        fp_count = cur.fetchone()["false_positive_count"]
    conn.commit()
    _invalidate_anomaly_cache()

    if rating == "DISLIKE":
        logger.info(
            "False positive reported for anomaly %s (type=%s, atm=%s, user=%s). %s",
            anomalyId,
            row["anomaly_type"],
            row["atm_id"],
            currentUser["sub"],
            f"FP count incremented to {fp_count}"
            if new_feedback
            else "Duplicate feedback ignored (already recorded)",
        )

    return {
        "id": anomalyId,
        "feedback_rating": rating,
        "false_positive_count": fp_count,
    }
