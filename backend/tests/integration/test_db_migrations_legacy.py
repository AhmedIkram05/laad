"""Unhappy legacy DB: startup migrations must survive and converge (M4).

Seeds the shapes that used to abort init_db on existing databases —
duplicate message_ids, duplicate NULL-atm anomalies, and a non-JSON
``explanation`` (migration 001's unguarded ``::jsonb`` casts) — then
re-runs the pending migrations and asserts dedup + indexes.

Everything runs in one transaction that is rolled back in ``finally``:
PostgreSQL DDL is transactional, so the dropped indexes and deleted
schema_migrations rows are restored and the shared CI test DB is left
exactly as found.
"""

from __future__ import annotations

from datetime import datetime, timezone

from backend.src.database.connection import get_conn, release_conn
from backend.src.database.init_db import _apply_migrations

_TS = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
_TS2 = datetime(2026, 1, 2, 12, 0, 0, tzinfo=timezone.utc)


def test_legacy_duplicates_and_non_json_survive_migrations():
    conn = get_conn()
    try:
        conn.rollback()  # clean transaction state on the pooled connection
        with conn.cursor() as cur:
            # Legacy shape: no dedup indexes yet, migrations not recorded.
            cur.execute("DROP INDEX IF EXISTS uq_events_message_id")
            cur.execute("DROP INDEX IF EXISTS uq_metrics_message_id")
            cur.execute("DROP INDEX IF EXISTS uq_anomalies_type_atm_detected")
            cur.execute(
                "ALTER TABLE anomalies "
                "DROP CONSTRAINT IF EXISTS uq_anomalies_type_atm_detected"
            )
            cur.execute(
                "ALTER TABLE anomalies DROP CONSTRAINT IF EXISTS "
                "anomalies_anomaly_type_atm_id_detected_at_key"
            )
            cur.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                " version TEXT PRIMARY KEY,"
                " applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW())"
            )
            cur.execute("DELETE FROM schema_migrations")

            # Duplicate message_ids (nullable column exists, no index yet).
            for _ in range(2):
                cur.execute(
                    "INSERT INTO events (timestamp, source, message_id) "
                    "VALUES (%s, 'LEGACY', 'legacy-dup-m1')",
                    (_TS,),
                )
            for _ in range(2):
                cur.execute(
                    "INSERT INTO metrics (timestamp, source, entity_id,"
                    " metric_name, metric_value, message_id) VALUES"
                    " (%s, 'LEGACY', 'ATM-GB-0001', 'cpu', 1.0, 'legacy-dup-m2')",
                    (_TS,),
                )

            # Duplicate NULL-atm anomalies: lowest id (plain-text, non-JSON
            # explanation) is kept; the JSON dup is removed after 001 rename.
            cur.execute(
                "INSERT INTO anomalies (detected_at, anomaly_type, atm_id,"
                " severity, title, explanation) VALUES"
                " (%s, 'A1', NULL, 'HIGH', 'LEGACY-DUP-A',"
                " 'legacy prose explanation, not json')",
                (_TS,),
            )
            cur.execute(
                "INSERT INTO anomalies (detected_at, anomaly_type, atm_id,"
                " severity, title, explanation) VALUES"
                " (%s, 'A1', NULL, 'HIGH', 'LEGACY-DUP-B',"
                ' \'{"source": "SIGNAL_CORRELATOR"}\')',
                (_TS,),
            )
            # Distinct row whose JSON source must be renamed by 001.
            cur.execute(
                "INSERT INTO anomalies (detected_at, anomaly_type, atm_id,"
                " severity, title, explanation) VALUES"
                " (%s, 'A2', NULL, 'LOW', 'LEGACY-CLASSIFIER',"
                ' \'{"source": "CLASSIFIER"}\')',
                (_TS2,),
            )

        applied = _apply_migrations(conn)
        assert {
            "001_rename_detection_sources.sql",
            "002_anomaly_feedback_and_dedup.sql",
            "003_kafka_message_id_dedup.sql",
            "004_anomaly_dedup_null_atm.sql",
            "005_timestamp_indexes.sql",
        } <= set(applied)

        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM events WHERE message_id = 'legacy-dup-m1'"
            )
            assert cur.fetchone()[0] == 1
            cur.execute(
                "SELECT COUNT(*) FROM metrics WHERE message_id = 'legacy-dup-m2'"
            )
            assert cur.fetchone()[0] == 1

            cur.execute(
                "SELECT title, explanation FROM anomalies "
                "WHERE title IN ('LEGACY-DUP-A', 'LEGACY-DUP-B', 'LEGACY-CLASSIFIER')"
            )
            rows = {title: expl for title, expl in cur.fetchall()}
            assert set(rows) == {"LEGACY-DUP-A", "LEGACY-CLASSIFIER"}
            # Non-JSON explanation survived 001 untouched.
            assert rows["LEGACY-DUP-A"] == "legacy prose explanation, not json"
            # JSON source renamed CLASSIFIER -> ML_ENSEMBLE.
            assert "ML_ENSEMBLE" in rows["LEGACY-CLASSIFIER"]
            assert "CLASSIFIER" not in rows["LEGACY-CLASSIFIER"]

            cur.execute(
                "SELECT indexname FROM pg_indexes "
                "WHERE tablename IN ('events', 'metrics', 'anomalies')"
            )
            indexes = {r[0] for r in cur.fetchall()}
            assert {
                "uq_events_message_id",
                "uq_metrics_message_id",
                "uq_anomalies_type_atm_detected",
            } <= indexes
    finally:
        conn.rollback()
        release_conn(conn)
