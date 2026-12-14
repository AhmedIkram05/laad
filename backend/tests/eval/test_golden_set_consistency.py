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


def test_golden_query_type_matches_classifier():
    """RAG-11: golden query_type/expected_tools must equal what the real
    classifier + planner mapping produce, for every item."""
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location(
        "rag_utils", Path(__file__).parents[2] / "src" / "rag" / "utils.py"
    )
    mod = importlib.util.module_from_spec(spec)
    # dataclass processing during exec resolves the owning module via
    # sys.modules[name]; register before exec or it is None in-suite.
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)

    def expected_tools(qt, atm_id):
        base = ["search_knowledge"]
        if qt == "stats":
            base.append("get_statistics")
        elif qt == "troubleshooting":
            base.append("query_anomalies")
        elif qt == "diagnostic":
            base.append("get_atm_metrics")
        elif qt == "general":
            base.append("get_machine_history" if atm_id else "query_anomalies")
        return base

    data = json.loads(GOLDEN_SET.read_text())
    for q in data["queries"]:
        qt = mod.classify_query_type(q["query"]).value
        assert q.get("query_type") == qt, q.get("id")
        assert q.get("expected_tools") == expected_tools(qt, q.get("atm_id")), q.get(
            "id"
        )


def test_every_item_has_query_and_id(golden_queries):
    for q in golden_queries:
        assert q.get("id") is not None
        assert q.get("query")
