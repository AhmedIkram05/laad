"""Integration tests for analytics router endpoints via TestClient.

Complements test_analytics_counters.py (which tests the helper functions with mocks)
by exercising the actual FastAPI endpoints through TestClient.

All analytics endpoints require JWT auth since the unauthenticated-access fix;
tests log in as the seeded admin user.
"""

import pytest
from fastapi.testclient import TestClient

from backend.src.api.server import app


@pytest.fixture(scope="module")
def auth_headers():
    with TestClient(app) as c:
        resp = c.post("/auth/login", data={"username": "admin", "password": "admin"})
        assert resp.status_code == 200, resp.text
        token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


class TestAnalyticsAuthEnforcement:
    """Every analytics endpoint rejects unauthenticated requests."""

    def test_events_requires_auth(self):
        with TestClient(app) as client:
            resp = client.get("/api/analytics/events?hours=24")
        assert resp.status_code == 401

    def test_metrics_requires_auth(self):
        with TestClient(app) as client:
            resp = client.get("/api/analytics/metrics?hours=24")
        assert resp.status_code == 401

    def test_metrics_list_requires_auth(self):
        with TestClient(app) as client:
            resp = client.get("/api/analytics/metrics/list")
        assert resp.status_code == 401

    def test_realtime_requires_auth(self):
        with TestClient(app) as client:
            resp = client.get("/api/analytics/stats/realtime?hours=24")
        assert resp.status_code == 401

    def test_entities_requires_auth(self):
        with TestClient(app) as client:
            resp = client.get("/api/analytics/entities")
        assert resp.status_code == 401


class TestAnalyticsEventsEndpoint:
    """Tests for GET /api/analytics/events."""

    def test_events_returns_time_series(self, auth_headers):
        with TestClient(app) as client:
            resp = client.get("/api/analytics/events?hours=24", headers=auth_headers)

        assert resp.status_code == 200
        data = resp.json()
        assert "time_series" in data
        assert isinstance(data["time_series"], list)
        assert "parameters" in data
        assert data["parameters"]["hours"] == 24

    def test_events_all_time(self, auth_headers):
        """hours=0 returns all-time data with correct parameters."""
        with TestClient(app) as client:
            resp = client.get("/api/analytics/events?hours=0", headers=auth_headers)

        assert resp.status_code == 200
        data = resp.json()
        assert "time_series" in data
        assert data["parameters"]["hours"] == 0
        assert data["parameters"]["bucket_minutes"] >= 1440

    def test_events_all_time_with_sparse_old_data(self, auth_headers):
        """API-52: all-time over a non-empty DB stays bounded (<=1000
        buckets) and still surfaces a years-old event bucket."""
        from datetime import datetime, timezone

        from backend.src.database.connection import get_conn, release_conn

        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO events (timestamp, source, message) "
                    "VALUES (%s, 'ATM_APP', 'api52-sparse-marker')",
                    (datetime(2020, 1, 1, tzinfo=timezone.utc),),
                )
            conn.commit()
            with TestClient(app) as client:
                resp = client.get("/api/analytics/events?hours=0", headers=auth_headers)
            assert resp.status_code == 200
            series = resp.json()["time_series"]
            assert len(series) <= 1000
            assert any(bucket.get("sources", {}).get("ATM_APP") for bucket in series)
        finally:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM events WHERE message = 'api52-sparse-marker'")
            conn.commit()
            release_conn(conn)

    def test_anomaly_marker_bucket_without_events(self, auth_headers):
        """API-30: an anomaly in an hour with no events still appears as
        a marker bucket instead of being silently dropped."""
        from datetime import datetime, timezone

        from backend.src.database.connection import get_conn, release_conn

        conn = get_conn()
        anomaly_id = None
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO anomalies "
                    "(detected_at, anomaly_type, atm_id, severity, title, "
                    " explanation, is_active) "
                    "VALUES (%s, 'A7', NULL, 'HIGH', 'api30 marker', '{}', 1) "
                    "RETURNING id",
                    (datetime.now(timezone.utc),),
                )
                anomaly_id = cur.fetchone()[0]
            conn.commit()
            with TestClient(app) as client:
                resp = client.get(
                    "/api/analytics/events?hours=24", headers=auth_headers
                )
            assert resp.status_code == 200
            markers = [
                marker
                for bucket in resp.json()["time_series"]
                for marker in bucket.get("anomaly_markers", [])
            ]
            assert {"type": "A7", "severity": "HIGH"} in markers
        finally:
            if anomaly_id is not None:
                with conn.cursor() as cur:
                    cur.execute("DELETE FROM anomalies WHERE id = %s", (anomaly_id,))
                conn.commit()
            release_conn(conn)

    def test_events_with_bucket_and_source(self, auth_headers):
        """Custom bucket size and source filter."""
        with TestClient(app) as client:
            resp = client.get(
                "/api/analytics/events",
                params={
                    "hours": 24,
                    "bucket_minutes": 30,
                    "sources": "ATM_APP,HARDWARE",
                },
                headers=auth_headers,
            )

        assert resp.status_code == 200
        data = resp.json()
        assert data["parameters"]["bucket_minutes"] == 30
        assert "ATM_APP" in data["parameters"]["sources"]

    def test_events_invalid_hours_returns_422(self, auth_headers):
        """hours below 0 should be rejected by query validation."""
        with TestClient(app) as client:
            resp = client.get("/api/analytics/events?hours=-1", headers=auth_headers)

        assert resp.status_code == 422


class TestAnalyticsMetricsEndpoint:
    """Tests for GET /api/analytics/metrics and /api/analytics/metrics/list."""

    def test_metrics_list_returns_list(self, auth_headers):
        with TestClient(app) as client:
            resp = client.get("/api/analytics/metrics/list", headers=auth_headers)

        assert resp.status_code == 200
        data = resp.json()
        assert "metrics" in data
        assert isinstance(data["metrics"], list)

    def test_metrics_timeline_returns_ok(self, auth_headers):
        with TestClient(app) as client:
            resp = client.get("/api/analytics/metrics?hours=24", headers=auth_headers)

        assert resp.status_code == 200
        data = resp.json()
        assert "time_series" in data
        assert "parameters" in data
        assert data["parameters"]["hours"] == 24


class TestAnalyticsEntitiesEndpoint:
    """Tests for GET /api/analytics/entities."""

    def test_entities_returns_list(self, auth_headers):
        with TestClient(app) as client:
            resp = client.get("/api/analytics/entities", headers=auth_headers)

        assert resp.status_code == 200
        data = resp.json()
        assert "entities" in data
        assert isinstance(data["entities"], list)


class TestAnalyticsRealtimeEndpoint:
    """Tests for GET /api/analytics/stats/realtime."""

    def test_realtime_stats_returns_structure(self, auth_headers):
        with TestClient(app) as client:
            resp = client.get(
                "/api/analytics/stats/realtime?hours=24", headers=auth_headers
            )

        assert resp.status_code == 200
        data = resp.json()
        assert "events_by_source" in data
        assert "anomaly_types" in data
        assert "unique_atms" in data

    def test_realtime_stats_all_time(self, auth_headers):
        """hours=0 should work and not require Redis."""
        with TestClient(app) as client:
            resp = client.get(
                "/api/analytics/stats/realtime?hours=0", headers=auth_headers
            )

        assert resp.status_code == 200
        data = resp.json()
        assert "events_by_source" in data
        assert "anomaly_types" in data
        assert "unique_atms" in data
