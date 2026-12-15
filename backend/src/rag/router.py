"""FastAPI router for Agentic RAG diagnostic assistant."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections import defaultdict
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from backend.src.cache import get_redis_client
from backend.src.rag.config import config
from backend.src.rag.telemetry import record_trace

from backend.src.database.connection import get_cursor
from backend.src.rag.schemas import (
    RAGQueryRequest,
    RAGQueryResponse,
    RAGFeedbackRequest,
    RAGFeedbackResponse,
    RAGHistoryResponse,
    RAGStatsResponse,
    AnomalyStatsResponse,
    SourceChunk,
    AgentQueryRequest,
    AgentQueryResponse,
)
from backend.src.rag.retriever import get_retriever
from backend.src.rag.generator import get_generator
from backend.src.rag.uncertainty import get_uncertainty_estimator
from backend.src.rag.cache import get_cached_response, set_cached_response
from backend.src.rag.utils import (
    sanitize_query,
    extract_atm_id_from_query,
    detect_query_intent,
    classify_query_type,
    _extract_anomaly_type_from_query,
    QueryType,
)
from backend.src.auth.auth_router import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/rag", tags=["RAG"])

RATE_LIMIT_WINDOW = 60
RATE_LIMIT_MAX_REQUESTS = 10
_query_timestamps: dict[str, list[float]] = defaultdict(list)
_rate_limit_lock = threading.Lock()


def _check_rate_limit(user_key: str) -> None:
    """Check if user has exceeded rate limit using Redis sorted sets (distributed)
    with in-memory fallback when Redis is unavailable.
    """
    client = get_redis_client()
    if client is None:
        return _check_rate_limit_in_memory(user_key)

    now = time.time()
    window_start = now - RATE_LIMIT_WINDOW
    key = f"ratelimit:{user_key}"

    try:
        pipe = client.pipeline()
        pipe.zremrangebyscore(key, 0, window_start)
        pipe.zadd(key, {f"{now}:{id(user_key)}": now})
        pipe.zcard(key)
        pipe.expire(key, RATE_LIMIT_WINDOW + 10)
        results = pipe.execute()
    except Exception as exc:
        # RAG-38: a Redis outage must degrade to the in-memory limiter,
        # not surface as an unhandled 500 on every RAG request.
        logger.warning("Redis rate limit failed, using in-memory fallback: %s", exc)
        return _check_rate_limit_in_memory(user_key)

    request_count = results[2]
    if request_count > RATE_LIMIT_MAX_REQUESTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded ({RATE_LIMIT_MAX_REQUESTS} requests per minute). Please wait before trying again.",
        )


def _check_rate_limit_in_memory(user_key: str) -> None:
    """In-memory rate limit fallback when Redis is unavailable."""
    now = time.time()
    cutoff = now - RATE_LIMIT_WINDOW
    with _rate_limit_lock:
        _query_timestamps[user_key] = [
            t for t in _query_timestamps[user_key] if t > cutoff
        ]
        if len(_query_timestamps[user_key]) >= RATE_LIMIT_MAX_REQUESTS:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded ({RATE_LIMIT_MAX_REQUESTS} requests per minute). Please wait before trying again.",
            )
        _query_timestamps[user_key].append(now)


def _default_cache_profile(
    *,
    top_k,
    error_only,
    most_recent_first,
    include_uncertainty,
    enable_reflexion,
    enable_citation_grounding,
    enable_self_consistency,
    atm_id,
    anomaly_type,
) -> bool:
    """True when a request matches the exact default profile the response
    cache is keyed for. Cache reads and writes both gate on this so a
    response generated under custom top_k/flags can never poison the key
    a default-profile request reads."""
    return (
        top_k in (None, 0, config.retrieval_top_k)
        and error_only in (None, config.error_only)
        and most_recent_first in (None, config.most_recent_first)
        and include_uncertainty in (None, True)
        and enable_reflexion in (None, config.reflexion_enabled)
        and enable_citation_grounding in (None, config.citation_grounding_enabled)
        and enable_self_consistency in (None, config.self_consistency_enabled)
        and not atm_id
        and not anomaly_type
    )


async def _run_champion_query(
    *,
    query: str,
    sanitized_query: str,
    atm_id: Optional[str],
    top_k: Optional[int],
    current_user: dict,
    cacheable: bool = True,
) -> Optional[RAGQueryResponse]:
    """Try the agentic champion. Returns response on hit, None on miss when
    fallback is enabled, raises HTTPException when fallback is disabled."""
    from backend.src.rag.agent import run_agent_query
    from backend.src.rag.agent_types import AgentMode

    try:
        agent_result = await run_agent_query(
            query=sanitized_query,
            atm_id=atm_id,
            mode=AgentMode.AGENTIC,
            top_k=top_k,
        )
    except Exception as e:
        logger.warning("Agentic champion error, legacy fallback: %s", e)
        if not config.champion_fallback:
            logger.error("Agentic champion failed", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Query processing failed due to an internal error.",
            )
        return None
    if agent_result.get("error") or not agent_result.get("sources"):
        if not config.champion_fallback:
            if not agent_result.get("sources"):
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="No relevant logs found for your query. Try rephrasing or check if the data generator is running.",
                )
            logger.error("Agentic champion failed: %s", agent_result.get("error"))
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Query processing failed due to an internal error.",
            )
        logger.warning(
            "Agentic champion miss, falling back to legacy: %s",
            agent_result.get("error") or "no sources",
        )
        return None
    # Postgres/Redis persistence below blocks; offload it from the event loop.
    user_id = await asyncio.to_thread(
        _get_user_id_from_username, current_user.get("sub", "")
    )
    query_id = await asyncio.to_thread(
        _save_query_history,
        user_id=user_id,
        query=query,
        answer=agent_result["answer"],
        uncertainty_score=agent_result.get("uncertainty_score", 0.5),
    )
    if query_id is None:
        query_id = await asyncio.to_thread(
            _save_query_history_fallback,
            query=query,
            answer=agent_result["answer"],
            uncertainty_score=agent_result.get("uncertainty_score", 0.5),
        )
    await asyncio.to_thread(
        _save_agent_trace, query_id, agent_result.get("agent_trace")
    )
    if cacheable:
        await asyncio.to_thread(
            set_cached_response,
            sanitized_query,
            {**agent_result, "query_id": query_id},
            current_user.get("sub", "anonymous"),
        )
    return RAGQueryResponse(
        query_id=query_id,
        answer=agent_result["answer"],
        sources=[SourceChunk(**s) for s in agent_result["sources"]],
        uncertainty_score=agent_result.get("uncertainty_score", 0.5),
        confidence_level=agent_result.get("confidence_level", "medium"),
        is_uncertain=agent_result.get("is_uncertain", False),
        recommendation=agent_result.get("recommendation", "Review recommended"),
        model_used=agent_result.get("model_used", "agentic"),
        self_consistency_score=agent_result.get("self_consistency_score"),
        verbalized_confidence=agent_result.get("verbalized_confidence"),
        grounding_score=agent_result.get("grounding_score"),
        generation_variance=agent_result.get("generation_variance"),
        cross_encoder_used=agent_result.get("cross_encoder_used", False),
        was_revised=agent_result.get("was_revised", False),
        critique_text=agent_result.get("critique_text"),
    )


def _retrieve_legacy_chunks(
    retriever,
    *,
    sanitized_query: str,
    atm_id: Optional[str],
    top_k: Optional[int],
    anomaly_type: Optional[str],
    error_only: bool,
    most_recent_first: bool,
) -> list:
    """Retrieve chunks for the legacy path; raise 404 when none are found."""
    chunks = retriever.retrieve(
        query=sanitized_query,
        atm_id=atm_id,
        top_k=top_k,
        anomaly_type=anomaly_type,
        temporal_boost=True,
        error_only=error_only,
        most_recent_first=most_recent_first,
    )
    if not chunks:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No relevant logs found for your query. Try rephrasing or check if the data generator is running.",
        )
    return chunks


def _generate_legacy_response(
    generator,
    *,
    query: str,
    chunks: list,
    query_type,
    enable_reflexion: bool,
    enable_citation_grounding: bool,
    enable_self_consistency: bool,
):
    """Run the generator for the legacy path."""
    return generator.generate(
        query=query,
        chunks=chunks,
        query_type=query_type,
        enable_reflexion=enable_reflexion,
        enable_citation_grounding=enable_citation_grounding,
        enable_self_consistency=enable_self_consistency,
    )


def _estimate_legacy_uncertainty(
    uncertainty_estimator,
    *,
    query: str,
    chunks: list,
    response,
    include_uncertainty: bool,
):
    """Estimate uncertainty for the legacy path, or None when disabled."""
    if not include_uncertainty:
        return None
    return uncertainty_estimator.estimate(
        query=query,
        chunks=chunks,
        self_consistency_score=response.self_consistency_score,
        verbalized_confidence=response.verbalized_confidence,
        grounding_score=response.grounding_score,
    )


def _persist_legacy_query(
    *,
    query: str,
    answer: str,
    uncertainty_score: float,
    current_user: dict,
) -> Optional[int]:
    """Save a legacy query, falling back to a NULL-user row for anonymous users."""
    user_id = _get_user_id_from_username(current_user.get("sub", ""))
    query_id = _save_query_history(
        user_id=user_id,
        query=query,
        answer=answer,
        uncertainty_score=uncertainty_score,
    )
    if query_id is None:
        query_id = _save_query_history_fallback(
            query=query,
            answer=answer,
            uncertainty_score=uncertainty_score,
        )
    return query_id


def _build_legacy_response(
    *,
    response,
    uncertainty,
    query_id: Optional[int],
) -> RAGQueryResponse:
    """Assemble the RAGQueryResponse for the legacy path."""
    return RAGQueryResponse(
        query_id=query_id,
        answer=response.text,
        sources=[
            SourceChunk(
                text=c.text,
                chunk_id=c.chunk_id,
                atm_id=c.atm_id,
                timestamp=c.timestamp,
                confidence_score=c.confidence_score,
            )
            for c in response.sources
        ],
        uncertainty_score=uncertainty.final_confidence if uncertainty else 0.5,
        confidence_level=uncertainty.confidence_level if uncertainty else "medium",
        is_uncertain=uncertainty.is_uncertain if uncertainty else False,
        recommendation=uncertainty.recommendation
        if uncertainty
        else "Review recommended",
        model_used=response.model,
        self_consistency_score=response.self_consistency_score,
        verbalized_confidence=response.verbalized_confidence,
        grounding_score=response.grounding_score,
        generation_variance=uncertainty.generation_variance if uncertainty else None,
        cross_encoder_used=response.cross_encoder_used,
        was_revised=response.was_revised,
        critique_text=response.critique_text if response.critique_text else None,
    )


def _build_legacy_cache_payload(
    *,
    response,
    uncertainty,
    query_id: Optional[int],
) -> dict:
    """Build the response-cache payload for the legacy path."""
    return {
        "query_id": query_id,
        "answer": response.text,
        "sources": [
            {
                "text": c.text,
                "chunk_id": c.chunk_id,
                "atm_id": c.atm_id,
                "timestamp": c.timestamp,
                "confidence_score": c.confidence_score,
            }
            for c in response.sources
        ],
        "uncertainty_score": uncertainty.final_confidence if uncertainty else 0.5,
        "confidence_level": uncertainty.confidence_level if uncertainty else "medium",
        "is_uncertain": uncertainty.is_uncertain if uncertainty else False,
        "recommendation": uncertainty.recommendation
        if uncertainty
        else "Review recommended",
        "model_used": response.model,
        "self_consistency_score": response.self_consistency_score,
        "verbalized_confidence": response.verbalized_confidence,
        "grounding_score": response.grounding_score,
        "cross_encoder_used": response.cross_encoder_used,
        "was_revised": response.was_revised,
        "critique_text": response.critique_text,
    }


def _run_legacy_query(
    *,
    query: str,
    sanitized_query: str,
    query_type,
    atm_id: Optional[str],
    anomaly_type: Optional[str],
    error_only: bool,
    most_recent_first: bool,
    top_k: Optional[int],
    include_uncertainty: bool,
    enable_reflexion: bool,
    enable_citation_grounding: bool,
    enable_self_consistency: bool,
    current_user: dict,
) -> RAGQueryResponse:
    """Direct retriever+generator path (legacy fallback)."""
    retriever = get_retriever()
    generator = get_generator()
    uncertainty_estimator = get_uncertainty_estimator()

    chunks = _retrieve_legacy_chunks(
        retriever,
        sanitized_query=sanitized_query,
        atm_id=atm_id,
        top_k=top_k,
        anomaly_type=anomaly_type,
        error_only=error_only,
        most_recent_first=most_recent_first,
    )
    response = _generate_legacy_response(
        generator,
        query=sanitized_query,
        chunks=chunks,
        query_type=query_type,
        enable_reflexion=enable_reflexion,
        enable_citation_grounding=enable_citation_grounding,
        enable_self_consistency=enable_self_consistency,
    )
    uncertainty = _estimate_legacy_uncertainty(
        uncertainty_estimator,
        query=sanitized_query,
        chunks=chunks,
        response=response,
        include_uncertainty=include_uncertainty,
    )
    query_id = _persist_legacy_query(
        query=query,
        answer=response.text,
        uncertainty_score=uncertainty.final_confidence if uncertainty else 0.5,
        current_user=current_user,
    )
    result = _build_legacy_response(
        response=response, uncertainty=uncertainty, query_id=query_id
    )

    if _default_cache_profile(
        top_k=top_k,
        error_only=error_only,
        most_recent_first=most_recent_first,
        include_uncertainty=include_uncertainty,
        enable_reflexion=enable_reflexion,
        enable_citation_grounding=enable_citation_grounding,
        enable_self_consistency=enable_self_consistency,
        atm_id=atm_id,
        anomaly_type=anomaly_type,
    ):
        set_cached_response(
            sanitized_query,
            _build_legacy_cache_payload(
                response=response, uncertainty=uncertainty, query_id=query_id
            ),
            current_user.get("sub", "anonymous"),
        )

    return result


@router.post("/query", response_model=RAGQueryResponse)
async def query(
    request: RAGQueryRequest,
    req: Request,
    current_user: dict = Depends(get_current_user),
):
    """Query the diagnostic assistant with Agentic RAG capabilities.

    Features:
    - Self-consistency scoring via multi-sample generation
    - LLM verbalized confidence estimation
    - Reflexion (self-critique with automatic regeneration)
    - Citation grounding verification
    - Cross-encoder reranking (if sentence-transformers available)
    """
    try:
        user_key = current_user.get("sub", "anonymous")
        await asyncio.to_thread(_check_rate_limit, user_key)

        sanitized_query = sanitize_query(request.query)

        query_type = classify_query_type(request.query)

        if query_type == QueryType.STATS:
            return await _handle_stats_query(
                query=request.query,
                atm_id=request.atm_id or extract_atm_id_from_query(request.query),
                anomaly_type=_extract_anomaly_type_from_query(request.query),
                current_user=current_user,
            )

        atm_id = request.atm_id or extract_atm_id_from_query(request.query)
        anomaly_type = _extract_anomaly_type_from_query(request.query)

        query_intent = detect_query_intent(request.query)
        error_only = (
            query_intent.error_only
            if request.error_only is None
            else request.error_only
        )
        most_recent_first = (
            query_intent.most_recent_first
            if request.most_recent_first is None
            else request.most_recent_first
        )

        # Only use cache for the default request profile the cache key was
        # built for — custom top_k/flag responses must not be read or written.
        use_cache = _default_cache_profile(
            top_k=request.top_k,
            error_only=request.error_only,
            most_recent_first=request.most_recent_first,
            include_uncertainty=request.include_uncertainty,
            enable_reflexion=request.enable_reflexion,
            enable_citation_grounding=request.enable_citation_grounding,
            enable_self_consistency=request.enable_self_consistency,
            atm_id=request.atm_id,
            anomaly_type=anomaly_type,
        )
        cached = (
            await asyncio.to_thread(
                get_cached_response,
                sanitized_query,
                current_user.get("sub", "anonymous"),
            )
            if use_cache
            else None
        )
        if cached:
            return await asyncio.to_thread(
                _build_cached_query_response, cached, user_key, request.query
            )

        # Champion = agentic (RAG_CHAMPION=agentic default). Fall back to legacy
        # direct retriever+generator when the agent errors or returns no sources.
        # End-to-end per-query deadline: one slow provider/retriever must not
        # tie up a worker thread-pool slot for many minutes (audit RAG-16).
        budget = config.llm_request_budget_s

        if config.champion == "agentic":
            try:
                async with asyncio.timeout(budget):
                    champion_result = await _run_champion_query(
                        query=request.query,
                        sanitized_query=sanitized_query,
                        atm_id=atm_id,
                        top_k=request.top_k,
                        current_user=current_user,
                        cacheable=use_cache,
                    )
            except asyncio.TimeoutError:
                raise HTTPException(
                    status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                    detail="Query processing timed out.",
                )
            if champion_result is not None:
                return champion_result

        # Legacy path blocks on retriever/LLM/Postgres/Redis I/O; run it off
        # the event loop.
        try:
            async with asyncio.timeout(budget):
                return await asyncio.to_thread(
                    _run_legacy_query,
                    query=request.query,
                    sanitized_query=sanitized_query,
                    query_type=query_type,
                    atm_id=atm_id,
                    anomaly_type=anomaly_type,
                    error_only=error_only,
                    most_recent_first=most_recent_first,
                    top_k=request.top_k,
                    include_uncertainty=request.include_uncertainty,
                    enable_reflexion=request.enable_reflexion,
                    enable_citation_grounding=request.enable_citation_grounding,
                    enable_self_consistency=request.enable_self_consistency,
                    current_user=current_user,
                )
        except asyncio.TimeoutError:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Query processing timed out.",
            )

    except HTTPException:
        raise
    except Exception:
        logger.error("RAG query failed", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Query processing failed due to an internal error.",
        )


@router.post("/agent", response_model=AgentQueryResponse)
async def agent_query(
    request: AgentQueryRequest,
    req: Request,
    current_user: dict = Depends(get_current_user),
):
    """Run a query through the agentic loop (LLM-planned tools) or the hybrid
    deterministic planner, then synthesize with the RAG generator.

    Response mirrors POST /api/rag/query plus an additive `agent_trace`.
    """
    try:
        user_key = current_user.get("sub", "anonymous")
        await asyncio.to_thread(_check_rate_limit, user_key)

        sanitized_query = sanitize_query(request.query)
        atm_id = request.atm_id or extract_atm_id_from_query(request.query)

        # Everything that changes the response shape is part of the key.
        cache_key = (
            f"rag:agent:{request.mode}:{atm_id or 'none'}:"
            f"{request.top_k or 'default'}:{int(request.include_trace)}:"
            f"{sanitized_query}"
        )
        cached = await asyncio.to_thread(get_cached_response, cache_key, user_key)
        if cached:
            # A cached answer still needs a query id for feedback; never reuse
            # the id from the response that populated the cache.
            return await asyncio.to_thread(
                _build_cached_agent_response, cached, user_key, request.query
            )

        # Lazy import: agent.py pulls in langchain + MCP machinery at import time.
        from backend.src.rag.agent import run_agent_query
        from backend.src.rag.agent_types import AgentMode

        # End-to-end per-query deadline (audit RAG-16).
        budget = config.llm_request_budget_s
        try:
            async with asyncio.timeout(budget):
                result = await run_agent_query(
                    query=sanitized_query,
                    atm_id=atm_id,
                    mode=AgentMode(request.mode),
                    top_k=request.top_k,
                )
        except asyncio.TimeoutError:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Query processing timed out.",
            )

        if result.get("error"):
            logger.error("Agent query failed: %s", result.get("error"))
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Query processing failed due to an internal error.",
            )

        if not result["sources"]:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No relevant logs found for your query. Try rephrasing or check if the data generator is running.",
            )

        user_id = await asyncio.to_thread(_get_user_id_from_username, user_key)
        query_id = await asyncio.to_thread(
            _save_query_history,
            user_id,
            request.query,
            result["answer"],
            result["uncertainty_score"],
        )
        if query_id is None:
            query_id = await asyncio.to_thread(
                _save_query_history_fallback,
                request.query,
                result["answer"],
                result["uncertainty_score"],
            )
        await asyncio.to_thread(_save_agent_trace, query_id, result.get("agent_trace"))

        if not request.include_trace:
            result.pop("agent_trace", None)

        result["query_id"] = query_id
        # Do not reuse an id across users who hit the same cached answer.
        await asyncio.to_thread(
            set_cached_response,
            cache_key,
            {k: v for k, v in result.items() if k != "query_id"},
            user_key,
        )
        return AgentQueryResponse(**result)

    except HTTPException:
        raise
    except Exception:
        logger.error("Agent query failed", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Query processing failed due to an internal error.",
        )


def _submit_feedback_sync(username: str, query_id: int, feedback) -> Optional[int]:
    """Sync feedback path (user lookup + ownership + insert); run off-loop."""
    user_id = _get_user_id_from_username(username)
    query_row = _get_query_by_id(query_id, user_id)
    if not query_row:
        return None
    with get_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO rag_feedback (query_id, feedback_rating)
            VALUES (%s, %s)
            RETURNING id
            """,
            (query_id, feedback),
        )
        return cur.fetchone()["id"]


