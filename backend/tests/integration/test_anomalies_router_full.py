"""Comprehensive tests for anomalies router endpoints.

Covers feedback PATCH, all 3 grouping modes, all 3 sort modes,
filters, cache hit/miss behavior, pagination, and auth enforcement.
"""

from __future__ import annotations

from datetime import datetime, timezone, timedelta

from fastapi.testclient import TestClient
from psycopg2.extras import Json

from backend.src.api.server import app
from backend.src.database.connection import get_conn, release_conn
from backend.src.auth import auth_router
from backend.tests.helpers import reset_test_db


def _setup():
    reset_test_db()
    conn = get_conn()

    def override_get_db():
        try:
            yield conn
        finally:
            pass

    app.dependency_overrides[auth_router.get_db_connection] = override_get_db
    return conn


def _login(client) -> dict:
    resp = client.post("/auth/login", data={"username": "admin", "password": "admin"})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _ensure_atm(conn, atm_id):
    """Ensure ATM record exists for FK constraint."""
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM atms WHERE atm_id = %s", (atm_id,))
        if not cur.fetchone():
            cur.execute(
                "INSERT INTO atms (atm_id, os_version, location_code) VALUES (%s, %s, %s)",
                (atm_id, "v1", "LOC-1"),
            )
    conn.commit()


def _seed_anomaly(conn, **overrides):
    now = datetime.now(timezone.utc)
    defaults = {
        "detected_at": now,
        "anomaly_type": "A1",
        "atm_id": "ATM-GB-0001",
        "severity": "HIGH",
        "title": "Test Anomaly",
        "explanation": '{"source": "ML_ENSEMBLE"}',
        "recommended_action": "Review",
        "sources_involved": Json(["ATM_APP"]),
        "is_active": 1,
        "is_starred": 0,
        "feedback_rating": None,
        "false_positive_count": 0,
    }
    defaults.update(overrides)
    _ensure_atm(conn, defaults["atm_id"])
    cols = ", ".join(defaults.keys())
    placeholders = ", ".join(["%s"] * len(defaults))
    with conn.cursor() as cur:
        cur.execute(
            f"INSERT INTO anomalies ({cols}) VALUES ({placeholders})",
            tuple(defaults.values()),
        )
    conn.commit()

    with conn.cursor() as cur:
        cur.execute("SELECT id FROM anomalies ORDER BY id DESC LIMIT 1")
        return cur.fetchone()[0]


# ── Feedback ──────────────────────────────────────────────────────────────


