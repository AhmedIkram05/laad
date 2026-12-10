> **Historical snapshot — not current state.** Audit dated 2026-12-03; several findings (e.g. seeded admin/admin, default JWT secret) describe code that has since been fixed. Retained as a record; see README.md for current state.

# Audit 02 — RAG / MCP / LLM

## Summary

58 findings: **4 Critical, 15 High, 31 Medium, 8 Low**. The highest-risk areas are anomaly-taxonomy routing (retrieval filters the wrong class), the agentic evidence pipeline (vector distance is dropped, so retrieval confidence pins at 1.0 and citation-free answers score grounding 1.0), and unauthenticated MCP tools that expose arbitrary per-ATM DB reads. Evaluation credibility is also affected: 22/50 golden items contradict the planner, calibration runs only on positive reference answers, and the RAGAS report renders empty per-category tables.

---

## Findings

### [Critical] F-01 — Anomaly-type keyword map uses a different taxonomy than the platform

- **Location:** `backend/src/rag/utils.py:262` (map), `backend/src/mcp/tools/knowledge.py:8` (canonical classes)
- **Category:** data-correctness
- **Severity:** Critical
- **Evidence:**

  ```python
  # utils.py — used by router + agent tool args
  "network timeout": "A1", "cassette": "A2", "jvm memory": "A3",
  "oom": "A3", "restart": "A4", "response time": "A5", "os memory": "A6",
  # knowledge.py — the platform's actual classes
  "A1": Hardware, "A2": Software Crash, "A3": Network,
  "A4": Cash Management, "A5": Security, "A6": Configuration Drift
  ```

- **Impact:** `_extract_anomaly_type_from_query()` drives the Chroma `_anomaly_tag` filter and the `query_anomalies(anomaly_type=...)` tool argument. Queries about network/cassette/JVM/OOM/restart are filtered to the wrong class. Confirmed in the committed eval cache: query 2 (“network timeout…”) recorded `anomaly_type: 'A1'` while the dataset, `knowledge.py`, and the golden set all define network as **A3**. Retrieval returns hardware chunks or nothing; answers degrade silently.
- **Fix:** Replace the map with the canonical taxonomy (network→A3, cassette/dispense→A4, OOM/crash→A2, restart→A2, response-time→A3/A5 per product definition) and add a golden test asserting `_extract_anomaly_type_from_query("network timeout") == "A3"`.

### [Critical] F-02 — MCP server exposes unauthenticated DB/vector tools with no tenant scoping

- **Location:** `backend/src/mcp/server.py:15`, `backend/src/mcp/server.py:29`, `backend/src/mcp/tools/structured.py:34`, `backend/src/rag/agent.py:56`
- **Category:** security
- **Severity:** Critical
- **Evidence:**

  ```python
  mcp = FastMCP("laad", host="0.0.0.0", port=8001)   # no auth
  ...
  mcp.run(transport="streamable-http" ...)
  # structured.py: every tool accepts caller-chosen ids with no authorization
  def query_anomalies(atm_id: str | None = None, ...):
      if atm_id: where.append("atm_id = %s")
  ```

- **Impact:** Any host that can reach the MCP port can read every ATM's anomalies, events, metrics and raw log chunks; `get_anomaly(id)` returns any row. The agent's only “scope” is a system-prompt sentence; the LLM chooses tool args, so a successful prompt injection (e.g. hostile log text) can query another ATM, enumerate `get_anomaly` ids, or dump fleet metrics. The guardrail test passes a scripted `atm_id`, so it does not exercise this.
- **Fix:** Authenticate the MCP transport (bearer/mTLS on the private network) and enforce scope inside the tool layer: bind a session `atm_id` and reject/clamp foreign ids; drop the unrestricted `get_anomaly`/`compare_atms` from the agent toolset unless explicitly authorized.

### [Critical] F-03 — Agent/hybrid evidence drops vector distance, so retrieval confidence is always ~1.0

- **Location:** `backend/src/mcp/tools/vector.py:46`, `backend/src/rag/agent.py:631`, `backend/src/rag/uncertainty.py:185`
- **Category:** data-correctness
- **Severity:** Critical
- **Evidence:**

  ```python
  # vector.py returns no "distance"
  {"text": c.text, "chunk_id": c.chunk_id, "atm_id": c.atm_id,
   "timestamp": c.timestamp, "confidence_score": c.confidence_score}
  # agent.fuse_evidence defaults distance to 0
  distance=float(c.get("distance", 0.0) or 0.0),
  # uncertainty: distance_score = 1 - avg_distance
  distance_score = max(0.0, 1.0 - avg_distance)
  ```

- **Impact:** Every agentic/hybrid chunk enters `fuse_evidence` with `distance=0.0`, so `compute_retrieval_confidence` returns `1.0 + count_bonus + diversity_bonus` (clamped to 1.0) regardless of relevance. This signal carries weight 0.30 in the final confidence fusion and is the only signal when self-consistency/verbalized confidence are disabled, so the gate systematically over-reports confidence and under-escalates.
- **Fix:** Return `distance` from `search_knowledge` (and any chunk-producing tool), or recompute cosine distance in `fuse_evidence`; add a test where an irrelevant chunk yields retrieval confidence < 0.5.

### [Critical] F-04 — Answers that cite nothing get `grounding_score = 1.0` and skip the D13 retry

- **Location:** `backend/src/rag/generator.py:256`, `backend/src/rag/agent.py:848`
- **Category:** data-correctness
- **Severity:** Critical
- **Evidence:**

  ```python
  cited = _extract_entities(answer)
  total_claims = sum(len(v) for v in cited.values())
  if total_claims == 0:
      return 1.0          # no citations == perfectly grounded
  ...
  if result["grounding_score"] < config.agent_grounding_retry_threshold:
  ```

- **Impact:** A hallucinated or generic answer with no ATM id/error code/anomaly tag is scored as fully grounded; the grounding weight (0.20) inflates fused confidence and the D13 re-retrieval never fires. The unit test `test_no_claims` asserts this behavior (`test_rag_generator_agentic.py:118-123`), baking the bug in.
- **Fix:** Return a neutral/low score (e.g. `None`, or 0.5 penalised by context coverage) when no entities are cited, and treat `None` as “retry eligible” rather than “perfect”; update the test to expect non-1.0.

### [High] F-05 — Prompt sanitization only affects retrieval/cache; raw query and unsanitized retrieved text reach the LLM

- **Location:** `backend/src/rag/router.py:474`, `backend/src/rag/router.py:558`, `backend/src/rag/router.py:613`, `backend/src/rag/generator.py:1049`
- **Category:** llm-safety
- **Severity:** High
- **Evidence:**

  ```python
  sanitized_query = sanitize_query(request.query)
  ...
  return await asyncio.to_thread(_run_legacy_query, query=request.query, ...)
  ...
  result = await run_agent_query(query=request.query, ...)
  # generator._build_context: chunk text concatenated verbatim
  context_parts.append(f"[Log Entry {i}]:\n{truncated_text}\n")
  ```

- **Impact:** `sanitize_query` is a weak denylist, and it is only applied to the retrieval string and cache key. The generator and the agent receive `request.query` verbatim, and retrieved chunks/rows (untrusted log content) are inserted into the prompt with no delimiters or injection filtering. The guardrail tests only assert that a *fake* generator's fixed output does not contain “PWNED”; they never exercise the real model, so they prove nothing about actual injection resistance.
- **Fix:** Pass the sanitized (or a hardened) query to every LLM entry point, wrap retrieved evidence in explicit data-only delimiters, and add a real-model or deterministic guard that strips/neutralises instruction-like evidence before generation.