def _fetch_history_sync(username: str, limit: int, offset: int):
    """Sync history fetch (user lookup + rows/count); run off-loop."""
    user_id = _get_user_id_from_username(username)
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT id, query_text, answer_text, uncertainty_score, created_at
            FROM rag_queries
            WHERE user_id = %s
            ORDER BY created_at DESC
            LIMIT %s OFFSET %s
            """,
            (user_id, limit, offset),
        )
        rows = cur.fetchall()
        cur.execute(
            "SELECT COUNT(*) as total FROM rag_queries WHERE user_id = %s",
            (user_id,),
        )
        total = cur.fetchone()["total"]
    history = [
        {
            "id": row["id"],
            "query_text": row["query_text"],
            "answer_text": row["answer_text"],
            "uncertainty_score": row["uncertainty_score"],
            "created_at": row["created_at"].isoformat() if row["created_at"] else "",
        }
        for row in rows
    ]
    return history, total


def _fetch_stats_sync():
    """Sync stats fetch (Chroma stats + query count); run off-loop."""
    retriever = get_retriever()
    collection_stats = retriever.get_collection_stats()
    with get_cursor() as cur:
        cur.execute("SELECT COUNT(*) as total FROM rag_queries")
        total_queries = cur.fetchone()["total"]
    return collection_stats, total_queries


def _fetch_anomaly_stats_sync(atm_id, anomaly_type):
    """Sync anomaly-stats aggregates; run off-loop."""
    with get_cursor() as cur:
        base_where = "WHERE 1=1"
        params = []
        if atm_id:
            base_where += " AND atm_id = %s"
            params.append(atm_id)
        if anomaly_type:
            base_where += " AND anomaly_type = %s"
            params.append(anomaly_type)
        cur.execute(f"SELECT COUNT(*) as total FROM anomalies {base_where}", params)
        total = cur.fetchone()["total"]
        cur.execute(
            f"""SELECT anomaly_type, COUNT(*) as count FROM anomalies {base_where}
                AND anomaly_type IS NOT NULL GROUP BY anomaly_type""",
            params,
        )
        by_type = {row["anomaly_type"]: row["count"] for row in cur.fetchall()}
        cur.execute(
            f"""SELECT atm_id, COUNT(*) as count FROM anomalies {base_where}
                AND atm_id IS NOT NULL GROUP BY atm_id""",
            params,
        )
        by_atm = {row["atm_id"]: row["count"] for row in cur.fetchall()}
        cur.execute(
            f"""SELECT severity, COUNT(*) as count FROM anomalies {base_where}
                AND severity IS NOT NULL GROUP BY severity""",
            params,
        )
        by_severity = {row["severity"]: row["count"] for row in cur.fetchall()}
        cur.execute(
            f"SELECT COUNT(*) as active FROM anomalies {base_where} AND is_active = 1",
            params,
        )
        active = cur.fetchone()["active"]
        cur.execute(
            f"SELECT COUNT(*) as resolved FROM anomalies {base_where} AND is_active = 0",
            params,
        )
        resolved = cur.fetchone()["resolved"]
    return total, by_type, by_atm, by_severity, active, resolved


@router.post("/feedback", response_model=RAGFeedbackResponse)
async def provide_feedback(
    request: RAGFeedbackRequest,
    current_user: dict = Depends(get_current_user),
):
    """Provide feedback on a RAG response."""
    try:
        # RAG-37: sync Postgres work runs off the event loop.
        feedback_id = await asyncio.to_thread(
            _submit_feedback_sync,
            current_user.get("sub", ""),
            request.query_id,
            request.feedback,
        )
        if feedback_id is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Query not found",
            )
        logger.info(f"User feedback for query {request.query_id}: {request.feedback}")
        return RAGFeedbackResponse(
            success=True,
            id=feedback_id,
            message="Feedback recorded. Thank you for helping improve accuracy.",
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Feedback submission failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to submit feedback",
        )


@router.get("/history", response_model=RAGHistoryResponse)
async def get_history(
    limit: int = 20,
    offset: int = 0,
    current_user: dict = Depends(get_current_user),
):
    """Get query history for current user."""
    try:
        history, total = await asyncio.to_thread(
            _fetch_history_sync, current_user.get("sub", ""), limit, offset
        )
        return RAGHistoryResponse(history=history, total=total)
    except Exception as e:
        logger.error(f"History retrieval failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve history",
        )


@router.get("/stats", response_model=RAGStatsResponse)
async def get_stats(
    current_user: dict = Depends(get_current_user),
):
    """Get RAG system statistics."""
    try:
        collection_stats, total_queries = await asyncio.to_thread(_fetch_stats_sync)
        return RAGStatsResponse(
            collection_chunks=collection_stats.get("total_chunks", 0),
            total_queries=total_queries,
        )
    except Exception as e:
        logger.error(f"Stats retrieval failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve stats",
        )


@router.get("/anomalies/stats", response_model=AnomalyStatsResponse)
async def get_anomaly_stats(
    atm_id: Optional[str] = None,
    anomaly_type: Optional[str] = None,
    current_user: dict = Depends(get_current_user),
):
    """Get anomaly statistics from database - direct DB query for stats queries."""
    try:
        total, by_type, by_atm, by_severity, active, resolved = await asyncio.to_thread(
            _fetch_anomaly_stats_sync, atm_id, anomaly_type
        )
        return AnomalyStatsResponse(
            total=total,
            by_type=by_type,
            by_atm=by_atm,
            by_severity=by_severity,
            active=active,
            resolved=resolved,
        )
    except Exception as e:
        logger.error(f"Anomaly stats retrieval failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve anomaly stats",
        )


def _save_agent_trace(query_id: Optional[int], trace) -> None:
    """Persist per-request agent loop telemetry (D15) via telemetry.record_trace."""
    record_trace(query_id, trace)


def _get_user_id_from_username(username: str) -> Optional[int]:
    """Look up the database user ID from a username."""
    if not username:
        return None
    try:
        with get_cursor() as cur:
            cur.execute("SELECT id FROM users WHERE username = %s", (username,))
            row = cur.fetchone()
            return row["id"] if row else None
    except Exception as e:
        logger.warning(f"Failed to resolve user_id for '{username}': {e}")
        return None


def _save_query_history(
    user_id: Optional[int],
    query: str,
    answer: str,
    uncertainty_score: float,
) -> Optional[int]:
    """Save query to history. Returns the inserted query_id or None."""
    if user_id is None:
        return None
    try:
        with get_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO rag_queries (user_id, query_text, answer_text, uncertainty_score)
                VALUES (%s, %s, %s, %s)
                RETURNING id
                """,
                (user_id, query, answer, uncertainty_score),
            )
            row = cur.fetchone()
            return row["id"] if row else None
    except Exception as e:
        logger.warning(f"Failed to save query history: {e}")
        return None