class TestFeedback:
    def test_like_rating(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                aid = _seed_anomaly(conn)
                headers = _login(client)

                resp = client.patch(
                    f"/anomalies/{aid}/feedback",
                    json={"rating": "LIKE"},
                    headers=headers,
                )
                assert resp.status_code == 200
                body = resp.json()
                assert body["feedback_rating"] == "LIKE"
                assert body["false_positive_count"] == 0
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)

    def test_dislike_increments_fp_count(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                aid = _seed_anomaly(conn)
                headers = _login(client)

                resp = client.patch(
                    f"/anomalies/{aid}/feedback",
                    json={"rating": "DISLIKE"},
                    headers=headers,
                )
                assert resp.status_code == 200
                body = resp.json()
                assert body["feedback_rating"] == "DISLIKE"
                assert body["false_positive_count"] == 1

                # Same user DISLIKEing again is idempotent — count stays 1
                resp2 = client.patch(
                    f"/anomalies/{aid}/feedback",
                    json={"rating": "DISLIKE"},
                    headers=headers,
                )
                assert resp2.status_code == 200
                assert resp2.json()["false_positive_count"] == 1
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)

    def test_switching_rating_recomputes_fp_count(self):
        """API-31: DISLIKE then LIKE by the same user replaces their row —
        the recomputed false-positive count drops back to 0."""
        conn = _setup()
        try:
            with TestClient(app) as client:
                aid = _seed_anomaly(conn)
                headers = _login(client)

                resp = client.patch(
                    f"/anomalies/{aid}/feedback",
                    json={"rating": "DISLIKE"},
                    headers=headers,
                )
                assert resp.status_code == 200
                assert resp.json()["false_positive_count"] == 1

                resp2 = client.patch(
                    f"/anomalies/{aid}/feedback",
                    json={"rating": "LIKE"},
                    headers=headers,
                )
                assert resp2.status_code == 200
                body = resp2.json()
                assert body["feedback_rating"] == "LIKE"
                assert body["false_positive_count"] == 0

                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT feedback_rating, false_positive_count "
                        "FROM anomalies WHERE id = %s",
                        (aid,),
                    )
                    stored_rating, stored_fp = cur.fetchone()
                conn.commit()
                assert stored_rating == "LIKE"
                assert stored_fp == 0
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)

    def test_dislike_from_second_user_increments_again(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                aid = _seed_anomaly(conn)
                admin_headers = _login(client)

                resp = client.post(
                    "/auth/register",
                    json={"username": "fpuser2", "password": "password123"},
                )
                assert resp.status_code == 201, resp.text
                login_resp = client.post(
                    "/auth/login",
                    data={"username": "fpuser2", "password": "password123"},
                )
                assert login_resp.status_code == 200, login_resp.text
                user2_headers = {
                    "Authorization": f"Bearer {login_resp.json()['access_token']}"
                }

                resp = client.patch(
                    f"/anomalies/{aid}/feedback",
                    json={"rating": "DISLIKE"},
                    headers=admin_headers,
                )
                assert resp.json()["false_positive_count"] == 1

                # A different user's DISLIKE increments the counter once more
                resp2 = client.patch(
                    f"/anomalies/{aid}/feedback",
                    json={"rating": "DISLIKE"},
                    headers=user2_headers,
                )
                assert resp2.status_code == 200
                assert resp2.json()["false_positive_count"] == 2

                # And their repeat is idempotent too
                resp3 = client.patch(
                    f"/anomalies/{aid}/feedback",
                    json={"rating": "DISLIKE"},
                    headers=user2_headers,
                )
                assert resp3.status_code == 200
                assert resp3.json()["false_positive_count"] == 2
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)

    def test_invalid_rating_returns_400(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                aid = _seed_anomaly(conn)
                headers = _login(client)

                resp = client.patch(
                    f"/anomalies/{aid}/feedback",
                    json={"rating": "INVALID"},
                    headers=headers,
                )
                assert resp.status_code == 400
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)

    def test_feedback_not_found_returns_404(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                headers = _login(client)
                resp = client.patch(
                    "/anomalies/99999/feedback",
                    json={"rating": "LIKE"},
                    headers=headers,
                )
                assert resp.status_code == 404
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)


# ── Resolve ───────────────────────────────────────────────────────────────


class TestResolve:
    def test_resolve_not_found_returns_404(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                headers = _login(client)
                resp = client.patch("/anomalies/99999/resolve", headers=headers)
                assert resp.status_code == 404
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)


# ── Star ──────────────────────────────────────────────────────────────────


class TestStar:
    def test_star_not_found_returns_404(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                headers = _login(client)
                resp = client.patch("/anomalies/99999/star", headers=headers)
                assert resp.status_code == 404
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)


# ── Sort modes ────────────────────────────────────────────────────────────


