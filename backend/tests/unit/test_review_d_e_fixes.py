"""PR #349 review findings D-E (fix/day10-audit-all follow-up).

Covers RAG-02 clamp gaps, RAG-33 eval gate, ML-20 tie policy,
RAG-44 regeneration flags, RAG-26 provider lifecycle, ML-22 leaks,
RAG-42 telemetry redaction recursion, ML-30 span-event scrubbing,
RAG-49 hook_config pin, ML-22 train-split importances, bool rejection,
RAG-53 cache scope/history mint, RAG-32 signature inputs, graph loops.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[3]


# ---------------------------------------------------------------------------
# C1 / RAG-02: clamp gaps
# ---------------------------------------------------------------------------
class TestScopeClampGaps:
    def test_get_error_context_atm_id_filled_when_scoped(self):
        from backend.src.rag.agent import _clamp_atm_scope, _clamp_tool_call

        envelope = {
            "name": "get_error_context",
            "args": {"correlation_id": "corr-1"},
            "id": "call-1",
            "type": "tool_call",
        }
        out = _clamp_atm_scope(envelope, "ATM-GB-0001")
        assert out["args"]["atm_id"] == "ATM-GB-0001"
        assert out["args"]["correlation_id"] == "corr-1"

        plain, _ = _clamp_tool_call(
            {"correlation_id": "corr-1"}, {}, "ATM-GB-0002", "get_error_context"
        )
        assert plain["atm_id"] == "ATM-GB-0002"

    def test_get_error_context_foreign_rows_post_filtered(self):
        from langchain_core.messages import ToolMessage

        from backend.src.rag.agent import _scope_filter_tool_result

        payload = {
            "rows": [
                {"id": 1, "atm_id": "ATM-GB-0001", "message": "mine"},
                {"id": 2, "atm_id": "ATM-GB-9999", "message": "foreign"},
            ],
            "count": 2,
        }
        msg = ToolMessage(
            content=json.dumps(payload), tool_call_id="c1", name="get_error_context"
        )
        out = _scope_filter_tool_result(msg, "get_error_context", "ATM-GB-0001")
        data = json.loads(out.content)
        assert [r["id"] for r in data["rows"]] == [1]
        assert data["count"] == 1

    def test_post_filter_all_atm_bearing_and_generic_knowledge(self):
        from backend.src.rag.agent import _scope_filter_tool_result

        # query_anomalies row without atm_id: strict tool -> dropped.
        payload = {"rows": [{"id": 1}, {"id": 2, "atm_id": "ATM-GB-0001"}], "count": 2}
        out = _scope_filter_tool_result(
            json.dumps(payload), "query_anomalies", "ATM-GB-0001"
        )
        assert [r["id"] for r in json.loads(out)["rows"]] == [2]

        # search_knowledge chunk without atm_id: generic knowledge -> kept.
        payload = {
            "chunks": [
                {"chunk_id": "a", "text": "generic"},
                {"chunk_id": "b", "text": "foreign", "atm_id": "ATM-GB-9999"},
            ]
        }
        out = _scope_filter_tool_result(
            json.dumps(payload), "search_knowledge", "ATM-GB-0001"
        )
        assert [c["chunk_id"] for c in json.loads(out)["chunks"]] == ["a"]

    def test_fuse_evidence_drops_foreign_rows(self):
        from backend.src.rag.agent import fuse_evidence

        evidence = [
            {
                "kind": "row",
                "content": {"atm_id": "ATM-GB-9999", "message": "foreign"},
                "source_tool": "get_error_context",
            },
            {
                "kind": "row",
                "content": {"atm_id": "ATM-GB-0001", "message": "mine"},
                "source_tool": "get_error_context",
            },
        ]
        chunks = fuse_evidence(evidence, "ATM-GB-0001")
        assert len(chunks) == 1
        assert "message=mine" in chunks[0].text

    def _wrapped(self, name, fn):
        from langchain_core.tools import StructuredTool

        from backend.src.rag.agent import _InstrumentedTool

        delegate = StructuredTool.from_function(
            fn, name=name, description=f"fake {name}"
        )
        return _InstrumentedTool.wrap(delegate)

    def test_compare_atms_blocked_scoped_allowed_unscoped(self):
        from backend.src.rag import agent as amod

        calls = []
        tool = self._wrapped("compare_atms", lambda: calls.append(1) or "compared")

        tok = amod._current_atm_scope.set("ATM-GB-0001")
        try:
            out = tool.invoke(
                {"name": "compare_atms", "args": {}, "id": "c1", "type": "tool_call"}
            )
        finally:
            amod._current_atm_scope.reset(tok)
        assert out.status == "error"
        assert "blocked" in out.content
        assert calls == []

        out = tool.invoke(
            {"name": "compare_atms", "args": {}, "id": "c2", "type": "tool_call"}
        )
        assert calls == [1]
        assert "compared" in str(out)

    def test_fleet_statistics_blocked_scoped(self):
        from backend.src.rag import agent as amod

        tool = self._wrapped(
            "get_statistics", lambda group_by="anomaly_type": f"stats:{group_by}"
        )
        tok = amod._current_atm_scope.set("ATM-GB-0001")
        try:
            for gb in ("atm_id", "fleet"):
                out = tool.invoke(
                    {
                        "name": "get_statistics",
                        "args": {"group_by": gb},
                        "id": f"c-{gb}",
                        "type": "tool_call",
                    }
                )
                assert out.status == "error", gb
            ok = tool.invoke(
                {
                    "name": "get_statistics",
                    "args": {"group_by": "anomaly_type"},
                    "id": "c-ok",
                    "type": "tool_call",
                }
            )
            assert "stats:anomaly_type" in str(ok)
        finally:
            amod._current_atm_scope.reset(tok)

    def test_scalar_run_clamped(self):
        from backend.src.rag import agent as amod

        seen = {}

        def fn(atm_id: str) -> str:
            seen["atm_id"] = atm_id
            return atm_id

        tool = self._wrapped("get_atm_info", fn)
        tok = amod._current_atm_scope.set("ATM-GB-0001")
        try:
            out = tool._run("ATM-GB-9999", config=None)
        finally:
            amod._current_atm_scope.reset(tok)
        assert seen["atm_id"] == "ATM-GB-0001"
        assert "ATM-GB-0001" in str(out)
        assert "ATM-GB-9999" not in str(out)


# ---------------------------------------------------------------------------
# H1 / RAG-33: eval gate skips gracefully when no provider secret is set
# ---------------------------------------------------------------------------
class TestEvalGateYaml:
    def test_skips_gracefully_without_provider_secret(self):
        text = (REPO_ROOT / ".github" / "workflows" / "eval-gate.yml").read_text()
        assert "eval-switch" in text
        assert "needs.eval-switch.outputs.enabled == 'true'" in text
        assert "::notice::RAG eval gate skipped: no WANDB_API_KEY" in text
        assert "head.repo.full_name == github.repository" in text
        assert "fork PRs receive no secrets" in text

    def test_yaml_parses(self):
        yaml = pytest.importorskip("yaml")
        data = yaml.safe_load(
            (REPO_ROOT / ".github" / "workflows" / "eval-gate.yml").read_text()
        )
        assert "enabled" in data["jobs"]["eval-switch"]["outputs"]
        assert "eval-switch" in data["jobs"]["eval"]["needs"]
        step_names = [s.get("name", "") for s in data["jobs"]["eval"]["steps"]]
        fork_step_names = [
            s.get("name", "") for s in data["jobs"]["fork-skip"]["steps"]
        ]
        assert any("Run RAG eval against committed baseline" in n for n in step_names)
        assert any("fork PRs" in n for n in fork_step_names)


# ---------------------------------------------------------------------------
# H2 / ML-20: calibration tie policy + degenerate fallback
# ---------------------------------------------------------------------------
class TestCalibrationTiePolicy:
    def test_degenerate_all_normal_argmax_falls_back_to_default(self):
        from backend.src.anomaly_detection.ml.train import (
            DEFAULT_CONFIDENCE_THRESHOLD,
            _calibrate_confidence_threshold,
        )

        # Every window argmaxes NORMAL, yet half the labels are anomalous:
        # F1 is 0 at every threshold, so the default must win (never 0.95).
        probas = np.array([[0.9, 0.1]] * 6)
        y_true = np.array([0, 0, 0, 1, 1, 1])
        result = _calibrate_confidence_threshold(probas, y_true, normal_idx=0)
        assert result == DEFAULT_CONFIDENCE_THRESHOLD == 0.70

    def test_ties_keep_lowest_threshold(self):
        from backend.src.anomaly_detection.ml.train import (
            _calibrate_confidence_threshold,
        )

        probas = np.array([[0.9, 0.1]] * 4 + [[0.2, 0.8]] * 4)
        y_true = np.array([0] * 4 + [1] * 4)
        assert _calibrate_confidence_threshold(probas, y_true, 0) == pytest.approx(0.05)


# ---------------------------------------------------------------------------
# M1 / RAG-44: regeneration flags recomputed
# ---------------------------------------------------------------------------
def _bare_generator(llm_client=None, provider=None):
    from backend.src.rag.generator import RAGGenerator

    gen = RAGGenerator.__new__(RAGGenerator)
    gen.llm_client = llm_client
    gen.decision_provider = provider
    return gen


def _chunk():
    from backend.src.rag.retriever import RetrievedChunk

    return RetrievedChunk(
        text="log",
        chunk_id="c1",
        atm_id="ATM-GB-0001",
        timestamp=None,
        distance=0.2,
        confidence_score=0.8,
    )


class TestRegenerateFlags:
    def test_truncated_regeneration_skips_confidence_scoring(self):
        from backend.src.rag.llm_client import LLMResponse

        gen = _bare_generator(llm_client=MagicMock())
        gen._generate_single = MagicMock(
            return_value=LLMResponse(
                text="orig", raw_response={}, model="m", finish_reason="stop"
            )
        )
        gen._critique_with_jev_gate = MagicMock(return_value="critique")
        gen._regenerate = MagicMock(
            return_value=LLMResponse(
                text="regen", raw_response={}, model="m", finish_reason="length"
            )
        )
        gen._estimate_verbalized_confidence = MagicMock(return_value=0.9)
        resp = gen.generate(
            "q",
            [_chunk()],
            enable_reflexion=True,
            enable_self_consistency=True,
            enable_citation_grounding=False,
        )
        assert resp.truncated is True
        gen._estimate_verbalized_confidence.assert_not_called()

    def test_regenerate_length_retry_once(self):
        from backend.src.rag.llm_client import LLMResponse
        from backend.src.rag.utils import QueryType

        fake_llm = MagicMock()
        fake_llm.generate.side_effect = [
            LLMResponse(text="t1", raw_response={}, model="m", finish_reason="length"),
            LLMResponse(text="t2", raw_response={}, model="m", finish_reason="stop"),
        ]
        gen = _bare_generator(llm_client=fake_llm)
        out = gen._regenerate("q", "ctx", "sys", QueryType.DIAGNOSTIC, "orig", "crit")
        assert out.text == "t2"
        assert fake_llm.generate.call_args_list[1].kwargs.get("max_tokens") == 4096


# ---------------------------------------------------------------------------
# M2 / RAG-26: provider lifecycle — rotation never closes, holders re-resolve
# ---------------------------------------------------------------------------
class TestProviderLifecycle:
    def test_rotation_retires_without_closing(self, monkeypatch):
        from backend.src.rag import decision_client as dmod

        monkeypatch.setenv("RAG_DECISION_PROVIDER", "jev")
        monkeypatch.setenv("OPENROUTER_API_KEY", "key-one")
        dmod.close_decision_provider()
        try:
            first = dmod.get_decision_provider()
            monkeypatch.setenv("OPENROUTER_API_KEY", "key-two")
            second = dmod.get_decision_provider()
            assert second is not first
            assert first._client.is_closed is False
        finally:
            dmod.close_decision_provider()

    def test_generator_reresolves_after_close(self, monkeypatch):
        from backend.src.rag import decision_client as dmod
        from backend.src.rag.generator import _PROVIDER_UNSET, RAGGenerator

        monkeypatch.setenv("RAG_DECISION_PROVIDER", "jev")
        monkeypatch.setenv("OPENROUTER_API_KEY", "key-gen")
        dmod.close_decision_provider()
        try:
            gen = RAGGenerator.__new__(RAGGenerator)
            gen._decision_provider_override = _PROVIDER_UNSET
            first = gen.decision_provider
            assert first is not None
            dmod.close_decision_provider()
            assert first._client.is_closed is True
            second = gen.decision_provider
            assert second is not first
            assert second._client.is_closed is False
        finally:
            dmod.close_decision_provider()

    def test_bool_probability_rejected(self):
        from backend.src.rag.decision_client import (
            _answer_probability,
            _clamp_probability,
        )

        assert _clamp_probability(True, "q") == 0.0
        assert _answer_probability("noul", {"noul": True}, "q") == 0.0


# ---------------------------------------------------------------------------
# M3 / ML-22: IF grid fit-period anomalies + untrusted-importance fallback
# ---------------------------------------------------------------------------
class TestIfGridFitPeriodOnly:
    def test_grid_anomalies_restricted_to_fit_period(self, tmp_path, monkeypatch):
        import backend.src.anomaly_detection.ml.train as tr

        monkeypatch.setattr(tr, "ARTIFACT_DIR", tmp_path)
        rng = np.random.default_rng(7)
        n_feat = tr.FEATURE_COUNT
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)

        normal_times = [base + timedelta(hours=i) for i in range(20)]
        X_normal = rng.normal(size=(20, n_feat))
        # 2 early anomalies (fit period) + 3 late (calibration period).
        anomaly_times = [
            base + timedelta(hours=1),
            base + timedelta(hours=2),
            base + timedelta(hours=50),
            base + timedelta(hours=51),
            base + timedelta(hours=52),
        ]
        X_anomaly = rng.normal(size=(5, n_feat))
        times = normal_times + anomaly_times
        labels = [None] * 20 + ["A1"] * 5
        captured = {}

        def fake_grid(X_tr, X_val, X_anom):
            captured["n_anomaly"] = len(X_anom)
            return {}

        with (
            patch.object(tr, "mlflow"),
            patch.object(tr, "_grid_search_if", fake_grid),
        ):
            tr._fit_and_calibrate_if(
                np.vstack([X_normal, X_anomaly]),
                labels,
                times,
                X_normal,
                X_anomaly,
                list(range(5)),
            )
        assert captured["n_anomaly"] == 2

    def test_none_importances_select_all_features(self, tmp_path, monkeypatch):
        import backend.src.anomaly_detection.ml.train as tr

        monkeypatch.setattr(tr, "ARTIFACT_DIR", tmp_path)
        with patch.object(tr, "mlflow"):
            indices, names = tr._select_if_features(None)
        assert indices == list(range(tr.FEATURE_COUNT))
        assert names == list(tr.FEATURE_NAMES)


class TestTrainSplitImportancesSurvive:
    """ML-22 (M6): selection importances are the train-split model's."""

    def test_returned_importances_are_train_split_not_refit(
        self, tmp_path, monkeypatch
    ):
        import backend.src.anomaly_detection.ml.train as tr
        from sklearn.preprocessing import LabelEncoder

        monkeypatch.setattr(tr, "ARTIFACT_DIR", tmp_path)
        n_feat = tr.FEATURE_COUNT
        vec_train = np.zeros(n_feat)
        vec_train[3] = 1.0
        vec_refit = np.zeros(n_feat)
        vec_refit[9] = 1.0
        fit_calls = {"n": 0}

        class FakeClf:
            def __init__(self, **kwargs):
                self.feature_importances_ = vec_train

            def fit(self, X, y, sample_weight=None):
                fit_calls["n"] += 1
                self.feature_importances_ = (
                    vec_train if fit_calls["n"] == 1 else vec_refit
                )
                return self

            def predict(self, X):
                return np.zeros(len(X), dtype=int)

            def predict_proba(self, X):
                # Columns follow le.classes_ order ["A1", "NORMAL"].
                return np.tile([0.1, 0.9], (len(X), 1))

        rng = np.random.default_rng(3)
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)
        times = [base + timedelta(hours=i) for i in range(20)]
        X_all = rng.normal(size=(20, n_feat))
        # LabelEncoder sorts classes: A1=0, NORMAL=1. Holdout holds the
        # later windows; train saw A1 only once (CV skipped by design).
        labels = ["NORMAL"] * 20
        labels[5] = "A1"
        labels[18] = "A1"
        labels[19] = "A1"
        le = LabelEncoder()
        y = le.fit_transform(labels)
        label_strings = list(le.inverse_transform(y))
        weights = np.ones(20)

        with (
            patch.object(tr, "mlflow"),
            patch.object(tr.xgb, "XGBClassifier", FakeClf),
        ):
            result = tr._train_and_evaluate_xgb(
                X_all, y, weights, times, label_strings, le
            )
        clf, _cv_mean, _cv_std, _macro, _temporal, _thr, importances = result
        assert importances is not None
        np.testing.assert_array_equal(importances, vec_train)
        np.testing.assert_array_equal(clf.feature_importances_, vec_refit)