def _save_query_history_fallback(
    query: str,
    answer: str,
    uncertainty_score: float,
) -> Optional[int]:
    """Save query history for anonymous/unresolved users.

    Stored with user_id NULL so the rows stay queryable (stats, audit) without
    polluting any real user's history — previously they were misattributed to
    the admin account.
    """
    try:
        with get_cursor(commit=True) as cur:
            cur.execute(
                """
                INSERT INTO rag_queries (user_id, query_text, answer_text, uncertainty_score)
                VALUES (NULL, %s, %s, %s)
                RETURNING id
                """,
                (query, answer, uncertainty_score),
            )
            row = cur.fetchone()
            return row["id"] if row else None
    except Exception as e:
        logger.warning(f"Fallback query history save failed: {e}")
        return None


def _build_cached_query_response(
    cached: dict, user_key: str, query: str
) -> RAGQueryResponse:
    """Mint a fresh history row for a /query cache hit (RAG-53).

    Mirrors the /agent path: a cached answer still needs its own query id
    for feedback; never reuse the id from the response that populated
    the cache (it may belong to another user's equivalent query).
    """
    user_id = _get_user_id_from_username(user_key)
    query_id = _save_query_history(
        user_id=user_id,
        query=query,
        answer=cached["answer"],
        uncertainty_score=cached.get("uncertainty_score", 0.5),
    )
    if query_id is None:
        query_id = _save_query_history_fallback(
            query=query,
            answer=cached["answer"],
            uncertainty_score=cached.get("uncertainty_score", 0.5),
        )
    return RAGQueryResponse(
        query_id=query_id or 0,
        answer=cached["answer"],
        sources=[
            SourceChunk(
                text=s["text"],
                chunk_id=s["chunk_id"],
                atm_id=s["atm_id"],
                timestamp=s["timestamp"],
                confidence_score=s["confidence_score"],
            )
            for s in cached.get("sources", [])
        ],
        uncertainty_score=cached.get("uncertainty_score", 0.5),
        confidence_level=cached.get("confidence_level", "medium"),
        is_uncertain=cached.get("is_uncertain", False),
        recommendation=cached.get("recommendation", "Review recommended"),
        model_used="cache",
        self_consistency_score=cached.get("self_consistency_score"),
        verbalized_confidence=cached.get("verbalized_confidence"),
        grounding_score=cached.get("grounding_score"),
        cross_encoder_used=cached.get("cross_encoder_used", False),
        was_revised=cached.get("was_revised", False),
        critique_text=cached.get("critique_text"),
    )


