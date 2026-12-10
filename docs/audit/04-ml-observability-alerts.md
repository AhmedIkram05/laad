> **Historical snapshot — not current state.** Audit dated 2026-12-03; several findings (e.g. seeded admin/admin, default JWT secret) describe code that has since been fixed. Retained as a record; see README.md for current state.

# Audit 04 — ML / Observability / Alerts / Scripts

## Summary

| Severity | Count |
| --- | --- |
| Critical | 3 |
| High | 13 |
| Medium | 21 |
| Low | 6 |
| Nit | 2 |
| **Total** | **45** |

Scope reviewed: `backend/src/anomaly_detection/` (all modules), `backend/src/observability/tracing.py`, `backend/src/scripts/upload_sagemaker_model.py`, `backend/src/alerts/pubsub.py`, `backend/otel-collector-config.yaml`, and the listed unit tests. Findings F-02, F-03, F-14, F-15, and F-27 were reproduced against the installed environment (`.venv`) rather than inferred; F-01 is confirmed by the absence of any `ML_WINDOW_SECONDS` override.

---

## Findings

### [CRITICAL] F-01 — Training windows are 60s but production inference windows are 600s (3600s fallback)

- **Location:** `backend/src/anomaly_detection/ml/train.py:66`, `backend/src/anomaly_detection/ml/ml_detector.py:55-56`, `backend/src/anomaly_detection/ml/ml_detector.py:464-512`
- **Category:** ml-correctness
- **Severity:** Critical
- **Evidence:**

  ```python
  # train.py
  WINDOW_SECONDS = 60
  # ml_detector.py
  WINDOW_SECONDS = int(os.getenv("ML_WINDOW_SECONDS", "600"))
  FALLBACK_WINDOW_SECONDS = 3600
  ```

- **Impact:** Every window-length-dependent feature (`jvm_mem_rate`, all `*_slope`, event/count features, percentiles) is computed over 10× (or 60×) more data at serve time than in training, and per-ATM rather than per-60s. The scaler, XGBoost, and Isolation Forest see a shifted distribution; thresholds calibrated on 60s windows are applied to 600s/3600s aggregates. This is classic train/serve skew and will cause systematic false positives/negatives. No env value overrides `ML_WINDOW_SECONDS` in `docker-compose.yml`.
- **Fix:** Set the inference window to the training window (`60s`) or train/calibrate with `ML_WINDOW_SECONDS`. Remove the 3600s fallback or make it feature-aware. Add a startup assertion that inference and artifact window lengths match.

### [CRITICAL] F-02 — Corrupt model artifact raises out of the constructor and disables every detector, including the heuristic fallback

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:218-221`, `backend/src/anomaly_detection/ml/ml_detector.py:270-314`
- **Category:** error-handling / runtime
- **Severity:** Critical
- **Evidence:**

  ```python
  self._loaded = self._load_models()
  if not self._loaded:
      self._download_models_from_s3()
      self._loaded = self._load_models()
  ...
  def _load_models(self) -> bool:
      try:
          self._iso = joblib.load(...)
          ...
      except FileNotFoundError:
          return False
  ```

- **Impact:** Only `FileNotFoundError` is caught. A truncated/garbage/version-mismatched `.joblib` raises `ValueError`/`EOFError`/`UnpicklingError`/`AttributeError`. Reproduced: with a corrupt `xgb_classifier.joblib`, `MLAnomalyDetector()` raises `ValueError`. In `backend/kafka/consumer.py` the constructor sits inside the detection `try/except`, so `_cached_detector` stays `None` and every sweep retries and fails — the ZSCORE and HEURISTIC layers never run, contradicting the module docstring ("ZSCORE and HEURISTIC always run", lines 12-19).
- **Fix:** Catch `Exception` in `_load_models` (log + `return False`), and construct the detector so heuristic/Z-score layers work even when models fail. Attempt S3 download on any load failure, not only missing files.

### [CRITICAL] F-03 — A null/non-numeric Kafka `transaction_success_rate` aborts the entire detection cycle

- **Location:** `backend/src/anomaly_detection/ml/feature_engineering.py:215-220`, `backend/src/anomaly_detection/ml/ml_detector.py:906`
- **Category:** ml-correctness / runtime
- **Severity:** Critical
- **Evidence:**

  ```python
  kafka_sr = df.loc[df["source"] == "KAFKA", "raw_payload"].apply(
      lambda p: float(parse_payload(p).get("transaction_success_rate", 100.0))
  )
  kafka_sr = pd.to_numeric(kafka_sr, errors="coerce").dropna()
  ```

- **Impact:** `float(None)` raises `TypeError` and `float("N/A")` raises `ValueError` inside `.apply` (before `to_numeric` can coerce). Reproduced both. In `_run_ml_ensemble` this is caught and the entity is skipped, but the global call `global_features = extract_features(rows)` at `ml_detector.py:906` is unguarded, so a single malformed Kafka row raises out of `detect_and_save()` before the heuristic layer runs. The heuristic safety net is lost for that cycle.
- **Fix:** Use the same defensive coercion as the other metrics (`pd.to_numeric(errors="coerce")` before `float`, default to `100.0` when absent), and wrap the global `extract_features` call so one bad row cannot abort all layers.

### [HIGH] F-04 — `predict`/`predict_proba` errors are outside the per-entity try/except and abort the whole cycle

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:673-700`
- **Category:** error-handling / runtime
- **Severity:** High
- **Evidence:**

  ```python
  try:
      features = extract_features(entity_rows).reshape(1, -1)
      ...
  except Exception as e:
      log.warning("... entity skipped")
      continue

  is_anomaly = self._iso.predict(features_if)[0] == -1
  if_score = float(self._iso.score_samples(features_if)[0])
  proba = self._clf.predict_proba(features)[0]
  ```

- **Impact:** Any inference-time failure (wrong feature count, `_iso is None`, NaN rejection, XGBoost shape mismatch) propagates out of `_run_ml_ensemble` and out of `detect_and_save`, skipping the ZSCORE/heuristic layers too. The "entity skipped" resilience only covers feature extraction, not the model calls.
- **Fix:** Move the three model calls inside the existing `try`, or wrap the per-entity body and `continue` on failure.