# ---------------------------------------------------------------------------
# M4 / telemetry redaction recursion + case-insensitive keys
# ---------------------------------------------------------------------------
class TestTelemetryRedaction:
    def test_list_of_secrets_redacted_and_keys_case_insensitive(self):
        from backend.src.rag.telemetry import redact_tool_args

        long = "s" * 100
        out = redact_tool_args(
            {
                "Token": "abc123",
                "items": ["short", long, {"SECRET": long}, [long]],
                "atm_id": "ATM-GB-0001",
                "nested": {"Password": "hunter2"},
            }
        )
        assert out["Token"]["redacted"] is True
        assert out["items"][0] == "short"
        assert out["items"][1]["redacted"] is True
        assert out["items"][2]["SECRET"]["redacted"] is True
        assert out["items"][3][0]["redacted"] is True
        assert out["atm_id"] == "ATM-GB-0001"
        assert out["nested"]["Password"]["redacted"] is True


# ---------------------------------------------------------------------------
# M5 / ML-30: span event attributes scrubbed, userinfo stripped
# ---------------------------------------------------------------------------
class TestSpanScrubbing:
    def test_scrub_url_strips_userinfo(self):
        from backend.src.observability.tracing import scrub_url

        assert (
            scrub_url("https://user:pass@api.example.com/v1/x?key=s")
            == "https://api.example.com/v1/x"
        )
        assert scrub_url("https://user@h:8443/p") == "https://h:8443/p"

    def test_event_attributes_scrubbed_original_untouched(self):
        from opentelemetry.sdk.trace import Event, ReadableSpan

        from backend.src.observability.tracing import _scrubbed_span

        event = Event(
            name="http.request",
            attributes={
                "url.full": "https://user:pass@h/p?token=secret",
                "http.method": "GET",
            },
            timestamp=42,
        )
        span = ReadableSpan(
            name="GET",
            attributes={"http.url": "https://h/p?api_key=secret"},
            events=[event],
        )
        out = _scrubbed_span(span)
        assert out.attributes["http.url"] == "https://h/p"
        assert out.events[0].attributes["url.full"] == "https://h/p"
        assert out.events[0].attributes["http.method"] == "GET"
        # Original span and event untouched.
        assert span.attributes["http.url"] == "https://h/p?api_key=secret"
        assert "user:pass" in span.events[0].attributes["url.full"]


