"""Ingestion parsers package.

Exports base parser classes for event and metric data parsing.

Note (audit KAF-37): these source-specific parsers are offline/backfill
tooling. The live Kafka path routes through
``backend.kafka.handlers`` (event_handler/metric_handler), not through
this package; there is no production importer wiring these parsers into
the consumer. They are kept, tested, and available for offline loads.
"""

from .base_parser import BaseParser, EventDataParser, MetricDataParser

__all__ = ["BaseParser", "EventDataParser", "MetricDataParser"]