### [High] F-06 — `/agent` endpoint blocks the event loop on Redis and Postgres

- **Location:** `backend/src/rag/router.py:598`, `backend/src/rag/router.py:633`
- **Category:** concurrency
- **Severity:** High
- **Evidence:**

  ```python
  _check_rate_limit(user_key)                 # sync Redis pipeline
  cached = get_cached_response(cache_key)     # sync Redis get
  ...
  user_id = _get_user_id_from_username(user_key)   # sync Postgres
  query_id = _save_query_history(...)              # sync Postgres
  _save_agent_trace(query_id, ...)                 # sync Postgres
  set_cached_response(cache_key, result)           # sync Redis
  ```

- **Impact:** These are `async def` handlers, so every DB/Redis round-trip runs on the event loop and stalls all concurrent requests. `test_rag_event_loop_offload.py` covers `/query`, stats, champion persistence and `_generate`, but not `/agent`, giving false confidence that the async surface is offloaded.
- **Fix:** Wrap the four `/agent` persistence/cache calls in `asyncio.to_thread` (as `/query` does) and extend the offload test to assert the `/agent` handler runs them off the main thread.

### [High] F-07 — Invalid `REDIS_CACHE_TTL` crashes config import

- **Location:** `backend/src/rag/config.py:157`
- **Category:** resource
- **Severity:** High
- **Evidence:**

  ```python
  self.redis_host: str = os.getenv("REDIS_HOST", "localhost")
  try:
      self.redis_port: int = int(os.getenv("REDIS_PORT", "6379"))
  except (ValueError, TypeError):
      ...
  self.cache_ttl: int = int(os.getenv("REDIS_CACHE_TTL", "300"))  # unguarded
  ```

- **Impact:** `RAGConfig` is instantiated at module import (`config = RAGConfig()`), so a typo like `REDIS_CACHE_TTL=5m` raises `ValueError` during application startup, taking down the whole API. Every other numeric env var is guarded except this one.
- **Fix:** Move `cache_ttl` into the guarded numeric block (or wrap it in its own try/except defaulting to 300) and add a config test for a non-numeric TTL.

### [High] F-08 — OpenRouter-only deployments cannot run the agentic path

- **Location:** `backend/src/rag/config.py:168`, `backend/src/rag/agent.py:449`, `backend/src/rag/agent.py:764`
- **Category:** api-contract
- **Severity:** High
- **Evidence:**

  ```python
  @property
  def is_configured(self) -> bool:
      return bool(self.llm_api_key)          # W&B key only
  ...
  return ChatOpenAI(model=..., api_key=config.llm_api_key,
                    base_url=config.llm_base_url)   # W&B only
  if not config.is_configured:
      return {"error": "No LLM providers configured..."}
  ```

- **Impact:** `llm_client` explicitly supports OpenRouter fallback, but `run_agent_query` refuses to run and `_chat_model` builds a W&B-only client. A deployment with only `OPENROUTER_API_KEY` (a documented, supported configuration) gets an immediate “No LLM providers configured” error on `/agent` and champion routing, even though the legacy path works.
- **Fix:** Make `is_configured` consider `resolve_openrouter_key()`, and build the agent chat model from the same provider-selection logic as `LLMClient` (or raise a precise “OpenRouter key present but agent model not configured” error).

### [High] F-09 — `/agent` cache key omits `top_k`/`include_trace`; a trace-less result poisons the entry

- **Location:** `backend/src/rag/router.py:604`, `backend/src/rag/router.py:648`
- **Category:** data-correctness
- **Severity:** High
- **Evidence:**

  ```python
  cache_key = f"rag:agent:{request.mode}:{atm_id or 'none'}:{sanitized_query}"
  ...
  if not request.include_trace:
      result.pop("agent_trace", None)
  set_cached_response(cache_key, result)
  ```

- **Impact:** A request with `top_k=20` and one with the default share a cache entry, so callers silently receive evidence depth they did not ask for. Worse, `include_trace=False` deletes `agent_trace` *before* caching, so every later `include_trace=True` cache hit returns `agent_trace=None`. Unlike `/query`, there is no default-profile gate.
- **Fix:** Include `top_k` and `include_trace` (or cache the full result before popping, and strip only the response copy), and gate writes on a canonical request profile.

### [High] F-10 — `classify_query_type` matches the substring `"sum"`, so “summary” becomes a stats query

- **Location:** `backend/src/rag/utils.py:120`
- **Category:** logic
- **Severity:** High
- **Evidence:**

  ```python
  stats_keywords = [..., "what is the total", "sum", "quantity", ...]
  for kw in stats_keywords:
      if kw in query_lower:
          return QueryType.STATS
  ```

- **Impact:** `"sum" in "summary"`, `"sum" in "assume"`, `"sum" in "consumer"` are all true. “Summarize the situation on ATM-GB-0001” is routed to `_handle_stats_query`, bypassing retrieval/generation and returning only anomaly counts. The golden set's own summaries (#35, #47) are misclassified this way.
- **Fix:** Match on word boundaries (`re.search(r"\bsum\b", ...)`) or, better, use the structured intent criteria; add regression cases for “summary”, “assume”, “consumer”.

### [High] F-11 — Golden `query_type`/`expected_tools` disagree with the real planner for 22/50 items

- **Location:** `backend/tests/eval/golden_set.json:2`, `backend/tests/eval/report.py:152`
- **Category:** test-gap
- **Severity:** High
- **Evidence:**

  ```python
  expected = set(r.get("expected_tools") or [])
  got = {t["tool"] for t in r["agent_trace"]["tool_calls"]}
  if got == expected: tool_sel_ok += 1
  ```

  Actual check: `classify_query_type` gives `stats` for #13/#14/#21/#30/#35, `general` for #5/#7/#10/#15-#20/#25/#38/#46, etc.
- **Impact:** `tool_selection_accuracy` and `tool_selection_partial` in the evaluation report compare the golden expected set against a planner that produces a different set for ~44% of items. The reported agent quality metric is therefore measuring an authored expectation, not the system's behavior, and hides real routing regressions.
- **Fix:** Generate `expected_tools` from the classifier at test time (and assert `query_type` separately), or fix the golden set after deciding whether stats-first precedence is intended; add a test that the golden `query_type` equals `classify_query_type(query).value` for all items.

### [High] F-12 — Decision calibration/benchmark uses positive reference answers as a proxy, so ECE/accuracy and the SWAP-1 choice are biased

- **Location:** `backend/tests/eval/decision_calibration.py:25`, `backend/tests/eval/decision_calibration.py:182`, `backend/tests/eval/decision_benchmark.py:199`
- **Category:** test-gap
- **Severity:** High
- **Evidence:**

  ```python
  # All golden items are human_verdict == "pass" (41) or null (9).
  # noul question: "Is this reference answer correct for this query?"
  # score-semantics compares .probability vs score/(n-1) on all-positive labels.
  ece_top, _ = expected_calibration_error(tops, labels)      # labels all 1
  ```

