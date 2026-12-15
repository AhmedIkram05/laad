"""Offline parser CLI (KAF-37).

The live Kafka path routes through ``backend.kafka.handlers``; these
source-specific parsers are the offline/backfill path. This entrypoint
wires them into a real operator-run command:

    python -m backend.src.ingestion.parsers --parser terminal-handler \
        --file path/to-lines.jsonl

It parses each line, prints parsed rows as JSON lines to stdout, and
prints a one-line summary (parsed/failed) to stderr. It never writes to
the database — feed its stdout to the normal ingestion path.
"""

from __future__ import annotations

import argparse
import json
import sys

from backend.src.ingestion.parsers.atm_app import AtmAppParser
from backend.src.ingestion.parsers.gcp_cloud_metrics import GcpCloudMetricsParser
from backend.src.ingestion.parsers.hardware_sensor import HardwareSensorParser
from backend.src.ingestion.parsers.kafka_metrics import KafkaMetricsParser
from backend.src.ingestion.parsers.prometheus import PrometheusParser
from backend.src.ingestion.parsers.terminal_handler import TerminalHandlerParser
from backend.src.ingestion.parsers.windows_os import WindowsOSParser

_PARSERS = {
    "atm-app": AtmAppParser,
    "gcp-cloud-metrics": GcpCloudMetricsParser,
    "hardware-sensor": HardwareSensorParser,
    "kafka-metrics": KafkaMetricsParser,
    "prometheus": PrometheusParser,
    "terminal-handler": TerminalHandlerParser,
    "windows-os": WindowsOSParser,
}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Parse offline ingestion files (dry-run)")
    ap.add_argument("--parser", required=True, choices=sorted(_PARSERS))
    ap.add_argument("--file", required=True, help="Path to a line-delimited input file")
    args = ap.parse_args(argv)

    parser = _PARSERS[args.parser]()
    parsed = failed = 0
    with open(args.file, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                row = parser.parse_line(line)
            except Exception as exc:  # noqa: BLE001 - CLI reports and counts
                failed += 1
                print(f"parse error: {exc}", file=sys.stderr)
                continue
            if row:
                parsed += 1
                print(json.dumps(row, default=str))
    print(f"parsed={parsed} failed={failed}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
