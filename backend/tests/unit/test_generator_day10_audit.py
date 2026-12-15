"""Day-10 audit regression tests for the generator (KAF-23/25/26/40-44)."""

from __future__ import annotations

import json
import random
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

T = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _corr_ids(mock):
    return [c[0][0]["correlation_id"] for c in mock.send_event.call_args_list]


# --- KAF-43: config defensive numeric parse ---------------------------------


def test_env_helpers_fall_back_on_malformed(monkeypatch):
    from backend.generator import config

    monkeypatch.setenv("TICK_SECONDS", "1s")
    monkeypatch.setenv("ANOMALY_PROB", "not-a-float")
    assert config._env_int("TICK_SECONDS", 7) == 7
    assert config._env_float("ANOMALY_PROB", 0.5) == 0.5


def test_env_helpers_parse_valid(monkeypatch):
    from backend.generator import config

    monkeypatch.setenv("TICK_SECONDS", "5")
    monkeypatch.setenv("ANOMALY_PROB", "0.25")
    assert config._env_int("TICK_SECONDS", 7) == 5
    assert config._env_float("ANOMALY_PROB", 0.5) == 0.25


def test_config_reload_survives_malformed_env(monkeypatch):
    import importlib

    from backend.generator import config

    monkeypatch.setenv("TICK_SECONDS", "bogus")
    monkeypatch.setenv("BACKFILL_MINUTES", "bogus")
    monkeypatch.setenv("ANOMALY_PROB", "bogus")
    try:
        reloaded = importlib.reload(config)
        assert reloaded.TICK_SECONDS == 1
        assert reloaded.BACKFILL_MINUTES == 60
        assert reloaded.ANOMALY_PROB == 0.002
    finally:
        monkeypatch.undo()
        importlib.reload(config)


# --- KAF-23: seeded rng reaches emitters/injectors --------------------------


def test_parse_seed():
    from backend.generator.continuous_generator import _parse_seed

    assert _parse_seed("") is None
    assert _parse_seed("42") == 42
    assert _parse_seed("not-int") is None


def test_emitters_reproducible_with_seeded_rng():
    from backend.generator.emitters import emit_kafka_metrics, emit_prometheus_metrics

    def run(fn):
        mock = MagicMock()
        fn(mock, T, rng=random.Random(123))
        return [c[0][0]["metric_value"] for c in mock.send_metric.call_args_list]

    assert run(emit_kafka_metrics) == run(emit_kafka_metrics)
    assert run(emit_prometheus_metrics) == run(emit_prometheus_metrics)


def test_injectors_use_supplied_rng_for_entity_choice():
    from backend.generator.anomaly_injectors import inject_a1

    outcomes = []
    for _ in range(2):
        mock = MagicMock()
        outcomes.append(inject_a1(mock, T, rng=random.Random(42)))
    assert outcomes[0] is not None
    assert outcomes[0] == outcomes[1]


def test_emit_tick_passes_seeded_rng_to_emitters_and_injectors():
    import backend.generator.continuous_generator as cg

    producer = MagicMock()
    emitter = MagicMock()
    injector = MagicMock(return_value="ATM-GB-0001")
    with patch.object(cg, "BASELINE_EMITTERS", [emitter]):
        cg.emit_tick(producer, T, {}, backfill_mode=True)
    assert emitter.call_args.kwargs["rng"] is cg.rng

    with (
        patch.object(cg, "BASELINE_EMITTERS", []),
        patch.object(cg, "ANOMALY_REGISTRY", [("A1", injector, 0)]),
        patch("backend.generator.continuous_generator.rng.random", return_value=0.0),
    ):
        cg.emit_tick(producer, T, {})
    assert injector.call_args.kwargs["rng"] is cg.rng


# --- KAF-25: no hard-coded correlation ids ----------------------------------


def test_a1_corr_id_fresh_per_injection_and_shared_within():
    from backend.generator.anomaly_injectors import inject_a1

    first, second = MagicMock(), MagicMock()
    inject_a1(first, T, rng=random.Random(1))
    inject_a1(second, T, rng=random.Random(1))
    assert len(set(_corr_ids(first))) == 1
    assert _corr_ids(first)[0] != "corr-0030-nnet-disc-0001"
    assert _corr_ids(first)[0] != _corr_ids(second)[0]


def test_a5_corr_ids_not_hardcoded():
    from backend.generator.anomaly_injectors import inject_a5

    mock = MagicMock()
    inject_a5(mock, T, rng=random.Random(1))
    ids = set(_corr_ids(mock))
    assert "corr-0010-xxyy-aabb-1234" not in ids
    assert "corr-0011-xyzw-ccdd-5678" not in ids