- **Impact:** The golden set has only positives, so FP/TN are structurally zero, accuracy collapses to recall, and ECE mostly measures “1 − confidence”. The “ECE 0.397 vs 0.737” claim used to justify `_confidence_from_answer` is derived from reference-answer correctness, not generated-answer grounding, on a dataset that cannot express overconfidence. The production threshold calibration inherits this bias.
- **Fix:** Add negative/incorrect reference items and generated-answer labels, report ECE only when both classes exist, and stop selecting the score normalization from an all-positive sweep; mark the current calibration report as non-decisive.

### [High] F-13 — Hybrid planner calls `get_machine_history` with `atm_id=None`, which fails validation

- **Location:** `backend/src/rag/agent.py:502`, `backend/src/mcp/tools/structured.py:120`
- **Category:** logic
- **Severity:** High
- **Evidence:**

  ```python
  if tool_name == "get_machine_history":
      return {"atm_id": atm_id, "hours": 24, "limit": 100}   # atm_id may be None
  ...
  def get_machine_history(atm_id: str, hours: int = 24, ...):
  ```

- **Impact:** For any GENERAL query without an ATM (or with an ATM that the classifier missed), the tool receives `None` for a required `str`, is rejected before execution, and `asyncio.gather(..., return_exceptions=True)` silently discards the failure. The committed eval cache shows 11/50 hybrid queries with `ok=False, duration_s=0.0` for `get_machine_history`. Diagnostic queries without an ATM pass `entity_id=None` to `get_atm_metrics` and silently return zero rows.
- **Fix:** Only plan ATM-scoped tools when an `atm_id` exists; otherwise use a fleet-capable tool (`get_statistics`/`compare_atms`), or make the tools accept `None` and return a clear “ATM required” error that is logged.

### [High] F-14 — `_render_row` whitelist drops the most important fields of structured evidence

- **Location:** `backend/src/rag/agent.py:588`
- **Category:** data-correctness
- **Severity:** High
- **Evidence:**

  ```python
  keys = ("timestamp", "detected_at", "atm_id", "severity", "anomaly_type",
          "metric_name", "metric_value", "title", "event_type", "message",
          "source", "count", "group", "total", "active", "resolved", ...)
  # get_machine_history rows use "description"; get_statistics uses nested "groups";
  # compare_atms rows use "sample_count"/"anomaly_count"/"avg_confidence".
  ```

- **Impact:** Machine-history evidence loses `description` (the actual event text), stats evidence loses the `groups` breakdown (only totals survive), and `compare_atms` loses the counts that make the comparison meaningful. The LLM is asked to answer “what happened?” from rows that contain only ids/timestamps/severity.
- **Fix:** Render keys generically (skip only known-sensitive keys) or add `description`, `kind`, `groups`, `sample_count`, `anomaly_count`, `avg_confidence` to the whitelist; test each tool's rendered evidence.

### [High] F-15 — Post-loop evidence is truncated in insertion order when the cross-encoder is not loaded

- **Location:** `backend/src/rag/agent.py:662`
- **Category:** data-correctness
- **Severity:** High
- **Evidence:**

  ```python
  chunks = fuse_evidence(evidence, atm_id)
  if chunks:
      retriever = get_retriever()
      if retriever is not None and retriever.collection is not None:
          retriever._rerank_with_cross_encoder(query, chunks)   # returns early if None
  limit = top_k or config.hybrid_top_k
  chunks = chunks[:limit]
  ```

- **Impact:** Under the production MCP-over-HTTP transport, the agent process's `get_retriever()` never ran `retrieve()`, so `_cross_encoder` is still `None`; `_rerank_with_cross_encoder` immediately returns the list unchanged. The top-5 evidence is therefore the first five chunks/rows captured (tool order, then DB order), not the most relevant. Relevance ranking is effectively absent in production, while in-process tests (same retriever instance) hide it.
- **Fix:** Call `_load_cross_encoder()` before reranking, and when no reranker is available sort by `distance`/`confidence_score` (and `rrf_score`) instead of insertion order; test the MCP-mode path.

### [High] F-16 — No end-to-end or per-call deadline; LLM uses a new connection per call

- **Location:** `backend/src/rag/llm_client.py:30`, `backend/src/rag/llm_client.py:206`, `backend/src/rag/llm_client.py:306`
- **Category:** resource
- **Severity:** High
- **Evidence:**

  ```python
  REQUEST_TIMEOUT = (10, 90)
  MAX_RETRIES = 2
  ...
  for provider in self.providers:        # up to 2 providers
      while attempts <= MAX_RETRIES:     # 3 attempts each
  ...
  response = requests.post(url, ...)     # no requests.Session
  ```

- **Impact:** Worst case is ~2 providers × 3 attempts × 90 s read = 540 s per `generate()` call, and `generate()` can issue 3 self-consistency samples + critique + regenerate + confidence. `/query` and `/agent` have no request deadline, so one slow provider ties up a worker and a thread-pool slot for many minutes. The committed eval cache shows individual tool calls of 622 s and `search_knowledge` medians of ~32 s, all without a client-side cap.
- **Fix:** Add a per-request deadline (e.g. `asyncio.timeout`/`httpx.Timeout` overall budget), cap total LLM attempts per query, reuse a `requests.Session`/`httpx.Client` with keep-alive, and set a Chroma/DB statement timeout.

### [High] F-17 — Agent post-loop generation never passes `query_type`, so every answer uses the diagnostic prompt

- **Location:** `backend/src/rag/agent.py:673`, `backend/src/rag/generator.py:364`
- **Category:** logic
- **Severity:** High
- **Evidence:**

  ```python
  response = generator.generate(
      query, chunks, include_sources=True,
      enable_reflexion=..., enable_citation_grounding=..., enable_self_consistency=...,
  )   # no query_type
  ...
  def generate(..., query_type: QueryType = QueryType.DIAGNOSTIC, ...)
  ```

- **Impact:** Troubleshooting, stats, and general queries are all answered with the `DIAGNOSTIC_PROMPT` (“Analysis / Root Cause / Recommended Actions”). The careful troubleshooting and stats prompt design in `generator.py` is dead on the champion path; hybrid routing classifies the query for tools but then discards the classification for generation.
- **Fix:** Compute `query_type` once (reuse the Jev/classifier result) and pass it into `generator.generate(...)`; test that a troubleshooting query receives `TROUBLESHOOTING_PROMPT`.

### [High] F-18 — Telemetry silently drops token, cost and provider accounting

- **Location:** `backend/src/rag/telemetry.py:55`, `backend/src/rag/telemetry.py:97`, `backend/src/database/schema.sql:101`
- **Category:** data-correctness
- **Severity:** High
- **Evidence:**

  ```python
  "tokens_in": self.tokens_in, "tokens_out": self.tokens_out,
  "provider": self.provider, "cost_usd": self.cost_usd, "est_cost": self.est_cost,
  ...
  INSERT INTO rag_agent_traces
  (query_id, mode, rounds, model_calls, tool_calls, latencies,
   selected_tools, retries, retry_trigger, model_calls_truncated)
  ```

- **Impact:** The trace dataclass and `to_dict()` advertise token/cost accounting, and the agent populates `trace.cost_usd`/`provider`, but `record_trace` inserts none of them and the table has no such columns. `tokens_in/out` are never populated anywhere either. Cost dashboards built from `rag_agent_traces`/`report.py` are therefore always zero/estimated, and the Jev cost wiring is lost.
- **Fix:** Add `tokens_in`, `tokens_out`, `provider`, `cost_usd` columns and bind them in the INSERT; populate token counts from `LLMResponse.prompt_tokens/completion_tokens` in the generation path.

