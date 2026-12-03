"""The RAG knowledge base must describe the same A1-A7 taxonomy the platform uses.

The generator, ML label encoder and heuristic detector all label the classes
as A1 network, A2 cash, A3 JVM, A4 restart, A5 response, A6 OS memory,
A7 malformed/out-of-order. Curated MCP knowledge is the user-facing mirror of
that contract.
"""

from __future__ import annotations

import pytest

from backend.src.anomaly_detection.ml.ml_detector import (
    RECOMMENDED_ACTIONS_MAP,
    SOURCES_MAP,
    TITLE_MAP,
)
from backend.src.mcp.tools.knowledge import _ANOMALY_CLASSES
from backend.src.rag.utils import _extract_anomaly_type_from_query

PLATFORM_CLASSES = {"A1", "A2", "A3", "A4", "A5", "A6", "A7"}


def test_knowledge_covers_every_platform_class():
    assert set(_ANOMALY_CLASSES) == PLATFORM_CLASSES == (set(TITLE_MAP) - {"UNKNOWN"})


@pytest.mark.parametrize("anomaly_class", sorted(PLATFORM_CLASSES))
def test_knowledge_entry_is_complete(anomaly_class):
    entry = _ANOMALY_CLASSES[anomaly_class]
    assert entry["name"].strip()
    assert entry["description"].strip()
    assert entry["recommended_action"].strip()
    assert entry["symptoms"]
    assert set(entry["typical_sources"]).issubset(set(SOURCES_MAP[anomaly_class]))
    assert anomaly_class in RECOMMENDED_ACTIONS_MAP


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("network timeout on ATM-3", "A1"),
        ("cassette empty at the ATM", "A2"),
        ("jvm memory climbing", "A3"),
        ("container restart loop", "A4"),
        ("response time spike and success rate drop", "A5"),
        ("os memory pressure on the host", "A6"),
        ("out-of-order kafka events", "A7"),
        ("malformed payloads", "A7"),
        ("no anomaly mentioned", None),
    ],
)
def test_query_keywords_match_platform_taxonomy(query, expected):
    assert _extract_anomaly_type_from_query(query) == expected


def test_descriptions_use_platform_semantics():
    assert "network" in _ANOMALY_CLASSES["A1"]["name"].lower()
    assert "cash" in _ANOMALY_CLASSES["A2"]["name"].lower()
    assert "jvm" in _ANOMALY_CLASSES["A3"]["name"].lower()
    assert "restart" in _ANOMALY_CLASSES["A4"]["name"].lower()
    assert "response time" in _ANOMALY_CLASSES["A5"]["name"].lower()
    assert "os memory" in _ANOMALY_CLASSES["A6"]["name"].lower()