def test_training_dataset_injectors_respect_passed_corr_id():
    from backend.generator.training_dataset import inject_a1, inject_a5

    rows_a1: list[dict] = []
    inject_a1(rows_a1, T, "ATM-GB-0001", "my-corr-1")
    assert all("my-corr-1" in r["raw_payload"] for r in rows_a1)

    rows_a5: list[dict] = []
    inject_a5(rows_a5, T, "ATM-GB-0001", "my-corr-5")
    payloads = [json.loads(r["raw_payload"]) for r in rows_a5]
    tag_payloads = [p for p in payloads if p.get("_anomaly_tag") == "A5"]
    assert tag_payloads
    assert all(p["correlation_id"].startswith("my-corr-5") for p in tag_payloads)


# --- KAF-26: percent scale (0-100), floats everywhere -----------------------
# Consumer scale: feature_engineering defaults missing sr to 100.0 and
# training baseline emits 97-100, i.e. percent, not fraction.


def _sr_values(mock):
    vals = []
    for c in mock.send_event.call_args_list:
        p = c[0][0].get("payload") or {}
        if "transaction_success_rate" in p:
            vals.append(p["transaction_success_rate"])
    return vals


def test_a2_success_rate_is_zero_float_percent():
    from backend.generator.anomaly_injectors import inject_a2

    mock = MagicMock()
    inject_a2(mock, T, rng=random.Random(1))
    assert _sr_values(mock) == [0.0]
    assert isinstance(_sr_values(mock)[0], float)


def test_a5_success_rate_sequence_is_percent_floats():
    from backend.generator.anomaly_injectors import inject_a5

    mock = MagicMock()
    inject_a5(mock, T, rng=random.Random(1))
    vals = _sr_values(mock)
    assert vals == [100.0, 72.0, 50.0, 50.0]
    assert all(isinstance(v, float) and 0.0 <= v <= 100.0 for v in vals)


def test_training_dataset_success_rate_percent_scale():
    from backend.generator.training_dataset import generate_baseline, inject_a5 as td_a5

    rows = generate_baseline(T, "ATM-GB-0001", random.Random(1))
    sr = [
        json.loads(r["raw_payload"])["transaction_success_rate"]
        for r in rows
        if "transaction_success_rate" in json.loads(r["raw_payload"])
    ]
    assert sr and all(97.0 <= v <= 100.0 for v in sr)

    rows_a5: list[dict] = []
    td_a5(rows_a5, T, "ATM-GB-0001", "corr-x")
    vals = [
        json.loads(r["raw_payload"]).get("transaction_success_rate") for r in rows_a5
    ]
    vals = [v for v in vals if v is not None]
    assert vals == [100.0, 72.0, 50.0, 50.0]
    assert all(isinstance(v, float) for v in vals)


# --- KAF-40: signal handlers only via _install_signal_handlers ---------------


def test_install_signal_handlers_registers_handlers():
    import backend.generator.continuous_generator as cg

    with patch.object(cg, "signal") as mock_signal:
        cg._install_signal_handlers()
    assert mock_signal.signal.call_count == 2
    sigs = {c[0][0] for c in mock_signal.signal.call_args_list}
    assert sigs == {mock_signal.SIGTERM, mock_signal.SIGINT}


# --- KAF-41: dead _in_backfill / BACKFILL_MODE removed -----------------------


def test_no_dead_backfill_flag_or_config():
    import backend.generator.continuous_generator as cg
    from backend.generator import config

    assert not hasattr(config, "BACKFILL_MODE")
    producer = MagicMock()
    with patch.object(cg, "emit_tick"):
        cg.backfill(producer, 0)
    assert not hasattr(cg, "_in_backfill")


# --- KAF-42: progressive state is live (A3/A6) -------------------------------


def test_progressive_state_reused_across_a3_calls(monkeypatch):
    from backend.generator import anomaly_injectors as ai

    monkeypatch.setattr(ai, "_anomaly_state", {})
    monkeypatch.setattr(
        ai, "_pick_entity", lambda server_prob=0.0, rng=None: "ATM-GB-0001"
    )
    mock = MagicMock()
    ai.inject_a3(mock, T)
    ai.inject_a3(mock, T)
    # A3 progressive ticks are metrics carrying the incident correlation_id.
    ids = [c[0][0]["correlation_id"] for c in mock.send_metric.call_args_list]
    assert len(ids) >= 2
    assert ids[0] == ids[4]  # same progressive incident, state reused


# --- KAF-44: atomic training_dataset writes ---------------------------------


def test_generate_writes_atomically_and_preserves_existing_on_failure(
    tmp_path, monkeypatch
):
    from backend.generator import training_dataset as td

    monkeypatch.setattr(td, "TICK_SECONDS", 3600)
    out = tmp_path / "data.json"
    out.write_text("sentinel", encoding="utf-8")

    def boom(*_a, **_k):
        raise RuntimeError("boom mid-generation")

    monkeypatch.setattr(td, "generate_baseline", boom)
    with pytest.raises(RuntimeError):
        td.generate(hours=1, output_path=out)
    assert out.read_text(encoding="utf-8") == "sentinel"

    monkeypatch.undo()
    monkeypatch.setattr(td, "TICK_SECONDS", 3600)
    count = td.generate(hours=1, output_path=out)
    assert count > 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert len(data) == count
    assert not (tmp_path / "data.json.tmp").exists()