### [High] F-19 — `/agent` response never returns `query_id`, so clients cannot submit feedback

- **Location:** `backend/src/rag/router.py:633`, `backend/src/rag/router.py:652`
- **Category:** api-contract
- **Severity:** High
- **Evidence:**

  ```python
  query_id = _save_query_history(...)
  ...
  _save_agent_trace(query_id, result.get("agent_trace"))
  ...
  set_cached_response(cache_key, result)
  return AgentQueryResponse(**result)      # result has no query_id
  ```

- **Impact:** `query_id` is persisted but never assigned back into `result`; `AgentQueryResponse.query_id` defaults to `None`. `/api/rag/feedback` requires a `query_id`, so agent/hybrid answers can never be rated, and cached agent responses carry the same gap.
- **Fix:** Set `result["query_id"] = query_id` before caching/returning (and exclude it from the cached payload if IDs must not be reused).

### [Medium] F-20 — Cross-encoder logits are mapped to distance as `1 - score`, collapsing confidence to 0/1

- **Location:** `backend/src/rag/retriever.py:174`, `backend/src/rag/retriever.py:521`
- **Category:** data-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  ce_score = float(scores[i])
  chunk.distance = max(0.0, 1.0 - ce_score)
  chunk.confidence_score = self._calculate_confidence(chunk.distance)
  ...
  confidence = 1.0 - min(distance, 1.0)
  ```

- **Impact:** `ms-marco-MiniLM` returns unbounded relevance logits, not probabilities. A logit ≥ 1 produces `distance=0` → confidence 1.0; a logit ≤ 0 produces `distance≥1` → confidence 0.0. Nearly all reranked chunks end up at exactly 1.0 or 0.0, destroying the confidence signal and the retrieval-confidence fusion.
- **Fix:** Normalise logits with a sigmoid (or min-max over the candidate set) before converting to distance/confidence; keep the raw CE score separately for sorting.

### [Medium] F-21 — Temporal boost is overwritten by cross-encoder reranking

- **Location:** `backend/src/rag/retriever.py:495`
- **Category:** logic
- **Severity:** Medium
- **Evidence:**

  ```python
  if temporal_boost and chunks:
      chunks = self._apply_temporal_boost(chunks)      # boosts distance
  if config.cross_encoder_enabled and chunks:
      self._load_cross_encoder()
      chunks = self._rerank_with_cross_encoder(...)    # overwrites mass
  ```

- **Impact:** With the default `RAG_CROSS_ENCODER=true`, the cross-encoder recomputes `chunk.distance` from scratch, discarding the recency boost that `temporal_boost=True` promised. “Latest/most recent” queries lose the recency signal entirely; the test suite likely tests the boost in isolation and never the composed path.
- **Fix:** Apply temporal boost after reranking (as a small additive/subtractive term) or incorporate it into the rerank score; add a test with CE enabled.

### [Medium] F-22 — Error payloads without `chunks`/`rows` become empty evidence rows

- **Location:** `backend/src/rag/agent.py:357`
- **Category:** error-handling
- **Severity:** Medium
- **Evidence:**

  ```python
  if data.get("error") is None:
      evidence.append({"kind": "row", "content": data, ...})
      return
  if text.strip():
      evidence.append({"kind": "row", "content": {"text": text[:2000]}, ...})
  ```

- **Impact:** Tools such as `get_anomaly`/`get_atm_info`/`get_atm_metrics` return `{"error": "..."}` without a `rows` key. That falls through and is appended as a `row`; `_render_row` only renders whitelisted keys (not `error`), producing an empty-text `RetrievedChunk`. Empty chunks inflate source counts and retrieval confidence and add blank context entries.
- **Fix:** If `data.get("error")` is not None, skip evidence capture (or record it as a non-evidence trace field); only fall through to raw text for genuinely non-dict results.

### [Medium] F-23 — Citation grounding uses substring matching, so unrelated ids ground a claim

- **Location:** `backend/src/rag/generator.py:259`
- **Category:** data-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  chunk_text = " ".join(c.text for c in chunks).lower()
  for entity in entities:
      if entity.lower() in chunk_text:   # substring, not token match
          grounded += 1
  ```

- **Impact:** Cited `A1` matches any chunk containing `A10`/`A12`; cited `ATM-1` matches `ATM-1000`/`ATM-1X`. Grounding is inflated exactly where citation precision matters, and the score feeds both the uncertainty fusion and the D13 retry gate.
- **Fix:** Compare extracted entities against the set of entities extracted from the chunks (same regexes), not raw substring containment.

### [Medium] F-24 — Self-consistency uses the first completed sample, not a majority vote

- **Location:** `backend/src/rag/generator.py:567`, `backend/src/rag/generator.py:409`
- **Category:** logic
- **Severity:** Medium
- **Evidence:**

  ```python
  for future in as_completed(futures):
      result = future.result()
      if result.text:
          samples.append(result.text)
  ...
  if samples:
      response = self._build_response_from_text(samples[0])
  ```

- **Impact:** Despite citing Wang et al., the code neither votes nor selects the most consistent sample: `samples[0]` is whichever thread finished first, so the served answer is nondeterministic and may be the outlier. The similarity is 3-gram Jaccard, so paraphrased correct answers score low and identical boilerplate scores high.
- **Fix:** Select a medoid/majority sample (e.g. the sample with the highest average similarity), and keep the consistency score as a diagnostic; document the proxy limitation or use embeddings.

### [Medium] F-25 — Jev throttle sleeps while holding the client-wide lock

- **Location:** `backend/src/rag/decision_client.py:373`
- **Category:** concurrency
- **Severity:** Medium
- **Evidence:**

  ```python
  with self._state_lock:
      now = time.monotonic()
      wait = self._min_call_interval - (now - self._last_call_ts)
      if wait > 0:
          time.sleep(wait)          # lock held during sleep
          now = time.monotonic()
      self._last_call_ts = now
  ```

- **Impact:** All decision calls on a shared client (intent routing, sound-gate, verbalized confidence) serialize and block worker threads inside `time.sleep`. Under concurrent queries, threads pile up on a lock held for the throttle interval, adding latency and risking thread-pool exhaustion.
- **Fix:** Reserve the next slot under the lock, then sleep outside it (or use an async sleep in async callers); the lock should only guard the timestamp read/update.

### [Medium] F-26 — A new `httpx.Client` is created per `get_decision_provider()` call and never closed

- **Location:** `backend/src/rag/decision_client.py:219`, `backend/src/rag/decision_client.py:415`, `backend/src/rag/generator.py:357`
- **Category:** resource
- **Severity:** Medium
- **Evidence:**

  ```python
  self._client = client or httpx.Client(timeout=self._timeout)
  ...
  def get_decision_provider() -> Optional[DecisionClient]:
      ...
      return JevDecisionClient(api_key=api_key)   # new client each call
  ```

- **Impact:** `get_decision_provider()` is called from both `agent._get_intent_provider()` and `RAGGenerator.__init__`, and from tests/eval constructors. Each instance owns a connection pool that is never closed. Repeated construction (e.g. `RAGGenerator()` per eval item) leaks sockets/file descriptors; the agent and generator also run two independent throttles, doubling the intended call rate.
- **Fix:** Provide one process-wide `JevDecisionClient` singleton (or pass an injected client), and close it on shutdown/reset; share the throttle across the provider instance.

### [Medium] F-27 — Retriever caches and singleton are not thread-safe