### [HIGH] F-05 — Stale-artifact guard validates only the scaler; stale artifacts are never re-downloaded

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:280-302`, `backend/src/anomaly_detection/ml/ml_detector.py:328-343`
- **Category:** ml-correctness / runtime
- **Severity:** High
- **Evidence:**

  ```python
  n_actual = getattr(self._scaler, "n_features_in_", n_expected)
  if n_actual != n_expected:
      log.error("Stale model artifacts ...")
      return False
  ...
  if all((ARTIFACT_DIR / f).exists() for f in required_files):
      log.info("Models already present locally ... skipping S3 download")
      return
  ```

- **Impact:** (a) `iso.joblib`, `xgb_classifier.joblib`, `label_encoder.joblib`, and `len(if_feature_indices)` are not validated; a mismatched IF (`n_features_in_`) or missing `if_feature_indices.json` leaves `_if_feature_indices=None`, so the IF is fed all 48 features while it expects 46, silently killing ML detection per entity. (b) When the scaler check rejects stale artifacts, `_download_models_from_s3` sees all files present and skips the download, so the retry loop can never recover — the stale model stays active. (c) `getattr(..., n_expected)` masks a scaler lacking `n_features_in_` and passes the guard.
- **Fix:** Validate every artifact (`scaler`, `iso`, `clf`) against `FEATURE_COUNT` and `len(indices) == iso.n_features_in_`; treat mismatch as a hard load failure; force S3 re-download when validation fails (or add a model-version/checksum file).

### [HIGH] F-06 — Z-score layer runs on raw, unscaled features with an absolute std floor, so a single large-scale metric dominates

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:157-206`, `backend/src/anomaly_detection/ml/ml_detector.py:177-185`
- **Category:** ml-correctness
- **Severity:** High
- **Evidence:**

  ```python
  hist = np.stack(list(self._history))
  median = np.median(hist, axis=0)
  std = np.std(hist, axis=0)
  std = np.where(std < 1e-8, 1.0, std)
  z_scores = (features - median) / std
  ```

- **Impact:** Features mix bytes (`jvm_mem_mean ~1e8`), percent (`cpu ~30`), and counts (`0/1`). A feature whose baseline std is near zero is floored to `1.0` in raw units, so a normal 10% move in `jvm_mem_mean` yields `z ~ 1e7` while an event-count change yields `z <= 1`. `max_z > 3` therefore fires almost exclusively on the largest-magnitude metric, producing UNKNOWN anomalies unrelated to real novelty. The unit test at `test_ml_detector.py:844` explicitly asserts this `max_z == 10.0` behaviour.
- **Fix:** Standardise features before the z-score (reuse the persisted scaler) or floor std relative to `abs(median)`/IQR; use a robust scale (MAD) and exclude constant-in-baseline features.

### [HIGH] F-07 — Legacy `AnomalyDetector.save_anomalies` suppresses every future anomaly of the same type/ATM forever

- **Location:** `backend/src/anomaly_detection/anomaly_detector.py:974-985`
- **Category:** reliability
- **Severity:** High
- **Evidence:**

  ```python
  if atm_id is None:
      cur.execute(
          "SELECT 1 FROM anomalies WHERE anomaly_type = %s AND atm_id IS NULL",
          (anomaly_type,),
      )
  else:
      cur.execute(
          "SELECT 1 FROM anomalies WHERE anomaly_type = %s AND atm_id = %s",
          (anomaly_type, atm_id),
      )
  if cur.fetchone():
      continue
  ```

- **Impact:** The existence check has no time window and no `is_active` filter. After the first A1 for an ATM, every subsequent A1 for that ATM is silently dropped for the lifetime of the table. The test `test_anomaly_ml_telemetry_coverage.py:474-500` locks this behaviour in as correct. Any script using `AnomalyDetector.main()`/`save_anomalies` (documented legacy API) reports only the first-ever incident per key.
- **Fix:** Mirror `_is_active`: bound the check to the incident window (`detected_at >= now() - interval`) and/or `is_active = 1`, or de-duplicate by an explicit incident id.

