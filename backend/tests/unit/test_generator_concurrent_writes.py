"""Interface smoke tests for generator writes (audit KAF-48).

NOT real-broker concurrency/backpressure tests: a MagicMock producer
stands in for ATMProducer, so this only checks that emit_tick tolerates
concurrent calls against the producer interface (flush once per tick).
Real-broker ATMProducer thread-safety/backpressure coverage does not
exist yet (no broker-backed suite).
"""

from __future__ import annotations
import threading
from unittest.mock import MagicMock
from datetime import datetime, timezone

from backend.generator.continuous_generator import emit_tick


def _mock_producer():
    return MagicMock()


def test_concurrent_writes():
    mock = _mock_producer()
    t = datetime.now(timezone.utc)
    anomaly_last = {}

    def worker():
        emit_tick(mock, t, anomaly_last)

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()

    assert mock.flush.call_count == 5
    # Every tick produced at least one message through the interface.
    produced = mock.send_event.call_count + mock.send_metric.call_count
    assert produced >= 5
