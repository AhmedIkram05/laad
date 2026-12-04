import math
from datetime import datetime, timedelta, timezone

import backend.src.analytics.analytics_router as analytics_router
from backend.src.analytics.analytics_router import (
    ALL_TIME_START,
    MAX_TIMELINE_BUCKETS,
    _resolve_timeline_window,
)


class _RecordingCursor:
    def __init__(self, calls):
        self.calls = calls

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, query, params):
        self.calls.append((query, params))

    def fetchall(self):
        return []


class _FakeConnection:
    def __init__(self, calls):
        self.calls = calls

    def cursor(self, cursor_factory=None):
        return _RecordingCursor(self.calls)


def _bucket_count(span_seconds: float, bucket_seconds: int) -> int:
    # The SQL interval is inclusive of both ends.
    return math.ceil(span_seconds / bucket_seconds) + 1


class TestResolveTimelineWindow:
    def test_short_window_keeps_requested_bucket(self):
        before = datetime.now(timezone.utc)
        cutoff, bucket_seconds, bucket_minutes = _resolve_timeline_window(24, 60)
        after = datetime.now(timezone.utc)

        assert bucket_seconds == 3600
        assert bucket_minutes == 60
        assert before - timedelta(hours=24) <= cutoff <= after - timedelta(hours=24)
        assert _bucket_count(24 * 3600, bucket_seconds) == 25

    def test_one_hour_minimum_bucket_is_preserved(self):
        _, bucket_seconds, bucket_minutes = _resolve_timeline_window(1, 5)
        assert bucket_minutes == 5
        assert bucket_seconds == 300

    def test_seven_day_fine_bucket_is_coarsened(self):
        _, bucket_seconds, bucket_minutes = _resolve_timeline_window(168, 5)

        assert bucket_minutes > 5
        assert _bucket_count(168 * 3600, bucket_seconds) <= MAX_TIMELINE_BUCKETS

    def test_all_time_is_coarsened_and_bounded(self):
        cutoff, bucket_seconds, bucket_minutes = _resolve_timeline_window(0, 1440)
        span_seconds = (datetime.now(timezone.utc) - cutoff).total_seconds()

        assert cutoff == ALL_TIME_START
        assert bucket_minutes >= 1440
        assert _bucket_count(span_seconds, bucket_seconds) <= MAX_TIMELINE_BUCKETS


class TestTimelineEndpointsUseEffectiveBucket:
    def test_events_and_metrics_apply_coarsened_bucket(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            analytics_router, "get_conn", lambda: _FakeConnection(calls)
        )
        monkeypatch.setattr(analytics_router, "release_conn", lambda conn: None)

        events = analytics_router.get_events_timeline(
            current_user={"sub": "admin", "role": "admin"},
            hours=0,
            bucket_minutes=1440,
            sources=None,
        )
        metrics = analytics_router.get_metrics_timeline(
            current_user={"sub": "admin", "role": "admin"},
            hours=0,
            bucket_minutes=1440,
            sources=None,
        )

        effective_minutes = events["parameters"]["bucket_minutes"]
        assert effective_minutes >= 1440
        assert metrics["parameters"]["bucket_minutes"] == effective_minutes
        for event_params, anomaly_params in (
            (calls[0][1], calls[1][1]),
            (calls[2][1], calls[3][1]),
        ):
            assert event_params[0] == effective_minutes * 60
            assert anomaly_params[0] == effective_minutes * 60
        assert all("SELECT DISTINCT" in calls[i][0] for i in (1, 3))