### [HIGH] F-08 — The ON CONFLICT dedupe constraint can never fire because `detected_at` is `now()`; dedupe is a TOCTOU SELECT

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:561-601`, `backend/src/anomaly_detection/anomaly_detector.py:993-995`, `backend/src/database/migrations/002_anomaly_feedback_and_dedup.sql:36-37`
- **Category:** reliability
- **Severity:** High
- **Evidence:**

  ```python
  if self._is_active(anomaly_type, atm_id):
      return
  ...
  INSERT INTO anomalies (... detected_at ...)
  VALUES (%s, ...)
  ON CONFLICT (anomaly_type, atm_id, detected_at) DO NOTHING
  ```

- **Impact:** The unique key includes `detected_at`, and each insert uses a fresh `datetime.now()`, so the conflict target is unique by construction. The comment claiming the constraint "backs the `_is_active` check" is false; two consumers or an expired Redis lock (see F-09) can both pass `_is_active` and insert duplicate incidents. `detected_at` also records persistence time, not the event/window time, so anomalies can be timestamped up to an hour late.
- **Fix:** Dedupe on `(anomaly_type, atm_id, incident_start)` or a generated bucket (e.g. `detected_at::date`/`date_trunc`), or serialize inserts with `SELECT ... FOR UPDATE`/an advisory lock. Store the window/event timestamp in `detected_at`.

### [HIGH] F-09 — Redis Pub/Sub reports success with zero subscribers, has no retry, and publishes duplicates

- **Location:** `backend/src/alerts/pubsub.py:39-61`
- **Category:** reliability
- **Severity:** High
- **Evidence:**

  ```python
  message = json.dumps(anomaly_data)
  client.publish(ANOMALY_CHANNEL, message)   # return value (subscriber count) ignored
  ...
  client.zincrby(ATM_RANK_KEY, 1, atm_id)
  client.expire(ATM_RANK_KEY, ATM_RANK_TTL_SECONDS, nx=True)
  ...
  return True
  ```

- **Impact:** `publish_anomaly` returns `True` even when `publish()` returns `0` (no dashboard connected), so the caller believes the alert was delivered. Pub/Sub is fire-and-forget: messages published while the SSE client is reconnecting are lost. Each call also increments the leaderboard even if nobody received the message, and duplicate detection cycles inflate the score. `zincrby` and `expire` are not atomic: a failure between them increments the score without a guaranteed TTL, and a `zincrby` failure after a successful publish returns `False`, inviting a duplicate retry.
- **Fix:** Check `publish()`'s return and log/flag zero subscribers; use a Redis Stream (consumer group + ack) or persist a delivery cursor if delivery matters; pipeline `zincrby`+`expire`; make publish idempotent with an anomaly/incident id.

### [HIGH] F-10 — SageMaker upload script hardcodes a single MLflow run id, verifies nothing, and overwrites silently

- **Location:** `backend/src/scripts/upload_sagemaker_model.py:29-38`, `backend/src/scripts/upload_sagemaker_model.py:100-121`
- **Category:** reliability / ml-correctness
- **Severity:** High
- **Evidence:**

  ```python
  BUCKET = "laad-mlflow-artifacts"
  CHAMPION_MODEL_PATH = "2/models/m-0a23b657155c4c1c861a821e8cfba6f1/artifacts/model.ubj"
  MODEL_VERSION = os.environ.get("SAGEMAKER_MODEL_VERSION", "1")
  ...
  DEST_KEY = f"{SAGEMAKER_MODELS_PREFIX}/{MODEL_VERSION}/model.tar.gz"
  ```

- **Impact:** The source key is a frozen run id rather than the current `champion` alias, so the script uploads a stale/non-champion model after any retrain. It never checks the model's feature count, label classes, or training commit against the inference code, so an incompatible model can be deployed to SageMaker. Re-running with the same `MODEL_VERSION` silently overwrites the artefact (no idempotency/immutability guard), and a failed/partial upload leaves Terraform pointing at a half-written key.
- **Fix:** Resolve the champion via the MLflow registry/alias (or require the run id as an argument), embed and verify a manifest (git SHA, `FEATURE_COUNT`, label classes), and refuse to overwrite an existing `DEST_KEY` unless `--force` is passed.

### [HIGH] F-11 — Isolation Forest contamination is grid-searched with a metric that ignores it; the `predict()` gate is therefore arbitrary

- **Location:** `backend/src/anomaly_detection/ml/train.py:132-171`, `backend/src/anomaly_detection/ml/ml_detector.py:691`
- **Category:** ml-correctness
- **Severity:** High
- **Evidence:**

  ```python
  param_sweeps = [
      ("max_features", [...]),
      ("contamination", ["auto", 0.01, 0.02, 0.05, 0.1]),
      ("max_samples", [...]),
  ]
  ...
  scores = iso.score_samples(X_val)
  auc = roc_auc_score(y_val, -scores)
  ```

- **Impact:** `contamination` does not affect `score_samples()`, so all contamination values produce identical AUC and the first value (`"auto"`) always wins. The shipped IF's `predict()` threshold (used as the gate at `ml_detector.py:691`) is then set by the contamination prior (~10%), not by the calibrated score threshold used for UNKNOWN. Roughly 10% of entity windows are pre-flagged anomalous regardless of evidence, while the actual threshold artifact is only applied to the UNKNOWN branch.
- **Fix:** Drop contamination from the grid; derive the `predict` gate from the calibrated score threshold (use `score_samples` in inference instead of `predict`), or set contamination explicitly to the measured anomaly prevalence.

### [HIGH] F-12 — Cross-validation uses shuffled folds over 50%-overlapping windows, inflating reported metrics

- **Location:** `backend/src/anomaly_detection/ml/train.py:452-461`, `backend/src/anomaly_detection/ml/train.py:594-596`
- **Category:** ml-correctness / test-gap
- **Severity:** High
- **Evidence:**

  ```python
  cv = StratifiedKFold(n_splits=cv_n_splits, shuffle=True, random_state=42)
  cv_scores = cross_val_score(clf, X_tr, y_tr, cv=cv, scoring="accuracy", n_jobs=-1)
  y_pred_cv = cross_val_predict(clf, X_tr, y_tr, cv=cv, n_jobs=-1,
                                params={"sample_weight": w_tr})
  ```

- **Impact:** Consecutive 60s windows overlap 50% (`STEP_SECONDS=30`) and are treated as independent. Random shuffling puts near-duplicate neighbours in train and validation folds, so reported CV accuracy and held-out macro-F1 are optimistic. The genuine temporal holdout exists but is not what the headline metrics use. The grid search at 594-596 also uses a random split for adjacent normal windows.
- **Fix:** Use `TimeSeriesSplit` (or group folds by non-overlapping window ranges) for all CV and grid search, and report the temporal-holdout metrics as the primary quality signal.

### [HIGH] F-13 — `if_precision` is actually accuracy computed on data the IF was fitted on

- **Location:** `backend/src/anomaly_detection/ml/train.py:645-658`, `backend/src/anomaly_detection/ml/eval_external.py:68-72`
- **Category:** ml-correctness
- **Severity:** High
- **Evidence:**

  ```python
  if_scores = iso_forest.predict(X_all_scaled_if)
  if_precision = float(np.mean([
      (if_scores[i] == -1) == (labels[i] is not None)
      for i in range(len(labels))
  ]))
  mlflow.log_metric("if_anomaly_precision", if_precision)
  ```

- **Impact:** This is mean binary accuracy (TP+TN)/N, not precision, and it is evaluated on `X_all`, which includes the normal windows the IF was fitted on. It is logged and registered as "precision" in the model description (`train.py:778-781`), giving false confidence in model quality. `eval_external.py:70` prints the same quantity as "precision".
- **Fix:** Compute true precision/recall/F1 with `sklearn.metrics.precision_score` on a genuinely held-out split, and rename the metric/label. Evaluate the IF on the held-out calibration set only.

### [HIGH] F-14 — No finite-value validation at the inference boundary; `"inf"`/overflow poisons the vector

- **Location:** `backend/src/anomaly_detection/ml/feature_engineering.py:132-134`, `backend/src/anomaly_detection/ml/feature_engineering.py:315-373`, `backend/src/anomaly_detection/ml/ml_detector.py:674-697`
- **Category:** ml-correctness / runtime
- **Severity:** High
- **Evidence:**

  ```python
  def safe_float(series):
      return pd.to_numeric(series, errors="coerce")
  ...
  return np.array([...], dtype=np.float32)
  ```

- **Impact:** `pd.to_numeric("inf")` yields `inf`; arithmetic on it (e.g. `rate = last - first`, inf − inf) produces `NaN`. Reproduced: a `metric_value="inf"` row yields a vector containing both `inf` and `NaN`. Neither `extract_features` nor `_run_ml_ensemble` checks `np.isfinite`; `StandardScaler` propagates the values and `IsolationForest`/XGBoost raise or produce garbage. The existing tests only cover `"N/A"` on two metric paths, not `inf` or the Kafka-payload path.
- **Fix:** Replace non-finite values with `0`/`NaN`→imputed before returning (`np.nan_to_num(..., nan=0.0, posinf=0.0, neginf=0.0)`), log a counter, and assert `np.isfinite(features).all()` at the model boundary.

### [HIGH] F-15 — A7 out-of-order detection is silently disabled for datetime timestamps (the production type)

- **Location:** `backend/src/anomaly_detection/anomaly_detector.py:695-708`
- **Category:** ml-correctness
- **Severity:** High
- **Evidence:**

  ```python
  if prev_ts and cur_ts:
      prev_dt_str = prev_ts.replace("Z", "+00:00")
      cur_dt_str = cur_ts.replace("Z", "+00:00")
      prev_dt = datetime.fromisoformat(prev_dt_str)
      cur_dt = datetime.fromisoformat(cur_dt_str)
  ```

- **Impact:** `_query_window` uses a `RealDictCursor`, so `timestamp` is a `datetime`, not a string. `datetime.replace("Z", "+00:00")` raises `TypeError`, which the broad `except Exception: continue` swallows. Reproduced: with datetime timestamps the per-ATM out-of-order branch never fires (only the unrelated global "malformed Prometheus" branch fires, with `atm_id=None`); with ISO strings it fires correctly. All A7 unit tests use strings (`test_anomaly_detector.py:586-611`), so the production path is uncovered.
- **Fix:** Normalise with a helper that handles `datetime`/`str` (as `a3_detection` already does at lines 318-325), and add a datetime-based A7 test.

### [HIGH] F-16 — SageMaker cross-check sends the wrong feature semantics, blocks the poll loop, and its prediction is discarded

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:373-433`, `backend/src/anomaly_detection/ml/ml_detector.py:911-922`
- **Category:** ml-correctness / runtime
- **Severity:** High
- **Evidence:**

  ```python
  sm_result = self._sagemaker_predict(global_features)
  if sm_result is not None:
      raw = sm_result.get("raw_prediction", "").strip()
      log.info("SageMaker cross-check: %s | ...", raw, ...)
  ```

