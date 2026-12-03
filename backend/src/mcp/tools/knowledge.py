"""Curated knowledge + collection-info tools (deterministic, no DB)."""

from __future__ import annotations

from backend.src.rag.retriever import get_retriever

# Curated anomaly-class knowledge. Deterministic — no LLM involved.
_ANOMALY_CLASSES = {
    "A1": {
        "name": "Network Timeout / Disconnect",
        "description": "Connectivity degradation or loss between the ATM and backend services.",
        "typical_sources": ["ATM_APP", "KAFKA", "TERMINAL_HANDLER"],
        "symptoms": [
            "NETWORK_DISCONNECT events",
            "request timeouts around 30s",
            "ERR-0040 / connection refused",
        ],
        "recommended_action": "Check network connectivity to the ATM, router/switch status and host availability; confirm recovery in Kafka.",
    },
    "A2": {
        "name": "Cash Cassette Depletion",
        "description": "Cash cassettes low or empty, causing dispense errors and the ATM going out of service.",
        "typical_sources": ["HARDWARE", "KAFKA"],
        "symptoms": [
            "CASSETTE_LOW / CASSETTE_EMPTY",
            "CASH_DISPENSE_ERROR",
            "atm_status Out of Service",
        ],
        "recommended_action": "Dispatch a cash replenishment crew, verify cassette fill levels and return the ATM to service.",
    },
    "A3": {
        "name": "JVM Memory Leak / OOM",
        "description": "JVM heap growth and GC thrashing that can end in an OutOfMemoryError.",
        "typical_sources": ["PROMETHEUS", "TERMINAL_HANDLER"],
        "symptoms": [
            "jvm_memory_used_bytes rising monotonically",
            "jvm_gc_pause_seconds_sum increasing",
            "OutOfMemoryError and process CPU saturation",
        ],
        "recommended_action": "Capture a heap dump before restarting, analyse retention paths and review recent code changes.",
    },
    "A4": {
        "name": "Container Restart Loop",
        "description": "A container restarts repeatedly, causing instability and repeated startup failures.",
        "typical_sources": ["GCP", "TERMINAL_HANDLER"],
        "symptoms": [
            "container/restart_count increasing",
            "repeated STARTUP events with changing container ids",
            "FATAL OutOfMemoryError at boot",
        ],
        "recommended_action": "Inspect container logs and resource limits; fix the startup failure or raise the memory limit before restarting.",
    },
    "A5": {
        "name": "Response Time Spike / Success Rate Drop",
        "description": "Elevated transaction latency combined with a falling transaction success rate.",
        "typical_sources": ["KAFKA", "ATM_APP"],
        "symptoms": [
            "response_time_ms spikes (e.g. 3.2s to 30s)",
            "transaction_success_rate drops sharply",
            "failure_count increases",
        ],
        "recommended_action": "Find slow queries or downstream timeouts, verify the ATM host path and scale if the load is real.",
    },
    "A6": {
        "name": "OS Memory Pressure",
        "description": "Host-level memory exhaustion that causes application timeouts.",
        "typical_sources": ["OS", "ATM_APP"],
        "symptoms": [
            "memory_usage_percent >= 90%",
            "cpu_usage_percent rising",
            "growing network_errors",
        ],
        "recommended_action": "Find the leaking process, review thread-pool exhaustion and add capacity or move the ATM to a larger host.",
    },
    "A7": {
        "name": "Out-of-Order / Malformed Sequence",
        "description": "Events arriving out of order or malformed (includes A7_OUT_OF_ORDER and A7_MALFORMED sub-tags).",
        "typical_sources": ["KAFKA", "PROMETHEUS"],
        "symptoms": [
            "offset gaps or stale timestamps",
            "null schema fields",
            "non-numeric metric values",
        ],
        "recommended_action": "Check producer/consumer offsets, validate payload schema and replay from the last good offset.",
    },
}


def get_anomaly_class_info(anomaly_class: str) -> dict:
    """Return curated knowledge about an anomaly class (A1..A7).

    Use to enrich answers with class-level context: what the class means, its
    typical sources, symptoms and the recommended action.

    Args:
        anomaly_class: One of A1..A7.

    Returns:
        {"anomaly_class", "name", "description", "typical_sources", "symptoms",
         "recommended_action"} or {"error": "unknown anomaly class"}.
    """
    info = _ANOMALY_CLASSES.get(anomaly_class.upper())
    if info is None:
        return {"error": f"unknown anomaly class {anomaly_class!r}; expected A1..A7"}
    return {"anomaly_class": anomaly_class.upper(), **info}


def get_rag_collection_stats() -> dict:
    """Return vector-store collection stats: total chunks and collection name.

    Useful for "how much data is indexed" questions and for sanity-checking
    retrieval coverage.

    Returns:
        {"total_chunks": N, "collection_name": "..."} or {"error": "..."}.
    """
    retriever = get_retriever()
    if retriever is None:
        return {"error": "vector store unavailable"}
    return retriever.get_collection_stats()
