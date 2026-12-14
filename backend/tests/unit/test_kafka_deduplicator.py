"""Unit tests for Kafka deduplicator."""

from __future__ import annotations
from backend.kafka.deduplicator import Deduplicator

import pytest

pytestmark = pytest.mark.kafka


class TestDeduplicator:
    def test_new_message_not_duplicate(self):
        dedup = Deduplicator(max_size=10)
        dedup._use_redis = False
        assert dedup.is_duplicate("msg-1") is False

    def test_mark_seen_then_check_is_duplicate(self):
        dedup = Deduplicator(max_size=10)
        dedup._use_redis = False
        dedup.mark_seen("msg-1")
        assert dedup.is_duplicate("msg-1") is True

    def test_same_id_not_duplicate_twice(self):
        dedup = Deduplicator(max_size=10)
        dedup._use_redis = False
        dedup.mark_seen("msg-1")
        dedup.mark_seen("msg-1")
        assert dedup.is_duplicate("msg-1") is True

    def test_lru_eviction(self):
        dedup = Deduplicator(max_size=3)
        dedup._use_redis = False
        for i in range(5):
            dedup.mark_seen(f"msg-{i}")
        assert dedup.is_duplicate("msg-0") is False
        assert dedup.is_duplicate("msg-1") is False
        assert dedup.is_duplicate("msg-2") is True
        assert dedup.is_duplicate("msg-3") is True
        assert dedup.is_duplicate("msg-4") is True

    def test_move_to_end_on_revisit(self):
        dedup = Deduplicator(max_size=3)
        dedup._use_redis = False
        dedup.mark_seen("a")
        dedup.mark_seen("b")
        dedup.mark_seen("c")
        dedup.mark_seen("a")
        assert dedup.is_duplicate("b") is True
        assert dedup.is_duplicate("c") is True
        assert dedup.is_duplicate("a") is True

    def test_empty_id_not_duplicate(self):
        dedup = Deduplicator(max_size=10)
        dedup._use_redis = False
        assert dedup.is_duplicate("") is False

    def test_max_size_zero(self):
        dedup = Deduplicator(max_size=0)
        dedup._use_redis = False
        dedup.mark_seen("msg-1")
        assert dedup.is_duplicate("msg-1") is False

    def test_mark_batch_marks_all_ids(self):
        dedup = Deduplicator(max_size=10)
        dedup._use_redis = False
        dedup.mark_batch(["m1", "m2"])
        assert dedup.is_duplicate("m1") is True
        assert dedup.is_duplicate("m2") is True

    def test_mark_batch_skips_empty_ids(self):
        dedup = Deduplicator(max_size=10)
        dedup._use_redis = False
        dedup.mark_batch(["", "m1"])
        assert dedup.is_duplicate("") is False
        assert dedup.is_duplicate("m1") is True

    def test_mark_batch_empty_list_is_noop(self):
        dedup = Deduplicator(max_size=10)
        dedup._use_redis = False
        dedup.mark_batch([])
        assert not dedup._seen

    def test_mark_batch_respects_max_size(self):
        dedup = Deduplicator(max_size=2)
        dedup._use_redis = False
        dedup.mark_batch(["a", "b", "c"])
        assert dedup.is_duplicate("a") is False
        assert dedup.is_duplicate("b") is True
        assert dedup.is_duplicate("c") is True

    def test_topic_namespaced_marks_do_not_collide(self):
        """KAF-18: same id on two topics must not skip the second message."""
        dedup = Deduplicator(max_size=10)
        dedup._use_redis = False
        dedup.mark_seen("msg-1", topic="atm-events")
        assert dedup.is_duplicate("msg-1", topic="atm-events") is True
        assert dedup.is_duplicate("msg-1", topic="atm-metrics") is False
        assert dedup.is_duplicate("msg-1") is False

    def test_non_string_id_normalised_to_str(self):
        """KAF-18: int 123 and '123' are the same id, not a silent miss."""
        dedup = Deduplicator(max_size=10)
        dedup._use_redis = False
        dedup.mark_seen(123)
        assert dedup.is_duplicate("123") is True
        assert dedup.check_and_mark(123) is True

    def test_mark_batch_topic_isolation(self):
        dedup = Deduplicator(max_size=10)
        dedup._use_redis = False
        dedup.mark_batch(["x1"], topic="atm-events")
        assert dedup.is_duplicate("x1", topic="atm-events") is True
        assert dedup.is_duplicate("x1", topic="atm-metrics") is False