- **Impact:** The local model is trained on per-ATM 60s vectors; the endpoint receives `global_features`, i.e. all ATMs aggregated over 600s and **unscaled** (the scaler is only applied locally). The response is logged as an opaque string and never parsed or compared to the local prediction, so the "cross-check" cannot detect disagreement. The call is synchronous with a 60s read timeout inside the Kafka poll loop, while the detection lock TTL is `max(ANOMALY_INTERVAL_S, 5)` (typically 30s) — a slow endpoint lets the lock expire mid-sweep and a second consumer run duplicate detection.
- **Fix:** Send the same per-entity scaled vector the local model uses, parse `raw_prediction` and compare to the local label (emit a metric/alert on mismatch), gate on a shared acceptability criterion, and run the call off the poll loop or raise the lock TTL above the worst-case call time.

### [MEDIUM] F-17 — `_ingestion_errors_in_window` swallows all DB errors with no log

- **Location:** `backend/src/anomaly_detection/anomaly_detector.py:70-105`
- **Category:** error-handling
- **Severity:** Medium
- **Evidence:**

  ```python
  except Exception:
      pass
  finally:
      ...
  return errors
  ```

- **Impact:** A connection/pool failure, permission error, or schema drift silently returns an empty list, so A7 ingestion-error detection reports "no anomalies" with no signal that it never ran. The test `test_ingestion_errors_window` asserts the empty result as correct, locking in the silence.
- **Fix:** Log the exception at `warning`/`error` (with the window bounds) and return a distinguishable error state; do not treat a failed query as "no errors".

### [MEDIUM] F-18 — S3 model download writes directly to final paths; a partial failure leaves a mixed artifact set

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:345-371`
- **Category:** reliability
- **Severity:** Medium
- **Evidence:**

  ```python
  for filename in required_files:
      key = f"{prefix}{filename}"
      local_path = ARTIFACT_DIR / filename
      s3.download_file(bucket, key, str(local_path))
      log.info("Downloaded %s ...", filename)
  ```

- **Impact:** Files are downloaded one-by-one into the live artifact directory. If the download fails midway, the next `_load_models` sees a new scaler with an old IF/XGB (or vice versa), and the stale guard (F-05) may accept the mix. The `except` logs and continues, then the caller retries `_load_models` on the mixed set. `boto3.client("s3")` uses default timeouts/retries, so startup can hang.
- **Fix:** Download to a temporary directory, validate counts/checksums, then `os.replace` the whole set (or use a versioned directory + pointer file). Add explicit `Config(connect_timeout, read_timeout, retries)`.

### [MEDIUM] F-19 — OTEL collector has no `batch` processor, `memory_limiter`, or health extension

- **Location:** `backend/otel-collector-config.yaml:13-21`
- **Category:** observability
- **Severity:** Medium
- **Evidence:**

  ```yaml
  exporters:
    otlphttp:
      endpoint: http://jaeger:4318
  service:
    pipelines:
      traces:
        receivers: [otlp]
        exporters: [otlphttp]
  ```

- **Impact:** Each incoming span batch is forwarded straight to Jaeger with no batching, adding per-request network overhead and backpressure under load. No `memory_limiter` means a Jaeger slowdown or a span burst can grow the collector's queue/memory until OOM. No `health_check` extension means container orchestration cannot distinguish a wedged collector from a healthy one.
- **Fix:** Add `processors: [memory_limiter, batch]` (memory_limiter before batch, with `check_interval`/`limit_mib`) and `extensions: [health_check]`; reference them in the pipeline and `service.extensions`.

### [MEDIUM] F-20 — Class-balanced sample weights plus a fixed 0.70 confidence threshold produce uncalibrated decisions

- **Location:** `backend/src/anomaly_detection/ml/train.py:389-402`, `backend/src/anomaly_detection/ml/ml_detector.py:57`, `backend/src/anomaly_detection/ml/ml_detector.py:709`
- **Category:** ml-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  normal_count = class_counts.get("NORMAL", 1)
  sample_weights = np.array(
      [normal_count / max(class_counts.get(lb, 1), 1) for lb in label_strings]
  )
  ...
  if label != "NORMAL" and confidence >= CONFIDENCE_THRESHOLD:
  ```