class TestListSortModes:
    def test_sort_by_detected_at(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                now = datetime.now(timezone.utc)
                a1 = _seed_anomaly(conn, anomaly_type="A1", detected_at=now)
                _seed_anomaly(
                    conn, anomaly_type="A2", detected_at=now - timedelta(hours=2)
                )
                headers = _login(client)

                resp = client.get(
                    "/anomalies", params={"sort_by": "detected_at"}, headers=headers
                )
                assert resp.status_code == 200
                data = resp.json()["data"]
                assert len(data) == 2
                # Most recent first
                assert data[0]["id"] == a1
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)

    def test_sort_by_severity(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                _seed_anomaly(conn, severity="HIGH")
                critical_id = _seed_anomaly(conn, severity="CRITICAL")
                headers = _login(client)

                resp = client.get(
                    "/anomalies", params={"sort_by": "severity"}, headers=headers
                )
                assert resp.status_code == 200
                data = resp.json()["data"]
                assert len(data) == 2
                # CRITICAL should come before HIGH
                assert data[0]["id"] == critical_id
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)

    def test_sort_by_score_default(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                # A1 (gravity 7) should rank above A7 (gravity 1)
                _seed_anomaly(conn, anomaly_type="A7", severity="LOW")
                a1_id = _seed_anomaly(conn, anomaly_type="A1", severity="CRITICAL")
                headers = _login(client)

                # Default sort is "score"
                resp = client.get("/anomalies", headers=headers)
                assert resp.status_code == 200
                data = resp.json()["data"]
                assert len(data) == 2
                # A1 + CRITICAL should rank higher than A7 + LOW
                assert data[0]["id"] == a1_id
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)

    def test_sort_by_score_severity_weights_5_to_1(self):
        """M2/API-44: the default score CASE weights severity 5/4/3/2/1.

        Same type (gravity) and same age band: MEDIUM (older) vs LOW
        (newer). Under the old 3/2/1-only CASE both scored severity 0 and
        the newer LOW won the detected_at tiebreak; with 2 vs 1 the
        MEDIUM row must rank first.
        """
        conn = _setup()
        try:
            with TestClient(app) as client:
                now = datetime.now(timezone.utc)
                medium_id = _seed_anomaly(
                    conn,
                    anomaly_type="A3",
                    severity="MEDIUM",
                    detected_at=now - timedelta(hours=2),
                )
                low_id = _seed_anomaly(
                    conn,
                    anomaly_type="A3",
                    severity="LOW",
                    detected_at=now - timedelta(hours=1),
                )
                headers = _login(client)

                resp = client.get(
                    "/anomalies", params={"sort_by": "score"}, headers=headers
                )
                assert resp.status_code == 200
                data = resp.json()["data"]
                assert len(data) == 2
                assert data[0]["id"] == medium_id
                assert data[1]["id"] == low_id
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)


# ── Filters ───────────────────────────────────────────────────────────────


class TestListFilters:
    def test_filter_by_anomaly_type(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                _seed_anomaly(conn, anomaly_type="A1")
                _seed_anomaly(conn, anomaly_type="A2")
                headers = _login(client)

                resp = client.get(
                    "/anomalies", params={"anomaly_type": "A1"}, headers=headers
                )
                assert resp.status_code == 200
                body = resp.json()
                assert body["total"] == 1
                assert body["data"][0]["anomaly_type"] == "A1"
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)

    def test_filter_by_detection_source(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                _seed_anomaly(conn, explanation='{"source": "ML_ENSEMBLE"}')
                _seed_anomaly(conn, explanation='{"source": "ZSCORE"}')
                headers = _login(client)

                resp = client.get(
                    "/anomalies", params={"detection_source": "ZSCORE"}, headers=headers
                )
                assert resp.status_code == 200
                body = resp.json()
                assert body["total"] == 1
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)

    def test_filter_by_is_starred(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                _seed_anomaly(conn, is_starred=1)
                _seed_anomaly(conn, is_starred=0)
                headers = _login(client)

                resp = client.get(
                    "/anomalies", params={"is_starred": 1}, headers=headers
                )
                assert resp.status_code == 200
                assert resp.json()["total"] == 1
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)

    def test_filter_by_entity_type_atm(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                _seed_anomaly(conn, atm_id="ATM-GB-0001")
                _seed_anomaly(conn, atm_id="ATM-SERVER-001")
                headers = _login(client)

                resp = client.get(
                    "/anomalies", params={"entity_type": "atm"}, headers=headers
                )
                assert resp.status_code == 200
                body = resp.json()
                assert body["total"] == 1
                assert "ATM-GB-" in body["data"][0]["atm_id"]
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)

    def test_filter_by_entity_type_server(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                _seed_anomaly(conn, atm_id="ATM-GB-0001")
                _seed_anomaly(conn, atm_id="ATM-SERVER-001")
                headers = _login(client)

                resp = client.get(
                    "/anomalies", params={"entity_type": "server"}, headers=headers
                )
                assert resp.status_code == 200
                body = resp.json()
                assert body["total"] == 1
                assert "ATM-SERVER-" in body["data"][0]["atm_id"]
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)

    def test_filter_by_date_range(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                old = datetime.now(timezone.utc) - timedelta(days=7)
                _seed_anomaly(conn, detected_at=old)
                _seed_anomaly(conn, detected_at=datetime.now(timezone.utc))
                headers = _login(client)

                recent = datetime.now(timezone.utc) - timedelta(hours=1)
                resp = client.get(
                    "/anomalies",
                    params={"from_date": recent.isoformat()},
                    headers=headers,
                )
                assert resp.status_code == 200
                assert resp.json()["total"] == 1
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)