# ---------------------------------------------------------------------------
# M6 / RAG-49: hook_config is the real langchain decorator, not the fallback
# ---------------------------------------------------------------------------
class TestHookConfigReal:
    def test_hook_config_from_langchain(self):
        from backend.src.rag import agent as amod

        module = getattr(amod.hook_config, "__module__", "")
        assert module.startswith("langchain"), module


# ---------------------------------------------------------------------------
# Lows: bool threshold, cache scope required, /query history mint,
# RAG-32 signature inputs, cross-loop graph cache
# ---------------------------------------------------------------------------
class TestLows:
    def test_ml_detector_rejects_bool_threshold(self, tmp_path):
        import json

        from backend.src.anomaly_detection.ml.feature_engineering import FEATURE_COUNT
        from backend.src.anomaly_detection.ml.ml_detector import (
            CONFIDENCE_THRESHOLD,
            WINDOW_SECONDS,
            MLAnomalyDetector,
        )

        mock_scaler = MagicMock()
        mock_scaler.n_features_in_ = FEATURE_COUNT
        mock_le = MagicMock()
        mock_le.classes_ = np.array(
            ["NORMAL", "A1", "A2", "A3", "A4", "A5", "A6", "A7"]
        )
        (tmp_path / "training_metadata.json").write_text(
            json.dumps(
                {
                    "window_seconds": WINDOW_SECONDS,
                    "step_seconds": WINDOW_SECONDS // 2,
                    "feature_count": FEATURE_COUNT,
                    "confidence_threshold": True,
                }
            )
        )
        (tmp_path / "if_unknown_threshold.json").write_text(
            json.dumps({"threshold": -0.5})
        )
        (tmp_path / "if_feature_indices.json").write_text(json.dumps([0, 1, 2]))
        with (
            patch(
                "backend.src.anomaly_detection.ml.ml_detector.ARTIFACT_DIR",
                tmp_path,
            ),
            patch(
                "backend.src.anomaly_detection.ml.ml_detector.joblib.load",
                side_effect=[MagicMock(), MagicMock(), mock_le, mock_scaler],
            ),
            patch("backend.src.anomaly_detection.ml.ml_detector.mlflow"),
        ):
            detector = MLAnomalyDetector()
        assert detector._confidence_threshold == CONFIDENCE_THRESHOLD == 0.70

    def test_cache_scope_is_required(self):
        from backend.src.rag.cache import get_cached_response, set_cached_response

        with pytest.raises(TypeError):
            get_cached_response("q?")
        with pytest.raises(TypeError):
            set_cached_response("q?", {"answer": "a"})

    def test_query_cache_hit_mints_fresh_history_id(self):
        from backend.src.rag import router as rmod

        cached = {
            "query_id": 999,
            "answer": "cached answer",
            "sources": [],
            "uncertainty_score": 0.5,
        }
        with (
            patch.object(rmod, "_get_user_id_from_username", return_value=7),
            patch.object(rmod, "_save_query_history", return_value=777) as save,
        ):
            resp = rmod._build_cached_query_response(cached, "alice", "q?")
        assert resp.query_id == 777
        save.assert_called_once()
        assert resp.model_used == "cache"

    def test_signature_includes_extra_files(self):
        text = (REPO_ROOT / "backend" / "tests" / "eval" / "run_ragas.py").read_text()
        for fname in (
            "llm_client.py",
            "uncertainty.py",
            "decision_client.py",
            "seed.py",
        ):
            assert fname in text

    def test_graph_cache_dropped_on_loop_change(self):
        from backend.src.rag import agent as amod

        async def _run():
            amod._agentic_graph = object()
            amod._hybrid_graph = object()
            amod._graphs_loop = object()  # never the running loop
            amod._drop_graphs_for_new_loop()
            assert amod._agentic_graph is None
            assert amod._hybrid_graph is None

        asyncio.run(_run())