def _build_cached_agent_response(
    cached: dict, user_key: str, query: str
) -> AgentQueryResponse:
    """Persist a feedback row for a cache hit and attach its fresh id."""
    user_id = _get_user_id_from_username(user_key)
    query_id = _save_query_history(
        user_id=user_id,
        query=query,
        answer=cached["answer"],
        uncertainty_score=cached.get("uncertainty_score", 0.5),
    )
    if query_id is None:
        query_id = _save_query_history_fallback(
            query=query,
            answer=cached["answer"],
            uncertainty_score=cached.get("uncertainty_score", 0.5),
        )
    return AgentQueryResponse(**{**cached, "query_id": query_id})


def _get_query_by_id(query_id: int, user_id: Optional[int]) -> Optional[dict]:
    """Get query by ID for its owner only.

    RAG-56: an unresolved/anonymous user gets no global fallback lookup —
    feedback requires an owned query row.
    """
    if query_id is None or user_id is None:
        return None
    try:
        with get_cursor() as cur:
            cur.execute(
                """
                SELECT id, query_text, answer_text, uncertainty_score
                FROM rag_queries
                WHERE id = %s AND user_id = %s
                """,
                (query_id, user_id),
            )
            row = cur.fetchone()
            return dict(row) if row else None
    except Exception:
        return None


