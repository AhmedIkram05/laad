"""Tests for the bounded /analysis/detailed query builder."""

from unittest.mock import patch

from backend.src.analysis import analysis


def test_build_query_applies_filters_and_pagination():
    sql, params = analysis._build_anomaly_query(
        anomaly_type="A1", is_active=1, limit=50, offset=10
    )

    assert "FROM anomalies" in sql
    assert "anomaly_type = %s" in sql
    assert "is_active = %s" in sql
    assert "ORDER BY detected_at DESC LIMIT %s OFFSET %s" in sql
    assert params == ("A1", 1, 50, 10)


def test_build_query_defaults_are_bounded():
    sql, params = analysis._build_anomaly_query()

    assert "WHERE" not in sql
    assert "LIMIT %s OFFSET %s" in sql
    assert params == (100, 0)


def test_main_passes_filters_to_query():
    with patch.object(analysis, "query", return_value=[]) as query:
        assert analysis.main(anomaly_type="A3", is_active=0, limit=25, offset=5) == []

    sql, params = query.call_args.args
    assert "anomaly_type = %s" in sql
    assert "is_active = %s" in sql
    assert params == ("A3", 0, 25, 5)