- **Impact:** Inverse-frequency weighting on a heavily imbalanced dataset (NORMAL dominates) inflates predicted probabilities for rare A-classes. A hard 0.70 threshold on those probabilities is not a 70% precision guarantee; it will pass many false positives. There is no calibration step (Platt/isotonic) and no validation that the threshold achieves a target precision/recall. `CONFIDENCE_THRESHOLD` is not configurable.
- **Fix:** Calibrate probabilities on a held-out split (or choose the threshold from the precision/recall curve) and derive `CONFIDENCE_THRESHOLD` from data; make it an env/artifact value.

### [MEDIUM] F-21 — Every successful training run is promoted to `champion` with no quality gate

- **Location:** `backend/src/anomaly_detection/ml/train.py:748-788`
- **Category:** ml-correctness / reliability
- **Severity:** Medium
- **Evidence:**

  ```python
  xgb_reg = mlflow.register_model(xgb_uri.model_uri, XGB_MODEL_NAME, await_registration_for=30)
  ...
  client.set_registered_model_alias(XGB_MODEL_NAME, "champion", version=str(xgb_reg.version))
  ```

- **Impact:** A run trained on a thin/malformed window set (the code only warns below 10 normal windows) or with degraded macro-F1 silently becomes the champion. There is no comparison against the current champion's metrics, no minimum-sample gate, and no canary/shadow step. Combined with F-05 (artifacts are read from the local directory), a bad retrain also overwrites the committed artifacts.
- **Fix:** Gate promotion on minimum sample counts and metric thresholds versus the current champion; register without moving the alias unless the gate passes (or require an explicit promotion step).

### [MEDIUM] F-22 — IF feature selection and grid search leak holdout information

- **Location:** `backend/src/anomaly_detection/ml/train.py:538-559`, `backend/src/anomaly_detection/ml/train.py:594-604`
- **Category:** ml-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  clf, cv_mean, cv_std, macro_f1, temporal_f1 = _train_and_evaluate_xgb(...)
  if_feature_indices, _if_feature_names = _select_if_features(clf)
  ...
  X_normal_tr, X_normal_val = train_test_split(
      X_normal_scaled_if, test_size=0.2, random_state=42
  )
  ```

- **Impact:** `_select_if_features` uses feature importances from the champion refit on all windows (including the temporal holdout), so IF feature selection has seen holdout labels. The IF grid search then uses a random split of overlapping normal windows, so adjacent near-duplicate windows land in both grid-train and grid-validation, inflating the tuning objective. Neither leaks labels into the final shipped IF fit, but both make the reported IF quality optimistic.
- **Fix:** Select IF features using importances from the train-split-only model, and use a chronological split for the grid search (or group by non-overlapping window ranges).

### [MEDIUM] F-23 — `_query_window` has no upper time bound or `LIMIT`; fallback re-queries and discards the first result

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:479-510`
- **Category:** runtime
- **Severity:** Medium
- **Evidence:**

  ```python
  WHERE timestamp >= %s
  ORDER BY timestamp ASC
  ```

- **Impact:** The query returns every row at/after `window_start`, including future-dated rows (clock skew, backfills) and with no row cap. Under a data spike this can pull a very large result set into memory each 30s cycle. When fewer than 5 rows are returned, the entire 3600s window is queried again, doubling DB load. `window_end` is returned but never used in SQL.
- **Fix:** Add `AND timestamp <= %s` (`now`) and a sensible `LIMIT`; reuse the first result if it already contains the fallback range, or query the wider window once.

### [MEDIUM] F-24 — `detected_at` is persistence time, not the incident/window time

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:577-601`
- **Category:** ml-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  INSERT INTO anomalies (... detected_at ...)
  VALUES (%s, ...)
  ...
  (datetime.now(timezone.utc), anomaly_type, ...)
  ```

- **Impact:** An anomaly derived from a 600s window (or the 3600s fallback) is timestamped when the sweep ran, not when the event occurred. The `detected_at` field is used by `_is_active` debouncing, dashboard ordering, and the unique constraint, so backfilled/late sweeps produce out-of-order incidents and incorrect debounce windows. Heuristic anomalies already carry `detected_at` from the row; the ML path discards it.
- **Fix:** Pass the window/event timestamp into `_save_anomaly` and store that; keep a separate `created_at` for persistence if needed.

### [MEDIUM] F-25 — `eval_external` crashes on an unseen label and does not validate feature compatibility

- **Location:** `backend/src/anomaly_detection/ml/eval_external.py:42-69`
- **Category:** ml-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  y_true = le.transform([lb if lb is not None else "NORMAL" for lb in labels])
  ...
  scores = iso.score_samples(scaler.transform(X)[:, idx])
  ```

- **Impact:** If the external dataset contains an A-class the champion encoder never saw (e.g. trained without A6), `le.transform` raises `ValueError` and the whole evaluation aborts. `X` is built from the current `extract_features`; if the code's feature count has drifted from the artifacts, `scaler.transform`/`clf.predict` raise with no helpful message. Neither is caught, so the failure is a stack trace rather than a clear "incompatible artifacts/dataset" error.
- **Fix:** Intersect/validate label sets and report unseen labels instead of crashing; assert `X.shape[1] == scaler.n_features_in_ == clf.n_features_in_ == len(feature_names)` before scoring.

### [MEDIUM] F-26 — `getattr(scaler, "n_features_in_", n_expected)` lets a scaler without the attribute bypass validation

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:280-282`
- **Category:** ml-correctness / runtime
- **Severity:** Medium
- **Evidence:**

  ```python
  n_expected = FEATURE_COUNT
  n_actual = getattr(self._scaler, "n_features_in_", n_expected)
  if n_actual != n_expected:
  ```