async def _handle_stats_query(
    query: str,
    atm_id: Optional[str],
    anomaly_type: Optional[str],
    current_user: dict,
) -> RAGQueryResponse:
    """Handle stats queries by directly querying the database."""
    try:
        base_where = "WHERE 1=1"
        params = []

        if atm_id:
            base_where += " AND atm_id = %s"
            params.append(atm_id)
        if anomaly_type:
            base_where += " AND anomaly_type = %s"
            params.append(anomaly_type)

        def _fetch_stats():
            with get_cursor() as cur:
                cur.execute(
                    f"SELECT COUNT(*) as total FROM anomalies {base_where}", params
                )
                total = cur.fetchone()["total"]

                cur.execute(
                    f"""SELECT anomaly_type, COUNT(*) as count FROM anomalies {base_where}
                        AND anomaly_type IS NOT NULL GROUP BY anomaly_type ORDER BY count DESC""",
                    params,
                )
                by_type = {row["anomaly_type"]: row["count"] for row in cur.fetchall()}

                cur.execute(
                    f"""SELECT atm_id, COUNT(*) as count FROM anomalies {base_where}
                        AND atm_id IS NOT NULL GROUP BY atm_id ORDER BY count DESC""",
                    params,
                )
                by_atm = {row["atm_id"]: row["count"] for row in cur.fetchall()}

                cur.execute(
                    f"""SELECT severity, COUNT(*) as count FROM anomalies {base_where}
                        AND severity IS NOT NULL GROUP BY severity""",
                    params,
                )
                by_severity = {row["severity"]: row["count"] for row in cur.fetchall()}

                cur.execute(
                    f"SELECT COUNT(*) as active FROM anomalies {base_where} AND is_active = 1",
                    params,
                )
                active = cur.fetchone()["active"]

                cur.execute(
                    f"SELECT COUNT(*) as resolved FROM anomalies {base_where} AND is_active = 0",
                    params,
                )
                resolved = cur.fetchone()["resolved"]

            return total, by_type, by_atm, by_severity, active, resolved

        # Five Postgres aggregates block; run the cursor block off the event loop.
        total, by_type, by_atm, by_severity, active, resolved = await asyncio.to_thread(
            _fetch_stats
        )

        answer_lines = [
            f"Total anomalies: {total}",
            f"Active: {active}",
            f"Resolved: {resolved}",
            "",
            "By Type:",
        ]
        for atype, count in sorted(by_type.items(), key=lambda x: -x[1]):
            answer_lines.append(f"  {atype}: {count}")

        if by_atm:
            answer_lines.append("")
            answer_lines.append("By ATM:")
            for atm, count in sorted(by_atm.items(), key=lambda x: -x[1]):
                answer_lines.append(f"  {atm}: {count}")

        if by_severity:
            answer_lines.append("")
            answer_lines.append("By Severity:")
            for severity, count in sorted(by_severity.items(), key=lambda x: -x[1]):
                answer_lines.append(f"  {severity}: {count}")

        answer = "\n".join(answer_lines)

        return RAGQueryResponse(
            answer=answer,
            sources=[],
            uncertainty_score=1.0,
            confidence_level="high",
            is_uncertain=False,
            recommendation="Stats query - no uncertainty",
            model_used="db_stats",
        )

    except Exception:
        logger.error("Stats query handling failed", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to process stats query due to an internal error.",
        )
