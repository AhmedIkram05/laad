"""Baseline event emitters for continuous generation."""

from __future__ import annotations
import random
import logging
from datetime import datetime
from uuid import uuid4

from backend.generator.config import ATMS, ATM_LOCATIONS, POD_NAME, OS_VERSION

log = logging.getLogger(__name__)


def _rand(rng):
    return rng if rng is not None else random


def emit_atm_app_events(producer, t: datetime, rng=None) -> None:
    """Emit ATM application activity events for a random subset of ATMs.

    Produces ACTIVITY events with INFO severity for ~35% of ATMs per tick.
    """
    rand = _rand(rng)
    for atm in ATMS:
        if rand.random() < 0.35:
            producer.send_event(
                {
                    "timestamp": t.isoformat(),
                    "source": "ATM_APP",
                    "atm_id": atm,
                    "event_type": "ACTIVITY",
                    "severity": "INFO",
                    "message": "User session active",
                    "payload": {"location_code": ATM_LOCATIONS[atm]},
                    "message_id": str(uuid4()),
                }
            )


def emit_hardware_events(producer, t: datetime, rng=None) -> None:
    """Emit hardware diagnostic events for a random subset of ATMs.

    Produces DIAGNOSTIC events with INFO severity for ~10% of ATMs per tick.
    """
    rand = _rand(rng)
    for atm in ATMS:
        if rand.random() < 0.1:
            producer.send_event(
                {
                    "timestamp": t.isoformat(),
                    "source": "HARDWARE",
                    "atm_id": atm,
                    "event_type": "DIAGNOSTIC",
                    "severity": "INFO",
                    "message": "Cash dispenser health check passed",
                    "payload": {"component": "dispenser_v2"},
                    "message_id": str(uuid4()),
                }
            )


def emit_terminal_handler_events(producer, t: datetime, rng=None) -> None:
    """Emit terminal handler log events for a random subset of ATMs.

    Produces LOG events with INFO severity for ~20% of ATMs per tick.
    """
    rand = _rand(rng)
    for atm in ATMS:
        if rand.random() < 0.2:
            producer.send_event(
                {
                    "timestamp": t.isoformat(),
                    "source": "TERMINAL_HANDLER",
                    "atm_id": atm,
                    "event_type": "LOG",
                    "severity": "INFO",
                    "message": "Handling request",
                    "payload": {"pod": POD_NAME, "os": OS_VERSION},
                    "message_id": str(uuid4()),
                }
            )


def emit_kafka_events(producer, t: datetime, rng=None) -> None:
    """Emit Kafka-sourced status events for all ATMs.

    Produces STATUS events with INFO severity for ~50% of ATMs per tick.
    """
    rand = _rand(rng)
    for atm in ATMS:
        if rand.random() < 0.5:
            producer.send_event(
                {
                    "timestamp": t.isoformat(),
                    "source": "KAFKA",
                    "atm_id": atm,
                    "event_type": "STATUS",
                    "severity": "INFO",
                    "message": "ATM status update",
                    "payload": {"correlation_id": None},
                    "message_id": str(uuid4()),
                }
            )


def emit_kafka_metrics(producer, t: datetime, rng=None) -> None:
    """Emit Kafka-sourced metric records for all ATMs.

    Produces throughput metrics for ~50% of ATMs per tick.
    """
    rand = _rand(rng)
    for atm in ATMS:
        if rand.random() < 0.5:
            producer.send_metric(
                {
                    "timestamp": t.isoformat(),
                    "source": "KAFKA",
                    "entity_id": atm,
                    "metric_name": "kafka_throughput",
                    "metric_value": rand.uniform(100, 500),
                    "payload": {"correlation_id": None},
                    "message_id": str(uuid4()),
                }
            )


def emit_prometheus_metrics(producer, t: datetime, rng=None) -> None:
    """Emit Prometheus JVM memory metrics for all ATMs.

    Produces jvm_memory_used_bytes for ~50% of ATMs per tick.
    Values centered around 80M with small Gaussian noise to match
    training data baseline (80M ± 5M), preventing false A3 detections.
    """
    rand = _rand(rng)
    for atm in ATMS:
        if rand.random() < 0.5:
            producer.send_metric(
                {
                    "timestamp": t.isoformat(),
                    "source": "PROMETHEUS",
                    "entity_id": atm,
                    "metric_name": "jvm_memory_used_bytes",
                    "metric_value": 8e7 + rand.gauss(0, 5e6),
                    "payload": {},
                    "message_id": str(uuid4()),
                }
            )


def emit_windows_os_metrics(producer, t: datetime, rng=None) -> None:
    """Emit Windows OS metrics for all ATMs.

    Produces memory_usage_percent, network_errors, and cpu_usage_percent
    for ~50% of ATMs per tick. Ranges match training data baseline distribution.
    """
    rand = _rand(rng)
    for atm in ATMS:
        if rand.random() < 0.5:
            producer.send_metric(
                {
                    "timestamp": t.isoformat(),
                    "source": "OS",
                    "entity_id": atm,
                    "metric_name": "memory_usage_percent",
                    "metric_value": rand.uniform(30, 65),
                    "payload": {},
                    "message_id": str(uuid4()),
                }
            )
        if rand.random() < 0.3:
            producer.send_metric(
                {
                    "timestamp": t.isoformat(),
                    "source": "OS",
                    "entity_id": atm,
                    "metric_name": "network_errors",
                    "metric_value": rand.randint(0, 2),
                    "payload": {},
                    "message_id": str(uuid4()),
                }
            )
        if rand.random() < 0.3:
            producer.send_metric(
                {
                    "timestamp": t.isoformat(),
                    "source": "OS",
                    "entity_id": atm,
                    "metric_name": "cpu_usage_percent",
                    "metric_value": rand.uniform(15, 45),
                    "payload": {},
                    "message_id": str(uuid4()),
                }
            )


def emit_gcp_metrics(producer, t: datetime, rng=None) -> None:
    """Emit GCP container CPU metrics for all ATMs.

    Produces container/cpu/usage_time for ~50% of ATMs per tick.
    Range 15-45 matches training data baseline distribution.
    """
    rand = _rand(rng)
    for atm in ATMS:
        if rand.random() < 0.5:
            producer.send_metric(
                {
                    "timestamp": t.isoformat(),
                    "source": "CLOUD",
                    "entity_id": atm,
                    "metric_name": "container/cpu/usage_time",
                    "metric_value": rand.uniform(15, 45),
                    "payload": {},
                    "message_id": str(uuid4()),
                }
            )


BASELINE_EMITTERS = [
    emit_atm_app_events,
    emit_hardware_events,
    emit_terminal_handler_events,
    emit_kafka_events,
    emit_kafka_metrics,
    emit_prometheus_metrics,
    emit_windows_os_metrics,
    emit_gcp_metrics,
]
