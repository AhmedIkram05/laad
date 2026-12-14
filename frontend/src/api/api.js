/*
 * API Helper
 * --------------------
 * Connects to backend API and attaches authentication headers.
 */

// Auth is carried by the backend's HttpOnly cookie (credentials: "include").
// Kept as a no-op so existing callers do not attach a bearer token.
export const getAuthHeaders = () => ({});

// Emitted when any API call sees 401 so the auth provider can clear its
// in-memory user and let ProtectedRoute send the user back to /login.
export const AUTH_EXPIRED_EVENT = "laad:auth-expired";

// Monotonic session epoch. Requests capture it when they start and include it
// in the expiry event; login/logout bump it so a late 401 from a previous
// session cannot clear a freshly authenticated one.
let authEpoch = 0;

export const getAuthEpoch = () => authEpoch;
export const beginAuthSession = () => {
    authEpoch += 1;
    return authEpoch;
};
export const notifyAuthExpired = (epoch = authEpoch) => {
    if (typeof window !== "undefined") {
        window.dispatchEvent(
            new CustomEvent(AUTH_EXPIRED_EVENT, { detail: { epoch } })
        );
    }
};

// Helper Function for Making API Requests (timeout + status-specific errors)
const DEFAULT_TIMEOUT_MS = 15000;
// CloudFront caps origin reads at 60s, so abort before the infrastructure does.
const RAG_TIMEOUT_MS = 55000;

export const request = async (endpoint, options = {}) => {
    const requestEpoch = authEpoch;
    const { headers: optionHeaders, timeoutMs, signal: externalSignal, ...restOptions } = options;
    const controller = new AbortController();
    // A caller-supplied signal must abort alongside the internal timeout abort.
    if (externalSignal) {
        if (externalSignal.aborted) controller.abort();
        else externalSignal.addEventListener("abort", () => controller.abort(), { once: true });
    }
    const timeout = setTimeout(
        () => controller.abort(),
        timeoutMs ?? DEFAULT_TIMEOUT_MS
    );
    let res;
    try {
        res = await fetch(endpoint, {
            headers: {
                ...getAuthHeaders(),
                ...(optionHeaders || {}),
            },
            credentials: "include",
            signal: controller.signal,
            ...restOptions,
        });
    } catch (e) {
        if (e?.name === "AbortError") {
            throw new Error("Request timed out. The assistant is slow — try again.");
        }
        throw e;
    } finally {
        clearTimeout(timeout);
    }

    if (!res.ok) {
        if (res.status === 404) {
            const err = new Error("Resource not found (404).");
            err.status = res.status;
            throw err;
        }
        if (res.status === 401) {
            notifyAuthExpired(requestEpoch);
            throw new Error("Session expired, please log in again.");
        }
        if (res.status === 429) {
            throw new Error("Too many requests. Please wait and try again.");
        }
        const err = new Error(`Request failed: ${res.status}`);
        err.status = res.status;
        throw err;
    }

    return res.json();
};

// Fetches a list of anomalies filtered by Completed state
// is_active: 1 = active only, 0 = resolved only, undefined/null = all
// hours: time range filter (default 24 hours)
// sort_by: 'score' (default, criticality), 'detected_at' (most recent), 'severity'
// detection_source: 'ML_ENSEMBLE', 'ZSCORE', 'HEURISTIC'
// atm_id: filter by specific ATM ID
// anomaly_type: filter by anomaly type (A1-A7, UNKNOWN)
// severity: filter by severity (CRITICAL, HIGH, MAJOR, LOW)
// entity_type: filter by entity type ('atm' or 'server')
// limit: server-side row cap (default 200) — the list pages paginate client-side
const ANOMALY_LIST_LIMIT = 200;
export const fetchAnomalies = (is_active = 1, hours = null, sort_by = 'score', detection_source = null, is_starred = null, atm_id = null, anomaly_type = null, severity = null, entity_type = null, offset = 0, limit = ANOMALY_LIST_LIMIT, signal = null) => {
    const params = new URLSearchParams();
    params.append('sort_by', sort_by);
    params.append('limit', limit);
    params.append('offset', offset);
    if (hours !== null && hours !== undefined) {
        const now = new Date();
        const from = new Date(now.getTime() - hours * 60 * 60 * 1000).toISOString();
        params.append('from_date', from);
    }
    if (is_active !== null && is_active !== undefined) {
        params.append('is_active', is_active);
    }
    if (detection_source) {
        params.append('detection_source', encodeURIComponent(detection_source));
    }
    if (is_starred !== null && is_starred !== undefined) {
        params.append('is_starred', is_starred);
    }
    if (atm_id) {
        params.append('atm_id', encodeURIComponent(atm_id));
    }
    if (anomaly_type) {
        params.append('anomaly_type', encodeURIComponent(anomaly_type));
    }
    if (severity) {
        params.append('severity', encodeURIComponent(severity));
    }
    if (entity_type) {
        params.append('entity_type', encodeURIComponent(entity_type));
    }
    return request(`/api/anomalies?${params.toString()}`, signal ? { signal } : undefined);
};

// Fetches all entity IDs (ATMs + servers) from the analytics entities endpoint
export const fetchEntities = () =>
    request("/api/analytics/entities");

// Fetches one anomaly by id (detail page must resolve the exact record)
export const fetchAnomalyById = (id, signal = null) =>
    request(`/api/anomalies/${id}`, signal ? { signal } : undefined);

// Fetches analysis data for a specific anomaly
export const fetchDetailedAnalysis = (anomaly_type, signal = null) =>
    request(`/api/analysis/detailed?Anomaly=${anomaly_type}`, signal ? { signal } : undefined);

// Toggles the "Starred" state of an anomaly
export const toggleStar = (id) =>
    request(`/api/anomalies/${id}/star`, {method: "PATCH",});

// Marks an anomaly completed (idempotent resolve)
export const toggleComplete = (id) =>
    request(`/api/anomalies/${id}/resolve`, {method: "PATCH",});

// Re-opens a completed anomaly (idempotent)
export const toggleActivate = (id) =>
    request(`/api/anomalies/${id}/activate`, {method: "PATCH",});

// Fetches anomaly metrics for dashboard analytics
export const fetchMetrics = (hours = 24, bucket_minutes = 60) =>
    request(`/api/analysis/metrics?hours=${hours}&bucket_minutes=${bucket_minutes}`);

// RAG Diagnostic Assistant API
export const queryRAG = (
    query,
    atm_id = null,
    top_k = 3,
    include_uncertainty = true,
    enable_reflexion = true,
    enable_citation_grounding = true,
    enable_self_consistency = true,
    signal,
) =>
    request("/api/rag/query", {
        method: "POST",
        timeoutMs: RAG_TIMEOUT_MS,
        signal,
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
            query,
            atm_id,
            top_k,
            include_uncertainty,
            enable_reflexion,
            enable_citation_grounding,
            enable_self_consistency,
        }),
    });

export const submitRAGFeedback = (query_id, feedback) =>
    request("/api/rag/feedback", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({query_id, feedback}),
    });

export const getRAGHistory = (limit = 20, offset = 0) =>
    request(`/api/rag/history?limit=${limit}&offset=${offset}`);

export const getRAGStats = () => request("/api/rag/stats");