- **Impact:** A scaler from a different library/version (or a custom object) without `n_features_in_` is treated as matching, so inference proceeds and fails later inside `transform`/`predict` (which, per F-04, can abort the cycle). The default should fail closed, not open.
- **Fix:** `n_actual = getattr(self._scaler, "n_features_in_", None)`; treat `None` as invalid.

### [MEDIUM] F-27 — Inference metrics are logged outside the run/into an implicit run

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:844-866`
- **Category:** observability
- **Severity:** Medium
- **Evidence:**

  ```python
  mlflow.log_metric("rows_processed", len(rows))
  mlflow.log_param("window_seconds", WINDOW_SECONDS)
  mlflow.log_param("models_loaded", self._loaded)
  with mlflow.start_run(run_name=f"inference_...", nested=True):
      mlflow.log_metric("ml_ensemble_anomalies", ...)
  ```

- **Impact:** The first three calls run before `start_run`. On the installed MLflow (3.15.1) they create/attach to an implicit run rather than the nested inference run (verified: `log_metric` with no active run succeeds and leaves an `ActiveRun`). Per-cycle metrics are therefore split between an implicit parent and a nested child, and repeated `log_param` calls on the same implicit run can raise on the second cycle (swallowed by the outer `except`), silently disabling the remaining logging. Either way, the inference metrics are not reliably grouped per cycle.
- **Fix:** Move all `log_metric`/`log_param` calls inside the `with mlflow.start_run(...)` block and pass `nested=False` (or wrap the whole detector in one parent run).

### [MEDIUM] F-28 — Per-cycle INFO logs from the SageMaker path; no inference latency/score metrics

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:390`, `backend/src/anomaly_detection/ml/ml_detector.py:419`, `backend/src/anomaly_detection/ml/ml_detector.py:917-922`
- **Category:** observability
- **Severity:** Medium
- **Evidence:**

  ```python
  log.info("SageMaker endpoint configured: %s", endpoint)
  ...
  log.info("SageMaker inference complete for endpoint %s", endpoint)
  ```

- **Impact:** Two INFO lines per 30s cycle (plus the cross-check summary) add steady log noise even when the endpoint is a cross-check only. Conversely, there are no metrics for inference latency, feature-extraction failures, per-entity skip counts, or XGB/IF score distributions, so degradation is invisible until anomalies change.
- **Fix:** Demote per-call lines to DEBUG and emit counters/histograms (entities scored/skipped, score percentiles, inference duration) on the `atm.detect` span or via the metrics pipeline.

### [MEDIUM] F-29 — Tracing bootstrap marks itself configured before it succeeds and never flushes

- **Location:** `backend/src/observability/tracing.py:74-85`, `backend/src/observability/tracing.py:125-143`
- **Category:** observability
- **Severity:** Medium
- **Evidence:**

  ```python
  global _configured
  if _configured:
      return
  _configured = True
  resource = Resource.create(...)
  provider = TracerProvider(resource=resource)
  ```

- **Impact:** If `Resource.create`, provider construction, or an instrumentor's `instrument()` raises after `_configured = True`, the process can never retry setup and runs untraced with no error. `BatchSpanProcessor` is never `shutdown()`/`force_flush()`ed, so short-lived processes (training, upload script, one-shot jobs) drop buffered spans. The `root.addFilter` fallback (line 142) does not fire for records propagated from child loggers, so trace-id injection silently does nothing when no handler existed at setup time.
- **Fix:** Set `_configured = True` only after successful configuration (or track a separate `_failed` state); register an `atexit`/lifespan `provider.shutdown()`; attach the filter to a handler or wrap `logging.setLogRecordFactory` so propagated records are covered.

### [MEDIUM] F-30 — Auto-instrumentors capture full request URLs with no attribute scrubbing (needs verification)

- **Location:** `backend/src/observability/tracing.py:87-89`
- **Category:** observability / security
- **Severity:** Medium
- **Evidence:**

  ```python
  RedisInstrumentor().instrument()
  Psycopg2Instrumentor().instrument()
  RequestsInstrumentor().instrument()
  ```

- **Impact:** `RequestsInstrumentor` records `http.url` including query strings; if any outbound call carries API keys/tokens or PII in the URL/params (LLM providers, auth callbacks), those land in span attributes exported to Jaeger. No `SpanProcessor`/`AttributeLimits` scrubbing or redaction is configured here. Needs verification against the actual outbound call sites, which are outside this file.
- **Fix:** Add a span processor that redacts/strips sensitive query parameters and known headers, or configure instrumentation to exclude URL query capture; verify with a captured trace.

### [MEDIUM] F-31 — Pub/Sub helper can fail on non-JSON-serialisable payloads and is not atomic

- **Location:** `backend/src/alerts/pubsub.py:43-52`
- **Category:** reliability
- **Severity:** Medium
- **Evidence:**

  ```python
  message = json.dumps(anomaly_data)
  client.publish(ANOMALY_CHANNEL, message)
  ...
  client.zincrby(ATM_RANK_KEY, 1, atm_id)
  client.expire(ATM_RANK_KEY, ATM_RANK_TTL_SECONDS, nx=True)
  ```

- **Impact:** Any caller passing a `datetime`/`Decimal`/numpy scalar raises `TypeError` inside `json.dumps`, is caught by the broad `except`, and the alert is dropped with only a warning. The score increment and TTL are separate round-trips (see F-09), so the leaderboard can diverge from published events.
- **Fix:** Serialise with `default=str` (or accept only already-encoded payloads), and pipeline `zincrby` + `expire` in one `transaction`/`pipeline`.

### [MEDIUM] F-32 — `a5_detection` treats a genuine 0.0 success rate as missing

