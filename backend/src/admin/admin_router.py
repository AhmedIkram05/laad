"""Admin router — retention config, manual cleanup trigger, and ML retraining."""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, Query
from pydantic import BaseModel
import psycopg2

from backend.src.auth.auth_router import (
    get_db_connection,
    require_admin,
    validate_password,
    validate_username,
)
from backend.src.admin.cleanup import (
    CleanupInProgress,
    batched_delete_all,
    run_wipe,
    run_cleanup,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"])

ALLOWED_RETENTION_DAYS = [1, 7, 30, 60, 90, 365]

# Serialises background retraining runs within this process. The Kafka
# consumer loads artifacts on its own schedule — train.py's atomic
# os.replace writes are the cross-process guarantee against torn reads.
_training_lock = threading.Lock()


class RetentionUpdateRequest(BaseModel):
    days: int


class AdminCreateUserRequest(BaseModel):
    username: str
    password: str
    confirm_password: str
    role: str = "user"


@router.get("/retention", dependencies=[Depends(require_admin)])
def get_retention(conn=Depends(get_db_connection)):
    """Returns the current retention period."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT retention_days, updated_at FROM retention_config WHERE id = 1"
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=500, detail="Retention config not found")
        return {"retention_days": row[0], "updated_at": row[1]}


@router.put("/retention", dependencies=[Depends(require_admin)])
def update_retention(request: RetentionUpdateRequest, conn=Depends(get_db_connection)):
    """Admin only. Updates the data retention period.
    Allowed values: 1, 7, 30, 60, 90, 365 days.
    """
    if request.days not in ALLOWED_RETENTION_DAYS:
        raise HTTPException(
            status_code=400, detail=f"Allowed values: {ALLOWED_RETENTION_DAYS}"
        )
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO retention_config (id, retention_days, updated_at)
            VALUES (1, %s, %s)
            ON CONFLICT (id) DO UPDATE
            SET retention_days = EXCLUDED.retention_days,
                updated_at = EXCLUDED.updated_at
            """,
            (request.days, datetime.now(timezone.utc)),
        )
    conn.commit()
    logger.info(f"Retention period updated to {request.days} days")
    return {"retention_days": request.days, "message": "Retention period updated"}


@router.get("/ingestion-errors", dependencies=[Depends(require_admin)])
def get_ingestion_errors(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    conn=Depends(get_db_connection),
):
    """Admin only. Returns ingestion error records for review."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, timestamp, source, error_detail, raw_input FROM ingestion_errors ORDER BY timestamp DESC LIMIT %s OFFSET %s",
            (limit, offset),
        )
        rows = cur.fetchall()
        cur.execute("SELECT COUNT(*) FROM ingestion_errors")
        total = cur.fetchone()[0]
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "data": [
            {
                "id": r[0],
                "timestamp": r[1],
                "source": r[2],
                "error_detail": r[3],
                "raw_input": r[4],
            }
            for r in rows
        ],
    }


@router.delete("/ingestion-errors", dependencies=[Depends(require_admin)])
def clear_ingestion_errors(conn=Depends(get_db_connection)):
    """Admin only. Deletes all ingestion error records in batches (API-47),
    committing between batches so writers are not blocked by one long
    transaction on a large table."""
    deleted = batched_delete_all(conn, "ingestion_errors")
    return {"deleted": deleted}


@router.post("/cleanup/wipe", dependencies=[Depends(require_admin)])
def trigger_wipe():
    """Admin only. Permanently deletes all rows from cleanup tables
    (including active anomalies). No VACUUM is run; autovacuum/DBA
    maintenance reclaims space. Returns 409 if a cleanup is running.

    This is a destructive operation. Only admin access is allowed.
    """
    try:
        return run_wipe()
    except CleanupInProgress as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/cleanup/run", dependencies=[Depends(require_admin)])
def trigger_cleanup():
    """Admin only. Runs retention-based cleanup, deleting records older than the configured retention period. Returns 409 if a cleanup is running."""
    try:
        return run_cleanup()
    except CleanupInProgress as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/users", dependencies=[Depends(require_admin)], status_code=201)
def admin_create_user(
    request: AdminCreateUserRequest,
    conn=Depends(get_db_connection),
    current_user: dict = Depends(require_admin),
):
    """Admin-only endpoint to create persistent users (role may be 'admin' or 'user')."""
    # Ensure password confirmation matches
    if request.password != request.confirm_password:
        raise HTTPException(status_code=400, detail="passwords do not match")
    validate_username(request.username)
    validate_password(request.password)
    if request.role not in ("admin", "user"):
        raise HTTPException(status_code=400, detail="Role must be 'admin' or 'user'")

    try:
        import bcrypt

        password_hash = bcrypt.hashpw(
            request.password.encode(), bcrypt.gensalt()
        ).decode()
    except Exception:
        raise HTTPException(status_code=500, detail="bcrypt unavailable")

    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, role) VALUES (%s, %s, %s) RETURNING id",
                (request.username, password_hash, request.role),
            )
            user_id = cur.fetchone()[0]
        conn.commit()
    except psycopg2.IntegrityError:
        conn.rollback()
        raise HTTPException(status_code=409, detail="username already exists")
    logger.info(
        f"Admin '{current_user.get('sub')}' created user '{request.username}' role={request.role}"
    )
    return {"id": user_id, "username": request.username, "role": request.role}


class TrainingResponse(BaseModel):
    status: str
    message: str
    windows_loaded: int | None = None


@router.post(
    "/training", dependencies=[Depends(require_admin)], response_model=TrainingResponse
)
def trigger_training(background_tasks: BackgroundTasks):
    """Admin only. Triggers ML model retraining in the background.

    Trains Isolation Forest + XGBoost on the last 60 minutes of data from
    v_unified_analysis, then saves artifacts to ml/artifacts/.

    Returns 409 if a retraining run is already in progress in this process.
    """
    if not _training_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Training already in progress")

    def _run_training():
        try:
            from backend.src.anomaly_detection.ml.train import train as run_train

            run_train()
        except Exception as exc:
            logger.error("Training failed: %s", exc)
        finally:
            _training_lock.release()

    background_tasks.add_task(_run_training)
    return TrainingResponse(
        status="started",
        message="ML training started in background. Check MLflow at http://localhost:5001 when complete.",
    )