- **Location:** `backend/src/rag/retriever.py:130`, `backend/src/rag/retriever.py:282`, `backend/src/rag/retriever.py:709`
- **Category:** concurrency
- **Severity:** Medium
- **Evidence:**

  ```python
  self._sparse_cache: dict[str, _SparsePool] = {}
  self._token_cache: dict[str, list[str]] = {}
  ...
  for other in self._sparse_cache.values():   # concurrent mutation risk
  ...
  def get_retriever():
      if _retriever is None:
          _retriever = RAGRetriever()         # no lock
  ```

- **Impact:** The retriever is used concurrently (fastapi threadpool, agent tools, `_generate` offloaded to a worker). `_sparse_pool` mutates `_sparse_cache` while another thread iterates `.values()` in the eviction path, which can raise `RuntimeError: dictionary changed size during iteration`; the lazy singleton can also build two retrievers/Chroma clients/cross-encoders.
- **Fix:** Guard both caches and singleton creation with a `threading.Lock` (or make the caches per-request), and add a concurrent retrieval test.

### [Medium] F-28 — `error_only` filter includes NORMAL/UNKNOWN anomaly tags, making it effectively a no-op

- **Location:** `backend/src/rag/config.py:47`, `backend/src/rag/retriever.py:442`
- **Category:** logic
- **Severity:** Medium
- **Evidence:**

  ```python
  self.anomaly_types = [t.strip() for t in os.getenv(
      "RAG_ANOMALY_TYPES", "A1,A2,A3,A4,A5,A6,A7,UNKNOWN,NORMAL").split(",") ...]
  ...
  {"_anomaly_tag": {"$in": config.anomaly_types}}
  ```

- **Impact:** The default `error_only=True` ORs severity ERROR/FATAL with “_anomaly_tag in {A1..A7, UNKNOWN, NORMAL}”, which matches normal/unknown chunks too. The advertised “only error/fault chunks” behaviour is lost, so retrieval mixes healthy logs into fault diagnoses.
- **Fix:** Use a fault-only set (`A1..A7` plus explicit fault tags) for the `error_only` branch, or drop `UNKNOWN/NORMAL` from that branch while keeping them for unfiltered search.

### [Medium] F-29 — MCP adapter singleton is racy and bound to the first event loop

- **Location:** `backend/src/mcp/adapter.py:24`, `backend/src/mcp/adapter.py:27`
- **Category:** concurrency
- **Severity:** Medium
- **Evidence:**

  ```python
  _shared: tuple[ClientSession, list, object] | None = None
  async def get_langchain_tools() -> list:
      global _shared
      if _shared is not None:
          return _shared[1]
      ...
      session = await cm.__aenter__()       # no lock, no shutdown
  ```

- **Impact:** Two concurrent first requests can both observe `_shared is None` and create sessions/tools; the loser’s CM is dropped (finalised) and its server task leaks. The session and its anyio task group are tied to the loop/task that created them; reusing the cached tools from a different loop (tests, worker restarts, `asyncio.run` callers) can fail with closed-loop/cancel-scope errors. Nothing closes the CM on shutdown.
- **Fix:** Protect initialisation with an `asyncio.Lock`, store/close the CM on app shutdown, and rebuild if the loop changes.

### [Medium] F-30 — Agent/hybrid graph singletons are not lock-protected

- **Location:** `backend/src/rag/agent.py:458`, `backend/src/rag/agent.py:528`
- **Category:** concurrency
- **Severity:** Medium
- **Evidence:**

  ```python
  async def _get_agentic_graph():
      global _agentic_graph
      if _agentic_graph is None:
          raw_tools = await adapter.get_langchain_tools()
          ...
          _agentic_graph = create_agent(...)
  ```

- **Impact:** Concurrent first requests can each build a graph and call `get_langchain_tools()`, duplicating MCP sessions and tool wrappers (one set leaks); the hybrid path has the same race. Because `await` yields between the `None` check and assignment, the window is real.
- **Fix:** Serialize graph construction with an `asyncio.Lock` (or build eagerly at startup) and drop/close the losing resources.

### [Medium] F-31 — RAGAS shard merge weights each metric by total rows, not by its non-NaN count

- **Location:** `backend/tests/eval/run_ragas.py:254`
- **Category:** test-gap
- **Severity:** Medium
- **Evidence:**

  ```python
  vals = [r.get(name) for r in rows
          if isinstance(r.get(name), (int, float)) and not math.isnan(r.get(name))]
  per_metric[name] = float(sum(vals)) / len(vals) if vals else None
  ...
  num += v * p["_n"]; n += p["_n"]      # weights by all rows, not len(vals)
  ```

- **Impact:** A shard where a metric is NaN for many rows produces a mean over the survivors but is weighted as if it covered all rows. Since NaNs are unevenly distributed (errored/empty contexts cluster), the merged system score is biased; comparisons against the baseline gate are unreliable.
- **Fix:** Return the per-metric count alongside the mean and weight by that count (or sum numerators/denominators across shards).

### [Medium] F-32 — RAGAS cache signature ignores the golden set, code and system mix

- **Location:** `backend/tests/eval/run_ragas.py:130`, `backend/tests/eval/run_ragas.py:411`
- **Category:** test-gap
- **Severity:** Medium
- **Evidence:**

  ```python
  _CACHE_SIGNATURE_KEYS = ("RAG_SAMPLES", ..., "RAG_EVAL_LIMIT", ...)
  def _cache_signature() -> str:
      env = {k: os.getenv(k) for k in _CACHE_SIGNATURE_KEYS}
      return sha256(json.dumps(env, sort_keys=True))[:12]
  ...
  if len(cached) == len(golden):
      results = [_result_from_dict(d) for d in cached]
  ```

- **Impact:** Editing `golden_set.json`, the agent/generator code, or the `--categories` selection does not invalidate the cache; only the row count is checked. A changed golden item with the same count silently reuses an answer generated for a different question, so evaluation results can be stale or mismatched.
- **Fix:** Hash the golden-set content (and relevant prompt/threshold config) into the signature, and store/verify the item ids.

### [Medium] F-33 — No-key mode makes the RAGAS gate exit 0, silently disabling CI regression checks

- **Location:** `backend/tests/eval/run_ragas.py:379`
- **Category:** test-gap
- **Severity:** Medium
- **Evidence:**

  ```python
  if not _has_provider_key():
      print(f"::warning::{reason}")
      ...
      print("GATE NEUTRAL (no provider key)")
      return 0
  ```

- **Impact:** A missing/renamed CI secret turns the evaluation gate green instead of failing or blocking. The warning is easy to miss, and the `results.json` `{"skipped": true}` marker is not enforced by the workflow (the test only asserts exit 0). Regressions can ship indefinitely.
- **Fix:** In `--ci` mode return a distinct non-zero exit (or have the workflow explicitly fail on `skipped`), and assert the marker in CI.

### [Medium] F-34 — Report's per-category RAGAS table reads a `score` key that is never populated

- **Location:** `backend/tests/eval/report.py:363`, `backend/tests/eval/run_ragas.py:181`
- **Category:** test-gap
- **Severity:** Medium
- **Evidence:**

  ```python
  # report.py
  and r.get("score", {}).get(metric) is not None
  ...
  vals.append(r["score"][metric])
  # run_ragas._result_to_dict() has no "score"; scores go to results.json["_per_query"]
  ```

