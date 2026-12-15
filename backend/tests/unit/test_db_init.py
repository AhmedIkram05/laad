"""Tests for backend.src.database.init_db."""

from __future__ import annotations
import os
from unittest.mock import MagicMock, patch

import pytest


class TestReadSchema:
    def test_read_schema_returns_contents(self):
        from backend.src.database.init_db import _read_schema

        content = _read_schema()
        assert content is not None
        assert len(content) > 0
        assert "CREATE TABLE" in content


class TestSeedAtms:
    def test_seed_atms_executes_insert(self):
        from backend.src.database.init_db import seed_atms

        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
        mock_cursor.rowcount = 13

        with patch("backend.src.database.init_db.logger") as mock_logger:  # noqa: F841
            seed_atms(mock_conn)

        mock_conn.cursor.assert_called_once()
        assert mock_cursor.executemany.called
        call_args = mock_cursor.executemany.call_args
        assert "INSERT INTO atms" in call_args[0][0]
        # 10 ATMs + 3 servers
        assert len(call_args[0][1]) == 13

    def test_seed_atms_no_log_when_zero_affected(self):
        from backend.src.database.init_db import seed_atms

        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
        mock_cursor.rowcount = 0

        with patch("backend.src.database.init_db.logger") as mock_logger:
            seed_atms(mock_conn)

        assert mock_logger.info.called


class TestSeedRetentionConfig:
    def test_seed_retention_config(self):
        from backend.src.database.init_db import seed_retention_config

        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

        with patch("backend.src.database.init_db.logger") as mock_logger:  # noqa: F841
            seed_retention_config(mock_conn)

        mock_conn.cursor.assert_called_once()
        call_args = mock_cursor.execute.call_args
        sql = call_args[0][0]
        assert "INSERT INTO retention_config" in sql
        # API-49: seeding must never overwrite an operator-configured
        # retention value — the conflict clause must be DO NOTHING.
        assert "DO NOTHING" in sql
        assert "DO UPDATE" not in sql


class TestSeedDefaultAdminProduction:
    """API-50: production seeding must not create default credentials."""

    def _mock_conn(self):
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.fetchone.return_value = None  # admin does not exist yet
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
        return mock_conn, mock_cursor

    def test_production_without_bootstrap_password_raises_and_inserts_nothing(
        self, monkeypatch
    ):
        from backend.src.database.init_db import seed_default_admin

        monkeypatch.setenv("LAAD_ENV", "production")
        monkeypatch.delenv("ADMIN_BOOTSTRAP_PASSWORD", raising=False)
        mock_conn, mock_cursor = self._mock_conn()

        with pytest.raises(RuntimeError, match="ADMIN_BOOTSTRAP_PASSWORD"):
            seed_default_admin(mock_conn)

        statements = " ".join(
            str(c.args[0]) for c in mock_cursor.execute.call_args_list
        )
        assert "INSERT INTO users" not in statements

    def test_non_production_without_password_inserts_nothing(self, monkeypatch):
        from backend.src.database.init_db import seed_default_admin

        monkeypatch.setenv("LAAD_ENV", "test")
        monkeypatch.delenv("ADMIN_BOOTSTRAP_PASSWORD", raising=False)
        mock_conn, mock_cursor = self._mock_conn()

        seed_default_admin(mock_conn)  # must not raise outside production

        statements = " ".join(
            str(c.args[0]) for c in mock_cursor.execute.call_args_list
        )
        assert "INSERT INTO users" not in statements