- **Location:** `backend/src/anomaly_detection/anomaly_detector.py:507-517`
- **Category:** ml-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  sr = _as_float(
      _payload_get(r, "transaction_success_rate")
      or _payload_get(r, "success_rate")
      or r.get("success_rate")
  )
  ```

- **Impact:** `0.0` is falsy, so a total outage (`transaction_success_rate = 0`) falls through to the next key and ends up `None`; the A5 explanation loses the strongest evidence of a success-rate drop. The same `or` pattern is used for `response_time_ms` (line 508-512), so a legitimate `0` is also discarded.
- **Fix:** Use explicit `is not None` checks (as the rest of the module does for `_as_float` inputs) instead of truthiness for numeric fields.

### [MEDIUM] F-33 — `a3_detection` treats any FATAL-defined event as an OOM event

- **Location:** `backend/src/anomaly_detection/anomaly_detector.py:289-300`
- **Category:** ml-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  if src == "TERMINAL_HANDLER" and (
      r.get("event_type") in ("OOM_ERROR", "OutOfMemoryError")
      or r.get("severity") == "FATAL"
  ):
      pod = _payload_get(r, "pod_name") or r.get("component") or "unknown"
  ```

- **Impact:** Any FATAL terminal-handler event (crash, assertion, config error) registers the pod as an "OOM pod"; if heap usage happened to rise, A3 fires with a misleading "JVM memory leak" diagnosis. This dilutes the A3 signal and can page the wrong runbook.
- **Fix:** Require an explicit OOM event/`OutOfMemoryError` in the message or `error_detail`, or key A3 off OOM events only; keep FATAL as a separate signal.

### [MEDIUM] F-34 — A2 requires only one `CASSETTE_EMPTY` while the docstring says two; the test enforces the mismatch

- **Location:** `backend/src/anomaly_detection/anomaly_detector.py:196-201`, `backend/src/anomaly_detection/anomaly_detector.py:248-251`
- **Category:** ml-correctness / standards
- **Severity:** Medium
- **Evidence:**

  ```python
  """Fires when hardware reports >=2 CASSETTE_EMPTY events ..."""
  ...
  if st["empty"] >= 1 and (
      st["kafka_oos"] or (st["kafka_dispense_error"] and st["kafka_trtps_zero"])
  ):
  ```

- **Impact:** A single cassette-empty event plus a transient Kafka "Out of Service" is enough to declare cash exhaustion and dispatch a replenishment crew. The test `test_anomaly_detector.py:170-190` asserts this one-event behaviour, so the discrepancy is invisible to CI. Either the threshold regressed or the docstring is stale; the test should pin the intended contract.
- **Fix:** Decide the intended threshold and align code, docstring, and test (restore `>= 2` if the guide requires it).

### [MEDIUM] F-35 — `_temporal_split` yields an empty train mask when timestamps are tied/too close, then `clf.fit` gets an empty set

- **Location:** `backend/src/anomaly_detection/ml/train.py:212-229`, `backend/src/anomaly_detection/ml/train.py:439-441`
- **Category:** ml-correctness / error-handling
- **Severity:** Medium (needs verification on real data)
- **Evidence:**

  ```python
  cutoff = np.quantile(epoch, train_frac)
  train_mask = epoch + WINDOW_SECONDS <= cutoff
  test_mask = epoch >= cutoff
  ...
  X_tr, y_tr = X_all[train_mask], y[train_mask]
  clf.fit(X_tr, y_tr, sample_weight=w_tr)
  ```

- **Impact:** If all windows fall within one 60s span (short generator run, single ATM) the quantile cutoff is near the minimum, `train_mask` is empty, and `clf.fit` raises inside `train()`. There is no guard. The unit test `test_tied_timestamps_do_not_crash` only exercises `_temporal_split`, not the downstream fit.
- **Fix:** If `train_mask.sum() == 0` (or `< n_classes`), fall back to a random stratified split or abort with a clear "not enough temporal data" error before fitting.

### [MEDIUM] F-36 — Upload script has no error handling, timeouts, or deterministic packaging

- **Location:** `backend/src/scripts/upload_sagemaker_model.py:41-54`, `backend/src/scripts/upload_sagemaker_model.py:84-90`
- **Category:** error-handling / reliability
- **Severity:** Medium
- **Evidence:**

  ```python
  tar_path = os.path.join(output_dir, "model.tar.gz")
  with tarfile.open(tar_path, "w:gz") as tar:
      tar.add(xgb_model_path, arcname="xgboost-model")
  ```

- **Impact:** `boto3.client("s3")` is created with default timeouts/retries, so a hung S3 call blocks the operator indefinitely. Any download/convert/upload exception produces a raw stack trace with no remediation context, and because `tarfile` records the current mtime, retries produce different bytes for the same model (defeating any hash-based idempotency or change detection).
- **Fix:** Add explicit `Config(connect_timeout, read_timeout, retries)`; wrap each step with a clear error message; set `tarinfo.mtime = 0` (and stable uid/gid/mode) for reproducible archives.

### [MEDIUM] F-37 — Model artifacts live in the source tree and are loaded from a possibly read-only package directory

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:54`, `backend/src/anomaly_detection/ml/train.py:64`, `backend/src/anomaly_detection/ml/artifacts/`
- **Category:** runtime / reliability
- **Severity:** Medium
- **Evidence:**

  ```python
  ARTIFACT_DIR = Path(__file__).parent / "artifacts"
  ```

- **Impact:** Inference, S3 download, and training all write into the installed package directory. In a read-only container image (a common production posture) the S3 download path fails silently (caught and logged), and a retrain cannot persist. Committed `.joblib` files also mean the code and model can drift independently, with only the scaler-count guard (F-05) detecting it.
- **Fix:** Use a configurable, writable `MODEL_DIR` (e.g. `/var/lib/laad/models` or `/tmp`) with a version/manifest file; mount it read-write or pre-bake artifacts at build time and disable runtime writes.

### [LOW] F-38 — Dead code: `_attribution_for` and `RollingBaseline.compute_baseline_features` are unused in production

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:187-206`, `backend/src/anomaly_detection/ml/ml_detector.py:435-462`
- **Category:** standards
- **Severity:** Low
- **Evidence:**

  ```python
  def compute_baseline_features(self, features: np.ndarray) -> np.ndarray:
      ...
  def _attribution_for(self, anomaly_type: str, rows: list[dict]) -> str | None:
      ...
  ```

