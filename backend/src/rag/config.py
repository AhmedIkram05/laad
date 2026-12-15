"""RAG configuration and environment variables."""

from __future__ import annotations

import logging
import math
import os
from typing import Optional

logger = logging.getLogger(__name__)

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


def _env_int(name: str, default: int) -> int:
    """Parse one int env var; a bad value falls back for that var only."""
    try:
        return int(os.getenv(name, str(default)))
    except (ValueError, TypeError):
        logger.warning("Invalid %s, defaulting to %s", name, default)
        return default


def _env_float(name: str, default: float) -> float:
    """Parse one float env var; bad/non-finite falls back for that var only."""
    try:
        value = float(os.getenv(name, str(default)))
    except (ValueError, TypeError):
        logger.warning("Invalid %s, defaulting to %s", name, default)
        return default
    if not math.isfinite(value):
        logger.warning("Invalid %s, defaulting to %s", name, default)
        return default
    return value


def _env_bool(name: str, default: bool) -> bool:
    return os.getenv(name, "true" if default else "false").lower() == "true"


class RAGConfig:
    """Configuration for RAG diagnostic assistant."""

    def __init__(self):
        # W&B Serverless Inference (single provider for all LLM calls)
        self.llm_base_url: str = os.getenv(
            "LLM_BASE_URL", "https://api.inference.wandb.ai/v1"
        )
        self.llm_api_key: Optional[str] = os.getenv("LLM_API_KEY") or os.getenv(
            "WANDB_API_KEY"
        )
        self.llm_model: str = os.getenv("LLM_MODEL", "google/gemma-4-31B-it")
        try:
            self.llm_request_budget_s: float = float(
                os.getenv("LLM_REQUEST_BUDGET_S", "120")
            )
        except (ValueError, TypeError):
            self.llm_request_budget_s = 120.0
        if (
            not math.isfinite(self.llm_request_budget_s)
            or self.llm_request_budget_s <= 0
        ):
            logger.warning("Invalid LLM_REQUEST_BUDGET_S, defaulting to 120")
            self.llm_request_budget_s = 120.0

        self.chroma_host: str = os.getenv("CHROMA_HOST", "localhost")
        self.chroma_port: int = _env_int("CHROMA_PORT", 8001)
        self.chroma_collection: str = os.getenv("CHROMA_COLLECTION", "atm_logs")

        self.retrieval_top_k: int = _env_int("RAG_TOP_K", 10)
        # RAG-58: clamp sample count so 0/negative/huge values cannot crash
        # ThreadPoolExecutor or fan out unbounded LLM calls.
        self.self_consistency_samples: int = max(1, min(5, _env_int("RAG_SAMPLES", 3)))
        self.temperature: float = _env_float("RAG_TEMPERATURE", 0.6)
        self.confidence_high_threshold: float = _env_float("CONF_HIGH", 0.8)
        self.confidence_medium_threshold: float = _env_float("CONF_MEDIUM", 0.5)
        self.chunk_truncate_length: int = _env_int("RAG_CHUNK_TRUNCATE", 800)
        self.error_only: bool = _env_bool("RAG_ERROR_ONLY", True)
        self.anomaly_types: list[str] = [
            t.strip()
            for t in os.getenv(
                "RAG_ANOMALY_TYPES", "A1,A2,A3,A4,A5,A6,A7,UNKNOWN,NORMAL"
            ).split(",")
            if t.strip()
        ]
        self.most_recent_first: bool = _env_bool("RAG_MOST_RECENT_FIRST", True)
        self.reflexion_enabled: bool = _env_bool("RAG_REFLEXION", True)
        self.citation_grounding_enabled: bool = _env_bool(
            "RAG_CITATION_GROUNDING", True
        )
        self.self_consistency_enabled: bool = _env_bool("RAG_SELF_CONSISTENCY", True)
        self.cross_encoder_enabled: bool = _env_bool("RAG_CROSS_ENCODER", True)
        self.cross_encoder_model: str = os.getenv(
            "RAG_CROSS_ENCODER_MODEL", "cross-encoder/ms-marco-MiniLM-L-2-v2"
        )
        self.agent_max_rounds: int = _env_int("AGENT_MAX_ROUNDS", 2)
        self.agent_max_retries: int = _env_int("AGENT_MAX_RETRIES", 1)
        self.agent_grounding_retry_threshold: float = _env_float(
            "AGENT_GROUNDING_RETRY_THRESHOLD", 0.6
        )
        self.agent_max_llm_calls: int = _env_int("AGENT_MAX_LLM_CALLS", 24)
        self.hybrid_top_k: int = _env_int("RAG_HYBRID_TOP_K", 5)
        self.champion: str = os.getenv("RAG_CHAMPION", "agentic").lower()
        self.champion_fallback: bool = _env_bool("RAG_CHAMPION_FALLBACK", True)
        # 0 disables the client-side global rate limiter (eval runs).
        self.rate_limit_per_min: int = _env_int("RAG_RATE_LIMIT", 20)

        # OpenRouter serves the Jev decision endpoint and is the chat-LLM
        # fallback when no W&B key is present. Key resolves OPENROUTER_API_KEY
        # first, with TYPESAFE_API_KEY as the legacy alias.
        self.openrouter_api_key: Optional[str] = os.getenv("OPENROUTER_API_KEY") or (
            os.getenv("TYPESAFE_API_KEY")
        )
        self.openrouter_model: str = (
            os.getenv("OPENROUTER_MODEL")
            or os.getenv("LLM_MODEL")
            or "google/gemma-4-31b-it"
        )
        self.decision_provider: str = os.getenv(
            "RAG_DECISION_PROVIDER", "heuristic"
        ).lower()
        self.jev_model: str = os.getenv("RAG_JEV_MODEL", "typesafe/jev-1.13")
        self.jev_escalation_threshold: float = _env_float(
            "RAG_JEV_ESCALATION_THRESHOLD", 0.7
        )
        self.jev_timeout_seconds: float = _env_float("RAG_JEV_TIMEOUT_SECONDS", 15.0)
        # Optional Jev secondary citation verifier (default OFF: the
        # entity-overlap check is free and deterministic; Jev adds cost +
        # latency per query). After the try/except so a bad numeric env value
        # above can never skip this assignment.
        self.jev_grounding_check: bool = (
            os.getenv("RAG_JEV_GROUNDING_CHECK", "false").lower() == "true"
        )

        self.redis_host: str = os.getenv("REDIS_HOST", "localhost")
        try:
            self.redis_port: int = int(os.getenv("REDIS_PORT", "6379"))
        except (ValueError, TypeError):
            logger.warning("Invalid REDIS_PORT, defaulting to 6379")
            self.redis_port = 6379
        try:
            self.cache_ttl: int = int(os.getenv("REDIS_CACHE_TTL", "300"))
        except (ValueError, TypeError):
            logger.warning("Invalid REDIS_CACHE_TTL, defaulting to 300")
            self.cache_ttl = 300

        self._check_configured()

    def _check_configured(self) -> None:
        """Log warning if RAG is not fully configured."""
        if not self.chat_provider:
            logger.warning(
                "No LLM API keys set - RAG diagnostic assistant will not be available"
            )

    @property
    def chat_provider(self) -> Optional[dict]:
        """Resolve the chat-completions provider shared by every RAG path."""
        if self.llm_api_key:
            return {
                "name": "llm",
                "model": self.llm_model,
                "api_key": self.llm_api_key,
                "base_url": self.llm_base_url,
            }
        if self.openrouter_api_key:
            return {
                "name": "openrouter",
                "model": self.openrouter_model,
                "api_key": self.openrouter_api_key,
                "base_url": OPENROUTER_BASE_URL,
            }
        return None

    @property
    def is_configured(self) -> bool:
        """Check if RAG is configured with at least one API key."""
        return self.chat_provider is not None

    @property
    def is_production(self) -> bool:
        """Check if running in production mode."""
        return os.getenv("LAAD_ENV", "development") == "production"


config = RAGConfig()