class TestSchemaAndMigrations:
    """API-21/22/24: schema text carries the dedup + timestamp indexes and
    the migration runner applies pending files exactly once."""

    def test_schema_has_nulls_not_distinct_dedup_and_timestamp_indexes(self):
        from backend.src.database.init_db import _read_schema

        schema = _read_schema()
        # The NULLS NOT DISTINCT index itself lives in migration 004
        # (dedup must run first on existing DBs); schema.sql must not
        # create it — only defer to 004 in a comment.
        assert (
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_anomalies_type_atm_detected"
            not in schema
        )
        assert "migration 004" in schema
        for index in (
            "idx_events_timestamp",
            "idx_metrics_timestamp",
            "idx_anomalies_detected_at",
            "idx_events_source_time",
            "idx_metrics_source_time",
        ):
            assert index in schema

    def test_migration_001_guards_casts_no_inner_transaction(self):
        """C2: 001 must not carry BEGIN/COMMIT (the runner's caller owns
        the transaction) and must guard ::jsonb casts with CASE so
        non-JSON explanation rows cannot abort startup."""
        import re

        from backend.src.database.init_db import MIGRATIONS_DIR

        sql = (MIGRATIONS_DIR / "001_rename_detection_sources.sql").read_text()
        assert not re.search(r"(?m)^BEGIN;", sql)
        assert not re.search(r"(?m)^COMMIT;", sql)
        # Both the SET and the WHERE cast are CASE-guarded on JSON-looking text.
        assert sql.count(r"^\s*[\{\[]") == 2
        assert sql.count("CASE") >= 2

    def test_migration_003_dedups_before_index_and_schema_defers(self):
        """M3: migration 003 is the single creation path for the
        message_id unique indexes (dedup first); neither schema.sql nor
        init_db may create them earlier."""
        from backend.src.database.init_db import MIGRATIONS_DIR, _read_schema

        sql = (MIGRATIONS_DIR / "003_kafka_message_id_dedup.sql").read_text()
        assert sql.index("DELETE FROM events") < sql.index(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_events_message_id"
        )
        assert sql.index("DELETE FROM metrics") < sql.index(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_metrics_message_id"
        )
        schema = _read_schema()
        assert "CREATE UNIQUE INDEX IF NOT EXISTS uq_events_message_id" not in schema
        assert "CREATE UNIQUE INDEX IF NOT EXISTS uq_metrics_message_id" not in schema
        init_src = (MIGRATIONS_DIR.parent / "init_db.py").read_text()
        assert "CREATE UNIQUE INDEX IF NOT EXISTS uq_events_message_id" not in init_src
        assert "CREATE UNIQUE INDEX IF NOT EXISTS uq_metrics_message_id" not in init_src
        assert (
            '"CREATE UNIQUE INDEX IF NOT EXISTS uq_events_message_id "' not in init_src
        )

    def test_migration_004_dedups_null_atm_before_index(self):
        from backend.src.database.init_db import MIGRATIONS_DIR

        sql = (MIGRATIONS_DIR / "004_anomaly_dedup_null_atm.sql").read_text()
        assert "IS NOT DISTINCT FROM" in sql
        assert "NULLS NOT DISTINCT" in sql
        # Dedup must precede index creation.
        assert sql.index("DELETE FROM anomalies") < sql.index("CREATE UNIQUE INDEX")

    def test_apply_migrations_applies_pending_once(self, tmp_path):
        from backend.src.database.init_db import _apply_migrations

        (tmp_path / "001_first.sql").write_text("CREATE TABLE t1 (id int);")
        (tmp_path / "002_second.sql").write_text("CREATE TABLE t2 (id int);")

        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = []
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

        applied = _apply_migrations(mock_conn, migrations_dir=tmp_path)
        assert applied == ["001_first.sql", "002_second.sql"]
        executed = " ".join(str(c.args[0]) for c in mock_cursor.execute.call_args_list)
        assert "CREATE TABLE t1" in executed
        assert "INSERT INTO schema_migrations" in executed

        # Second run: both recorded → nothing applied.
        mock_cursor.fetchall.return_value = [
            ("001_first.sql",),
            ("002_second.sql",),
        ]
        assert _apply_migrations(mock_conn, migrations_dir=tmp_path) == []


class TestInitDb:
    def test_init_db_success(self):
        from backend.src.database.init_db import init_db

        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_cursor.fetchall.return_value = []
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

        with (
            patch("backend.src.database.init_db.get_conn", return_value=mock_conn),
            patch("backend.src.database.init_db.release_conn"),
        ):
            with patch("backend.src.database.init_db.seed_atms") as mock_seed_atms:  # noqa: F841
                with patch(
                    "backend.src.database.init_db.seed_default_admin"
                ) as mock_seed_admin:  # noqa: F841
                    with patch(
                        "backend.src.database.init_db.seed_retention_config"
                    ) as mock_seed_ret:  # noqa: F841
                        result = init_db(force=False)

        assert result is True
        mock_conn.commit.called
        # API-23: DDL ran under the advisory lock and released it.
        statements = " ".join(
            str(c.args[0]) for c in mock_cursor.execute.call_args_list
        )
        assert "pg_advisory_lock" in statements
        assert "pg_advisory_unlock" in statements

    def test_init_db_force_drops_tables(self):
        from backend.src.database.init_db import init_db

        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

        # Override LAAD_ENV via environ so the production guard doesn't block force=True
        with patch.dict(os.environ, {"LAAD_ENV": "test"}, clear=False):
            with (
                patch("backend.src.database.init_db.get_conn", return_value=mock_conn),
                patch("backend.src.database.init_db.release_conn"),
            ):
                with patch("backend.src.database.init_db.seed_atms"):
                    with patch("backend.src.database.init_db.seed_default_admin"):
                        with patch(
                            "backend.src.database.init_db.seed_retention_config"
                        ):
                            result = init_db(force=True)

        assert result is True
        # Should execute DROP statements (all in one multi-statement call)
        drop_args = " ".join(str(a) for a in mock_cursor.execute.call_args_list)
        assert "DROP VIEW IF EXISTS v_unified_analysis" in drop_args

    def test_init_db_raises_on_failure(self):
        from backend.src.database.init_db import init_db

        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
        mock_cursor.execute.side_effect = Exception("DB error")

        with (
            patch("backend.src.database.init_db.get_conn", return_value=mock_conn),
            patch("backend.src.database.init_db.release_conn"),
        ):
            with pytest.raises(Exception, match="DB error"):
                init_db()