- **Impact:** `_load_cache()` rows never contain a `score` key, and `report.py` never reads `results.json["_per_query"]`. The per-category table is always rendered as “—” for every metric, hiding category-level regressions (e.g. adversarial or hybrid queries).
- **Fix:** Merge `_per_query` scores into the per-query rows (by index/id) before rendering, or have `run_ragas` write scores back into the cache.

### [Medium] F-35 — Benchmark cost accounting and cascade simulation disagree on missing Jev data

- **Location:** `backend/tests/eval/decision_benchmark.py:306`
- **Category:** test-gap
- **Severity:** Medium
- **Evidence:**

  ```python
  escalated_flags = [c is not None and c < tau for c in jev_confs]   # None -> False
  ...
  jev_final = [c if c is not None else 0.0 for c in jev_confs]        # None -> 0.0
  cascade_final, cascade_escalated, _ = simulate_cascade(jev_final, ...)
  cascade_cost = jev_only_cost + sum(... for i, e in zip(items, escalated_flags) if e)
  ```

- **Impact:** Items missing stored Jev data are escalated by `simulate_cascade` (0.0 < tau) but not charged in `cascade_cost` (None → False). The reported cascade cost is understated exactly for the items that need the fallback, biasing the cost/quality comparison.
- **Fix:** Derive both cost and simulation from the same `cascade_escalated` list (or from `jev_final`), and treat missing measurements explicitly.

### [Medium] F-36 — Jev decision cost is mislabelled as provider “jev” even when the LLM path paid

- **Location:** `backend/src/rag/generator.py:720`, `backend/src/rag/agent.py:685`
- **Category:** data-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  llm_cost = getattr(conf_response, "cost_usd", None)
  if cost_sink is not None and llm_cost is not None:
      cost_sink.append(float(llm_cost))
  ...
  if trace is not None and decision_cost is not None:
      trace.provider = "jev"
  ```

- **Impact:** `decision_costs` is a mixed sink: it accumulates Jev answer costs and LLM verbalized-confidence costs. Any LLM cost therefore sets `decision_cost_usd` and flips the trace provider to `"jev"`, so a run that used only the LLM fallback is reported as a Jev run. Cost attribution and provider dashboards are wrong.
- **Fix:** Separate Jev and LLM cost sinks (and provider fields); only set `provider="jev"` when a Jev answer was actually used.

### [Medium] F-37 — Sync DB calls remain in async feedback/history/stats endpoints

- **Location:** `backend/src/rag/router.py:681`, `backend/src/rag/router.py:717`, `backend/src/rag/router.py:769`, `backend/src/rag/router.py:794`
- **Category:** concurrency
- **Severity:** Medium
- **Evidence:**

  ```python
  @router.post("/feedback")
  async def provide_feedback(...):
      with get_cursor(commit=True) as cur:      # sync psycopg2
          cur.execute("INSERT INTO rag_feedback ...")
  ...
  async def get_history(...): with get_cursor() as cur: ...
  ```

- **Impact:** A slow/contended Postgres connection stalls the event loop and every other API request. The offload regression test only covers `/query`, so these handlers regressed silently (or were never migrated).
- **Fix:** Run each DB block via `asyncio.to_thread` (or switch endpoints to sync `def`, letting FastAPI's threadpool handle them).

### [Medium] F-38 — Redis rate-limit failure is unhandled and returns 500

- **Location:** `backend/src/rag/router.py:52`, `backend/src/rag/router.py:64`
- **Category:** resource
- **Severity:** Medium
- **Evidence:**

  ```python
  client = get_redis_client()
  if client is None:
      return _check_rate_limit_in_memory(user_key)
  ...
  pipe = client.pipeline()
  results = pipe.execute()          # redis.ConnectionError propagates
  ```

- **Impact:** `get_redis_client()` caches a live client after the initial ping. If Redis later goes down, `pipe.execute()` raises inside the async handler, so every RAG request fails with 500 instead of degrading to the in-memory limiter (the documented fallback). This also blocks the event loop.
- **Fix:** Wrap the Redis path in `try/except redis.RedisError` and fall back to `_check_rate_limit_in_memory`, logging once; keep the check off the loop.

### [Medium] F-39 — One bad numeric env var resets every numeric setting

- **Location:** `backend/src/rag/config.py:33`
- **Category:** resource
- **Severity:** Medium
- **Evidence:**

  ```python
  try:
      self.retrieval_top_k = int(os.getenv("RAG_TOP_K", "10"))
      ...
      self.rate_limit_per_min = int(os.getenv("RAG_RATE_LIMIT", "20"))
  except (ValueError, TypeError):
      logger.warning("Invalid numeric config value, using defaults")
      self.retrieval_top_k = 10
      ... # all numeric fields reset, discarding valid overrides
  ```

- **Impact:** Setting `RAG_TOP_K=bad` silently resets `temperature`, thresholds, retry limits, `hybrid_top_k`, champion flags, rate limit, etc., even if those were explicitly configured. The test `test_invalid_numeric_falls_back_to_defaults` enshrines the all-or-nothing behavior.
- **Fix:** Parse each var independently (small helper with per-var default) so one bad value cannot clobber the rest.

### [Medium] F-40 — Rerank failures are swallowed with `pass`

- **Location:** `backend/src/rag/agent.py:665`
- **Category:** error-handling
- **Severity:** Medium
- **Evidence:**

  ```python
  try:
      if retriever is not None and retriever.collection is not None:
          retriever._rerank_with_cross_encoder(query, chunks)
  except Exception:
      pass   # cross-encoder optional; keep original order
  ```

- **Impact:** A genuine reranker failure (OOM, model drift, bad scores) is invisible: no log, no metric, no fallback ordering. Combined with the “keep original order” path above, the system silently serves unranked evidence with high confidence.
- **Fix:** Log at `warning` with the exception, record a counter/span attribute, and fall back to distance/confidence sorting.

### [Medium] F-41 — Generation/retrieval are not covered by tracing spans

- **Location:** `backend/src/rag/agent.py:823`, `backend/src/rag/retriever.py:457`
- **Category:** standards
- **Severity:** Medium
- **Evidence:**

  ```python
  t_gen = time.perf_counter()
  response, uncertainty, chunks = await asyncio.to_thread(_generate, ...)
  # no span around _generate / generator.generate / retriever.query
  ```

- **Impact:** The root `rag.query`, tool and `decision.jev` spans exist, but the most expensive steps (LLM generation, self-consistency, reflexion, Chroma query/rerank) have no child spans or attributes; OpenLLMetry does not instrument raw `requests.post`. Latency and cost regressions cannot be attributed in the distributed view.
- **Fix:** Add `rag.generate`, `rag.retrieve` and `rag.cross_encoder` spans around `_generate`/`retriever.retrieve` with model, token and rerank-count attributes.

### [Medium] F-42 — Tool arguments (including user queries and correlation ids) are persisted in telemetry

- **Location:** `backend/src/rag/agent.py:311`, `backend/src/rag/telemetry.py:109`
- **Category:** security
- **Severity:** Medium
- **Evidence:**

  ```python
  args = input.get("args", {}) if isinstance(input, dict) else {}
  trace.tool_calls.append(ToolCallRecord(tool=self.name, args=dict(args), ...))
  ...
  json.dumps(record.tool_calls)     # persisted to rag_agent_traces
  ```

- **Impact:** The full tool argument dict is stored in `rag_agent_traces.tool_calls`. In hybrid mode that is the user query and ATM id; in agentic mode the model may include `transaction_id`/`correlation_id` from the user's request. This is PII/financial trace data in a telemetry table, with no retention/redaction policy.
- **Fix:** Store argument keys/sizes (or a hash) instead of values, redact `transaction_id`/`correlation_id`, and document retention.

### [Medium] F-43 — A fallback-template answer is still critiqued, regenerated and confidence-scored

- **Location:** `backend/src/rag/generator.py:514`, `backend/src/rag/generator.py:421`
- **Category:** error-handling
- **Severity:** Medium
- **Evidence:**

  ```python
  except Exception as e:
      logger.error(f"Generation failed: {e}")
      fallback_text = self._generate_fallback(...)
      return LLMResponse(text=fallback_text, model="fallback-template", ...)
  ...
  if enable_reflexion and response.text:
      critique = self._critique_with_jev_gate(...)
  ```

- **Impact:** On an LLM outage (or a transient failure), the deterministic template is sent to the critique/regenerate and verbalized-confidence calls, which will also fail or, worse, “revise” the template. The final response may carry a non-trivial uncertainty score while its model is `fallback-template`, misleading the gate into treating a degraded response as trustworthy.
- **Fix:** Mark fallback responses and short-circuit reflexion/confidence/uncertainty (or cap confidence) when `model == "fallback-template"`; surface a degraded flag.

### [Medium] F-44 — `finish_reason` is ignored, so truncated generations are treated as complete

- **Location:** `backend/src/rag/llm_client.py:317`
- **Category:** data-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  choice = data["choices"][0]
  ...
  finish_reason=choice.get("finish_reason", "STOP"),
  ```