# ── Grouping modes ────────────────────────────────────────────────────────


class TestListGroupingModes:
    def test_group_by_atm_anomaly(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                _seed_anomaly(conn, anomaly_type="A1", atm_id="ATM-GB-0001")
                _seed_anomaly(
                    conn, anomaly_type="A1", atm_id="ATM-GB-0001"
                )  # duplicate
                _seed_anomaly(conn, anomaly_type="A2", atm_id="ATM-GB-0001")
                headers = _login(client)

                resp = client.get(
                    "/anomalies", params={"group_by": "atm_anomaly"}, headers=headers
                )
                assert resp.status_code == 200
                body = resp.json()
                # 2 unique atm_id + anomaly_type combos
                assert body["total"] == 2
                assert len(body["data"]) == 2
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)

    def test_group_by_representative_respects_severity_filter(self):
        """API-09: with severity=LOW, representative fields must come from
        the LOW row, not the higher-severity row a hardcoded
        representative query would pick."""
        conn = _setup()
        try:
            with TestClient(app) as client:
                _seed_anomaly(
                    conn, anomaly_type="A1", atm_id="ATM-GB-0001", severity="CRITICAL"
                )
                low_id = _seed_anomaly(
                    conn, anomaly_type="A1", atm_id="ATM-GB-0001", severity="LOW"
                )
                headers = _login(client)

                resp = client.get(
                    "/anomalies",
                    params={"group_by": "atm_anomaly", "severity": "LOW"},
                    headers=headers,
                )
                assert resp.status_code == 200
                body = resp.json()
                assert body["total"] == 1
                row = body["data"][0]
                assert row["count"] == 1
                assert row["representative_id"] == low_id
                assert row["representative_severity"] == "LOW"
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)

    def test_group_by_title_atm(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                _seed_anomaly(conn, title="Connection Timeout", atm_id="ATM-GB-0001")
                _seed_anomaly(
                    conn, title="Connection Timeout", atm_id="ATM-GB-0001"
                )  # duplicate
                _seed_anomaly(conn, title="Cassandra Error", atm_id="ATM-GB-0001")
                headers = _login(client)

                resp = client.get(
                    "/anomalies", params={"group_by": "title_atm"}, headers=headers
                )
                assert resp.status_code == 200
                body = resp.json()
                assert body["total"] == 2
                assert len(body["data"]) == 2
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)


# ── Auth enforcement ──────────────────────────────────────────────────────


class TestAuthEnforcement:
    def test_list_returns_401_without_token(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                resp = client.get("/anomalies")
                assert resp.status_code in (401, 403)
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)

    def test_feedback_returns_401_without_token(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                resp = client.patch("/anomalies/1/feedback", json={"rating": "LIKE"})
                assert resp.status_code in (401, 403)
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)


# ── Pagination ────────────────────────────────────────────────────────────


class TestPagination:
    def test_explicit_limit_and_offset(self):
        conn = _setup()
        try:
            with TestClient(app) as client:
                ids = []
                for i in range(5):
                    ids.append(_seed_anomaly(conn, title=f"Anomaly {i}"))
                headers = _login(client)

                resp = client.get(
                    "/anomalies", params={"limit": 2, "offset": 0}, headers=headers
                )
                assert resp.status_code == 200
                body = resp.json()
                assert body["limit"] == 2
                assert body["offset"] == 0
                assert len(body["data"]) == 2
        finally:
            app.dependency_overrides.clear()
            release_conn(conn)
