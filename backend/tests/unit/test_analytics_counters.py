"""Tests for Redis analytics counters and HyperLogLog."""

from unittest.mock import MagicMock, patch
from datetime import datetime, timezone, timedelta


class TestAnalyticsCounters:
    """Test cases for Redis-based analytics counters."""

    @patch("backend.src.analytics.analytics_router.get_redis_client")
    def test_increment_event_counter(self, mock_get_client):
        """Test that event counter is incremented."""
        from backend.src.analytics.analytics_router import increment_event_counter

        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        increment_event_counter("ATM_APP", "2026-05-20-14")

        mock_client.incr.assert_called_once()
        mock_client.expire.assert_called_once()

    @patch("backend.src.analytics.analytics_router.get_redis_client")
    def test_increment_event_counter_noop_when_redis_down(self, mock_get_client):
        """Test that counter increment is a no-op when Redis is unavailable."""
        from backend.src.analytics.analytics_router import increment_event_counter

        mock_get_client.return_value = None

        increment_event_counter("ATM_APP", "2026-05-20-14")

    @patch("backend.src.analytics.analytics_router.get_redis_client")
    def test_increment_anomaly_counter(self, mock_get_client):
        """Test that anomaly counter is incremented via sorted set."""
        from backend.src.analytics.analytics_router import increment_anomaly_counter

        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        increment_anomaly_counter("A1", "2026-05-20-14")

        mock_client.zincrby.assert_called_once()
        mock_client.expire.assert_called_once()

    @patch("backend.src.analytics.analytics_router.get_redis_client")
    def test_track_unique_atm(self, mock_get_client):
        """Test that ATM ID is added to HyperLogLog."""
        from backend.src.analytics.analytics_router import track_unique_atm

        mock_client = MagicMock()
        mock_get_client.return_value = mock_client

        track_unique_atm("ATM-GB-0001")

        mock_client.pfadd.assert_called_once_with("stats:unique:atms", "ATM-GB-0001")
        mock_client.expire.assert_called_once()

    @patch("backend.src.analytics.analytics_router.get_redis_client")
    def test_track_unique_atm_noop_when_redis_down(self, mock_get_client):
        """Test that tracking is a no-op when Redis is unavailable."""
        from backend.src.analytics.analytics_router import track_unique_atm

        mock_get_client.return_value = None

        track_unique_atm("ATM-GB-0001")

    @patch("backend.src.analytics.analytics_router.get_redis_client")
    def test_get_unique_atm_count(self, mock_get_client):
        """Test that unique ATM count is retrieved from HyperLogLog."""
        from backend.src.analytics.analytics_router import get_unique_atm_count

        mock_client = MagicMock()
        mock_client.pfcount.return_value = 10
        mock_get_client.return_value = mock_client

        result = get_unique_atm_count()

        assert result == 10
        mock_client.pfcount.assert_called_once_with("stats:unique:atms")

    @patch("backend.src.analytics.analytics_router.get_redis_client")
    def test_get_unique_atm_count_zero_when_redis_down(self, mock_get_client):
        """Test that count returns 0 when Redis is unavailable."""
        from backend.src.analytics.analytics_router import get_unique_atm_count

        mock_get_client.return_value = None

        result = get_unique_atm_count()

        assert result == 0

    @patch("backend.src.analytics.analytics_router.get_redis_client")
    def test_realtime_stats_endpoint(self, mock_get_client):
        """Test that the realtime stats endpoint returns the expected structure."""
        from backend.src.analytics.analytics_router import get_realtime_stats

        mock_client = MagicMock()
        now = datetime.now(timezone.utc)
        current_hour = now.strftime("%Y-%m-%dT%H")
        old_hour = (now - timedelta(hours=48)).strftime("%Y-%m-%dT%H")
        mock_client.scan_iter.side_effect = lambda pattern: {
            "stats:events:*": [
                f"stats:events:ATM_APP:{current_hour}",
                f"stats:events:HARDWARE:{old_hour}",
            ],
            "stats:anomaly:type:*": [
                f"stats:anomaly:type:{current_hour}",
            ],
        }.get(pattern, [])
        mock_client.mget.side_effect = lambda keys: [
            "42" if key.endswith(current_hour) else "10" for key in keys
        ]
        mock_client.pipeline.return_value.execute.return_value = [[("A1", 5.0)]]
        mock_client.pfcount.return_value = 10
        mock_get_client.return_value = mock_client

        result = get_realtime_stats(
            hours=24, current_user={"sub": "admin", "role": "admin"}
        )

        assert "events_by_source" in result
        assert "anomaly_types" in result
        assert "unique_atms" in result
        # Only current_hour events should be included (old_hour filtered out)
        assert result["events_by_source"] == {"ATM_APP": 42}
        assert result["anomaly_types"] == {"A1": 5}

    @patch("backend.src.analytics.analytics_router.get_redis_client")
    def test_realtime_stats_pipelines_anomaly_zranges(self, mock_get_client):
        """API-16: anomaly counters across hour keys are fetched in one pipeline."""
        from backend.src.analytics.analytics_router import get_realtime_stats

        mock_client = MagicMock()
        now = datetime.now(timezone.utc)
        hour1 = now.strftime("%Y-%m-%dT%H")
        hour2 = (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H")
        mock_client.scan_iter.side_effect = lambda pattern: {
            "stats:events:*": [],
            "stats:anomaly:type:*": [
                f"stats:anomaly:type:{hour1}",
                f"stats:anomaly:type:{hour2}",
            ],
        }.get(pattern, [])
        mock_client.pipeline.return_value.execute.return_value = [
            [("A1", 5.0), ("A2", 2.0)],
            [("A1", 3.0)],
        ]
        mock_client.pfcount.return_value = 0
        mock_get_client.return_value = mock_client

        result = get_realtime_stats(
            hours=24, current_user={"sub": "admin", "role": "admin"}
        )

        assert result["anomaly_types"] == {"A1": 8, "A2": 2}
        # Pipeline used exactly once; no per-key zrange round-trips.
        mock_client.pipeline.assert_called_once()
        mock_client.zrange.assert_not_called()

    @patch("backend.src.analytics.analytics_router.get_redis_client")
    def test_realtime_stats_all_time_uses_db(self, mock_get_client):
        """Test that hours=0 skips Redis and uses DB fallback."""
        from backend.src.analytics.analytics_router import get_realtime_stats

        # Redis client should not be called for hours=0
        mock_get_client.return_value = MagicMock()

        result = get_realtime_stats(
            hours=0, current_user={"sub": "admin", "role": "admin"}
        )

        # Should have the structure even if DB is empty
        assert "events_by_source" in result
        assert "anomaly_types" in result
        assert "unique_atms" in result

    @patch("backend.src.analytics.analytics_router.get_redis_client")
    def test_realtime_stats_empty_when_redis_down(self, mock_get_client):
        """Test that realtime stats returns empty data when Redis is unavailable."""
        from backend.src.analytics.analytics_router import get_realtime_stats

        mock_get_client.return_value = None

        result = get_realtime_stats(
            hours=24, current_user={"sub": "admin", "role": "admin"}
        )

        assert "events_by_source" in result
        assert "anomaly_types" in result
        assert "unique_atms" in result