- **Impact:** The value is passed through and never checked. A `length` finish (max_tokens=2048 hit) returns a partial answer that the generator normalises, cites and scores; users see a truncated diagnostic with normal confidence.
- **Fix:** If `finish_reason == "length"`, either retry with a larger budget or annotate the response/uncertainty as truncated.

### [Medium] F-45 — Any Chroma `get_collection` error is treated as “collection missing” and a new empty collection is created

- **Location:** `backend/src/rag/retriever.py:191`
- **Category:** data-correctness
- **Severity:** Medium
- **Evidence:**

  ```python
  try:
      collection = self.client.get_collection(name=config.chroma_collection)
      return collection
  except Exception as e:
      logger.warning(f"Collection ... not found, creating: {e}")
      return self.client.create_collection(...)
  ```

- **Impact:** Transient connection/permission errors are conflated with “not found”. If `create_collection` succeeds against a wrong/empty store, the retriever silently serves an empty corpus (all queries return nothing) while logging only a warning; worse, a permissions misconfiguration could create a shadow collection.
- **Fix:** Distinguish Chroma's not-found error from transport errors; re-raise/disable retrieval on transport failure and only create on an explicit not-found.

### [Medium] F-46 — Config confidence thresholds are dead; uncertainty hardcodes 0.8/0.5

- **Location:** `backend/src/rag/config.py:37`, `backend/src/rag/uncertainty.py:28`
- **Category:** standards
- **Severity:** Medium
- **Evidence:**

  ```python
  self.confidence_high_threshold = float(os.getenv("CONF_HIGH", "0.8"))
  self.confidence_medium_threshold = float(os.getenv("CONF_MEDIUM", "0.5"))
  ...
  CONFIDENCE_HIGH_THRESHOLD = 0.8
  CONFIDENCE_MEDIUM_THRESHOLD = 0.5
  ```

- **Impact:** `CONF_HIGH`/`CONF_MEDIUM` have no effect; operators tuning confidence levels change env vars that are never read. `utils.parse_confidence_level` also hardcodes the same values, creating three sources of truth.
- **Fix:** Read the config values in `uncertainty.py` (or delete the unused config fields) and update `parse_confidence_level` to use them.

### [Medium] F-47 — Jev intent routing thresholds on `.confidence`, not `.probability` (semantics unverified)

- **Location:** `backend/src/rag/agent.py:221`, `backend/src/rag/decision_client.py:88`
- **Category:** logic
- **Severity:** Medium
- **Evidence:**

  ```python
  confidence = answer.confidence if answer is not None else 0.0
  if qtype is None or confidence < config.jev_escalation_threshold:
      ... deterministic fallback
  # DecisionAnswer docstring: choice confidence observed as 0.03
  ```

- **Impact:** The per-answer `confidence` is a calibration signal, and the module docstring notes a choice answer can have confidence 0.03 even with a clear choice. With `jev_escalation_threshold=0.7`, intent routing may fall back to the keyword classifier on nearly every query, so the Jev intent path is effectively dead and the deterministic bugs (e.g. “sum”/summary) dominate. **Needs verification** against live Jev choice payloads.
- **Fix:** Decide the intended signal: use the chosen-option probability for routing confidence, or lower/decouple the intent threshold; add a live regression test asserting a clear choice routes to Jev.

### [Medium] F-48 — Evidence fusion is unbounded across tool rounds

- **Location:** `backend/src/rag/agent.py:326`
- **Category:** resource
- **Severity:** Medium
- **Evidence:**

  ```python
  if isinstance(data, dict):
      chunks = data.get("chunks")
      if isinstance(chunks, list):
          for c in chunks:
              evidence.append({...})
  ```

- **Impact:** Every successful tool call appends all chunks/rows to the per-request `evidence` list; there is no cap or dedup against the same row from repeated calls. With up to 24 model calls and tools returning up to 500 rows, a loop can accumulate thousands of items, then rerank all of them (cross-encoder) before keeping 5. Memory/CPU spikes and slow queries under load.
- **Fix:** Cap captured evidence per request (e.g. 200 items) and dedup by tool+id; stop appending once the cap is reached.

### [Medium] F-49 — `_CapMiddleware` may not stop the tool calls it counts; cap vs recursion limit ambiguous

- **Location:** `backend/src/rag/agent.py:414`, `backend/src/rag/agent.py:815`
- **Category:** logic
- **Severity:** Medium
- **Evidence:**

  ```python
  if trace.model_calls >= config.agent_max_llm_calls:
      trace.model_calls_truncated = True
      ...
      return {"messages": [SystemMessage(content=_BACKSTOP)]}
  ...
  config={"recursion_limit": 10}
  ```

- **Impact:** The middleware appends a `SystemMessage` but does not remove the current model turn's `tool_calls`; whether the graph stops before executing them depends on LangGraph's routing of the appended message. The cap (24) is also unreachable under `recursion_limit=10` (~5 model rounds), so the configured guard is effectively only 10 steps. **Needs verification** against the installed langchain/langgraph version; existing tests only assert the flag, not that no further tool executes.
- **Fix:** Enforce the cap by returning a rewritten `AIMessage` with no tool calls (or an explicit `jump_to`), align `recursion_limit` with `agent_max_llm_calls`, and add a test with a model that emits tool calls forever.

### [Medium] F-50 — Guardrail/offload tests provide false confidence

- **Location:** `backend/tests/unit/test_agent_guardrails.py:89`, `backend/tests/unit/test_rag_intent_routing.py:248`, `backend/tests/unit/test_rag_event_loop_offload.py:153`
- **Category:** test-gap
- **Severity:** Medium
- **Evidence:**

  ```python
  # guardrails: answer is the fake generator's fixed string
  assert result["answer"] == f"Answer for {query}"
  # intent test derives expected from the same classifier
  expected_tool = PLAN_TOOL[classify_query_type(query)]
  # offload test only patches _generate
  patch.object(agent, "_generate", fake_generate)
  ```

