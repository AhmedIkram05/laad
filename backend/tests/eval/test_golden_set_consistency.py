"""Golden-set consistency guards (audit RAG-11).

The golden set's hand-authored `query_type`/`expected_tools` disagree with
`classify_query_type` for ~44% of items (audit RAG-11). `report.py` now derives
expected tool sets from the classifier at test time. These tests guard the
golden set's shape so the disagreement is surfaced as data, not silent metric
bias.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

GOLDEN_SET = Path(__file__).parent / "golden_set.json"


@pytest.fixture
def golden_queries():
    data = json.loads(GOLDEN_SET.read_text())
    return data["queries"]


def test_every_item_has_valid_query_type(golden_queries):
    valid = {"stats", "diagnostic", "troubleshooting", "general"}
    for q in golden_queries:
        assert q.get("query_type") in valid, q.get("id")


def test_every_item_has_expected_tools(golden_queries):
    for q in golden_queries:
        tools = q.get("expected_tools") or []
        assert isinstance(tools, list) and len(tools) > 0, q.get("id")


def test_every_item_has_query_and_id(golden_queries):
    for q in golden_queries:
        assert q.get("id") is not None
        assert q.get("query")