- **Impact:** Both are exercised only by tests (`test_ml_detector.py:624-695`, `:794-802`), so the suite gives coverage for code no user path reaches. `_attribution_for`'s entity-resolution logic is therefore not applied anywhere, which may be why ML anomalies can be attributed to `None`.
- **Fix:** Remove the dead code and its tests, or wire `_attribution_for` into the ML/heuristic save path if entity attribution is actually wanted.

### [LOW] F-39 — `assert FEATURE_COUNT == len(FEATURE_NAMES)` is tautological

- **Location:** `backend/src/anomaly_detection/ml/feature_engineering.py:84-87`
- **Category:** standards / test-gap
- **Severity:** Low
- **Evidence:**

  ```python
  FEATURE_COUNT = len(FEATURE_NAMES)
  assert FEATURE_COUNT == len(FEATURE_NAMES), (
      f"Expected {len(FEATURE_NAMES)} features, got {FEATURE_COUNT}"
  )
  ```

- **Impact:** The name is derived from the same list, so the assertion can never fail. The module docstring instructs maintainers to keep "the FEATURE_COUNT constant" in sync, but there is no such independent constant; the guard against adding a feature without updating consumers does not exist here (F-05 is the only real guard).
- **Fix:** Delete the tautology, or pin an explicit expected literal (`_EXPECTED_FEATURE_COUNT = 48`) and assert against it so an accidental add/remove is caught.

### [LOW] F-40 — Double `_iso` call per entity (`predict` + `score_samples`)

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:691-696`
- **Category:** runtime
- **Severity:** Low
- **Evidence:**

  ```python
  is_anomaly = self._iso.predict(features_if)[0] == -1
  if not is_anomaly:
      continue
  if_score = float(self._iso.score_samples(features_if)[0])
  ```

- **Impact:** Two tree traversals per entity per cycle. More importantly, `predict` and `score_samples` can disagree near the contamination threshold, and the code trusts one then reports the other.
- **Fix:** Call `score_samples` once and derive the anomaly flag from the calibrated threshold (see F-11).

### [LOW] F-41 — `_query_window` fallback doubles DB work even when the primary window already returned usable rows

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:493-510`
- **Category:** runtime
- **Severity:** Low
- **Evidence:**

  ```python
  if len(rows) < 5:
      fallback_start = now - timedelta(seconds=FALLBACK_WINDOW_SECONDS)
      with get_cursor() as cur:
          cur.execute("""SELECT ... WHERE timestamp >= %s ...""", (fallback_start,))
  ```

- **Impact:** On low-traffic periods every cycle issues a second, wider query and throws away the first result. With a 3600s window and no `LIMIT` (F-23) this is repeated DB load for no benefit when the first query was empty for a legitimate reason.
- **Fix:** Fetch the wider window once when the primary is sparse, or cache the result; add an upper bound/LIMIT.

### [LOW] F-42 — `window_end` is computed and returned but never used as a filter

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:476-512`
- **Category:** runtime
- **Severity:** Low
- **Evidence:**

  ```python
  now = datetime.now(timezone.utc)
  window_end = now
  window_start = now - timedelta(seconds=window_seconds)
  ...
  return rows, window_start, window_end
  ```

- **Impact:** The heuristic A7 ingestion-error query uses `window_start`/`window_end` correctly (`anomaly_detector.py:73-79`), but the row query itself has no upper bound, so future-dated rows are included while the downstream `window_end` implies they were not. This is a latent inconsistency if backfill/clock skew occurs.
- **Fix:** Apply `AND timestamp <= %s` with `window_end` in the row query.

### [LOW] F-43 — Duplicate `timedelta` import inside a method; redundant `_loaded` assignment

- **Location:** `backend/src/anomaly_detection/ml/ml_detector.py:522`, `backend/src/anomaly_detection/ml/ml_detector.py:304`
- **Category:** standards
- **Severity:** Low
- **Evidence:**

  ```python
  def _is_active(self, anomaly_type: str, atm_id: str | None) -> bool:
      from datetime import timedelta
  ```

- **Impact:** `timedelta` is already imported at module scope (line 37), and `_load_models` sets `self._loaded = True` in addition to returning `True` (the caller then assigns it again). Harmless, but it obscures the single source of truth for `_loaded`.
- **Fix:** Remove the local import and the internal `self._loaded = True` assignment.

### [NIT] F-44 — `RollingBaseline` tests use 47-wide vectors while `FEATURE_COUNT` is 48

- **Location:** `backend/tests/unit/test_ml_detector.py:767-802`
- **Category:** test-gap
- **Severity:** Nit
- **Evidence:**

  ```python
  feat = np.zeros(47, dtype=np.float32)
  ...
  base = np.array([100.0] * 47, dtype=np.float32)
  ```

- **Impact:** `RollingBaseline` is feature-count agnostic so the tests pass, but the stale 47 hides the fact that the suite never exercises a real 48-feature vector through the baseline. The same tests would pass if a 47th feature were accidentally added/removed elsewhere.
- **Fix:** Use `FEATURE_COUNT` (imported at line 23) instead of the literal 47.

### [NIT] F-45 — Test suite locks in the permanent-dedupe and zero-subscriber behaviours as correct

- **Location:** `backend/tests/unit/test_anomaly_ml_telemetry_coverage.py:474-500`, `backend/tests/unit/test_pubsub_alerts.py:14-31`
- **Category:** test-gap
- **Severity:** Nit
- **Evidence:**

  ```python
  cur.fetchone.side_effect = [{"1": 1}, None]   # one "already exists" → n == 1
  ...
  mock_client.publish.return_value = 1
  assert result is True
  ```

- **Impact:** These tests encode F-07 (permanent suppression) and F-09 (success regardless of delivery) as desired behaviour, so a future fix would look like a regression. No test asserts that a recurring incident after the dedupe window is stored, or that `publish_anomaly` reports no-subscriber delivery failures.
- **Fix:** Update the tests to assert the intended contract (time-bounded dedupe, subscriber-aware return) when the corresponding fixes land.