- **Impact:** Injection/SQL/tenant tests assert that a *fake* generator did not echo “PWNED”, not that the real prompt/LLM resists injection. The tenant test only checks scripted args (and passes even when args are empty). The intent test cannot catch the classifier bugs because it computes the expectation with the same function. The offload test does not cover `/agent` or the hybrid planner's decision call. Critical paths therefore look covered while the production behavior is untested.
- **Fix:** Add integration tests with the real generator/prompt (or a recording model) for injection and scoping; freeze expected tools from golden data instead of recomputing; extend the offload test to `/agent`, `_check_rate_limit`, `get_cached_response`, and `_plan_tools`.

### [Low] F-51 — Decision span attributes are overwritten per question

- **Location:** `backend/src/rag/agent.py:159`, `backend/src/rag/generator.py:311`
- **Category:** standards
- **Severity:** Low
- **Evidence:**

  ```python
  for name, question in questions.items():
      span.set_attribute("decision.question_name", name)
      span.set_attribute("decision.type", question.type)
      ...
      span.set_attribute("decision.probability", float(answer.probability))
  ```

- **Impact:** A multi-question decision call (the calibration harness sends two) writes the same attribute keys repeatedly; only the last question's name/type/probability survive. Per-question observability is lost, and the duplicated implementation in `agent.py` and `generator.py` can drift.
- **Fix:** Namespace attributes (`decision.{name}.probability`) or emit one span event per question; factor the helper into one module.

### [Low] F-52 — Decision answer probabilities are not range-validated

- **Location:** `backend/src/rag/decision_client.py:166`
- **Category:** api-contract
- **Severity:** Low
- **Evidence:**

  ```python
  if answer_type == "noul":
      return float(payload.get("noul", 0.0))
  ...
  if answer_type == "score":
      return max(float(value) for value in probabilities.values())
  ```

- **Impact:** A malformed/negative/out-of-range probability is accepted as-is; it is compared to thresholds before any clamp (`_jev_grounding_score` clamps later, but the sound-gate and calibration do not). A missing answer silently becomes `0.0`, indistinguishable from a genuine “no”. Malformed payload values can raise `ValueError` mid-parse.
- **Fix:** Clamp/validate every probability to `[0,1]`, and return a sentinel/raise for missing answers so callers can distinguish “no” from “missing”.

### [Low] F-53 — Response cache is not user/tenant scoped and reuses another user's `query_id`

- **Location:** `backend/src/rag/cache.py:16`, `backend/src/rag/router.py:514`
- **Category:** security
- **Severity:** Low
- **Evidence:**

  ```python
  key = f"rag:response:{get_query_hash(query)}"   # query text only
  ...
  return RAGQueryResponse(query_id=cached.get("query_id", 0), ...)
  ```

- **Impact:** All users share cache entries. The cached `query_id` belongs to whichever user populated the cache, so other users receive a foreign id (and `model_used="cache"`); feedback on that id correctly fails ownership checks, but the id leak and cache-based cross-user answer sharing are undesirable for any future per-tenant data.
- **Fix:** Include the user/tenant (and authorization scope) in the cache key, or store the answer without a `query_id` and return `None` on cache hits.

### [Low] F-54 — `rag_pipeline` returns raw exception text

- **Location:** `backend/src/rag/rag_pipeline.py:97`
- **Category:** standards
- **Severity:** Low
- **Evidence:**

  ```python
  except Exception as e:
      logger.error(f"RAG pipeline failed: {e}")
      return {"error": str(e), "answer": "I encountered an error processing your request."}
  ```

- **Impact:** Internal provider/DB error strings (URLs, SQL, model names) are returned to callers. It is used by the eval baseline and could be reused elsewhere; unlike the router, it does not sanitize the error.
- **Fix:** Log the detail and return a generic error code/message.

### [Low] F-55 — `get_error_context` matches the key against both columns and is not ATM-scoped; messages are untruncated

- **Location:** `backend/src/mcp/tools/structured.py:324`
- **Category:** data-correctness
- **Severity:** Low
- **Evidence:**

  ```python
  sql = ("SELECT id, timestamp, source, atm_id, event_type, severity, message FROM events "
         "WHERE correlation_id = %s OR transaction_id = %s ORDER BY timestamp DESC LIMIT %s")
  key = correlation_id or transaction_id
  cur.execute(sql, (key, key, ...))
  ```

- **Impact:** A correlation id that happens to equal another row's transaction id pulls unrelated events, and the OR can defeat indexes. There is no `atm_id` filter, so a trace can cross ATMs. Unlike `search_events`, messages are not truncated, so a large payload can blow the LLM context.
- **Fix:** Build the WHERE clause for only the supplied column (`correlation_id = %s` or `transaction_id = %s`), add an optional `atm_id`, and truncate messages.

### [Low] F-56 — `_get_query_by_id` falls back to a global lookup for anonymous users

- **Location:** `backend/src/rag/router.py:931`
- **Category:** security
- **Severity:** Low
- **Evidence:**

  ```python
  if user_id is not None:
      cur.execute("... WHERE id = %s AND user_id = %s", (query_id, user_id))
  else:
      cur.execute("... WHERE id = %s", (query_id,))   # any user's row
  ```

- **Impact:** When the username cannot be resolved (`user_id is None`), any query id is considered found, so an anonymous caller can submit feedback against arbitrary queries (feedback pollution) and probe id existence.
- **Fix:** Deny feedback when `user_id is None` (or require the anonymous row's `user_id IS NULL`), never fall back to a global id lookup.

### [Low] F-57 — `sanitize_query` uses a fragile denylist (including a non-ASCII literal) and is inconsistently applied

- **Location:** `backend/src/rag/utils.py:180`
- **Category:** llm-safety
- **Severity:** Low
- **Evidence:**

  ```python
  dangerous_patterns = [
      r"ignore\s+(previous|above|all)\s+(instructions?|rules?|prompt)",
      r"system\s*:\s*", r"<\s*system\s*>",
      r"you\s+are\s+(now|假装)",        # stray non-ASCII literal
      r"forget\s+(everything|all|your)",
  ]
  ```

- **Impact:** The denylist is trivially bypassed (“disregard prior…”, unicode spacing, other languages), can corrupt legitimate queries (`system:` in a diagnostic question), and is only applied to the retrieval string/cache key while raw queries reach the generator (see the High finding). The stray `假装` suggests unfinished instrumentation.
- **Fix:** Remove the homoglyph, treat sanitization as defense-in-depth only (not a control), and apply a consistent, documented policy to both retrieval and generation inputs.

### [Low] F-58 — `RAG_SAMPLES=0/negative` crashes the self-consistency executor

- **Location:** `backend/src/rag/generator.py:556`, `backend/src/rag/config.py:35`
- **Category:** resource
- **Severity:** Low
- **Evidence:**

  ```python
  self.self_consistency_samples = int(os.getenv("RAG_SAMPLES", "3"))
  ...
  with ThreadPoolExecutor(max_workers=num_samples) as executor:
  ```

- **Impact:** `ThreadPoolExecutor(max_workers=0)` raises `ValueError`, and a large/unbounded value can fan out huge numbers of LLM calls and cost. A single env typo breaks every query (or creates a cost incident).
- **Fix:** Clamp `self_consistency_samples` to a sane range (e.g. 1–5) at config load and disable self-consistency when `<= 0`.
