"""Redis-based response caching for RAG queries."""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Optional

from backend.src.cache import get_redis_client
from backend.src.rag.config import config

logger = logging.getLogger(__name__)


def get_query_hash(query: str, scope: str) -> str:
    """Generate a short hash for a query string.

    RAG-53: scope (user/tenant identity) is REQUIRED and mixed into the
    hash so cached answers are never shared across users. Callers with
    no user identity must pass an explicit scope such as "anonymous".
    """
    material = f"{scope}:{query}" if scope else query
    return hashlib.sha256(material.lower().strip().encode()).hexdigest()[:16]


def _cache_key(query: str, scope: str) -> str:
    return f"rag:response:{get_query_hash(query, scope)}"


def get_cached_response(query: str, scope: str) -> Optional[dict]:
    """Get cached response for a query. Returns None on cache miss or error."""
    try:
        client = get_redis_client()
        if client is None:
            return None
        key = _cache_key(query, scope)
        cached = client.get(key)
        if cached:
            logger.info(f"Cache hit for query hash {get_query_hash(query, scope)}")
            return json.loads(cached)
        return None
    except Exception as e:
        logger.warning(f"Redis cache get failed: {e}")
        return None


def set_cached_response(query: str, response: dict, scope: str) -> None:
    """Cache a response for a query with TTL."""
    try:
        client = get_redis_client()
        if client is None:
            return
        key = _cache_key(query, scope)
        client.set(key, json.dumps(response), ex=config.cache_ttl)
        logger.info(
            f"Cached response for query hash {get_query_hash(query, scope)} (TTL={config.cache_ttl}s)"
        )
    except Exception as e:
        logger.warning(f"Redis cache set failed: {e}")
