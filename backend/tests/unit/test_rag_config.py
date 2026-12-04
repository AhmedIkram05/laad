"""Tests for backend.src.rag.config."""

from __future__ import annotations

import os
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.rag


class TestRAGConfig:
    def test_defaults(self):
        with patch.dict(os.environ, {}, clear=True):
            from importlib import reload
            import backend.src.rag.config as cfg

            reload(cfg)
            config = cfg.RAGConfig()
            assert config.confidence_high_threshold == 0.8
            assert config.confidence_medium_threshold == 0.5
            assert config.retrieval_top_k == 10
            assert config.self_consistency_samples == 3
            assert config.temperature == 0.6
            assert config.chunk_truncate_length == 800
            assert config.llm_base_url == "https://api.inference.wandb.ai/v1"
            assert config.llm_model == "google/gemma-4-31B-it"
            assert config.redis_host == "localhost"
            assert config.redis_port == 6379
            assert config.cache_ttl == 300

    def test_env_override(self):
        with patch.dict(
            os.environ,
            {
                "RAG_TOP_K": "10",
                "RAG_TEMPERATURE": "0.9",
                "CONF_HIGH": "0.95",
                "REDIS_HOST": "myredis",
                "REDIS_PORT": "6380",
                "REDIS_CACHE_TTL": "600",
                "LLM_MODEL": "test-model",
            },
            clear=True,
        ):
            from importlib import reload
            import backend.src.rag.config as cfg

            reload(cfg)
            config = cfg.RAGConfig()
            assert config.retrieval_top_k == 10
            assert config.temperature == 0.9
            assert config.confidence_high_threshold == 0.95
            assert config.redis_host == "myredis"
            assert config.redis_port == 6380
            assert config.cache_ttl == 600
            assert config.llm_model == "test-model"

    @pytest.mark.parametrize("value", ["not-a-number", "0", "-1", "nan", "inf"])
    def test_invalid_llm_request_budget_falls_back(self, value):
        with patch.dict(os.environ, {"LLM_REQUEST_BUDGET_S": value}, clear=True):
            from importlib import reload
            import backend.src.rag.config as cfg

            reload(cfg)
            assert cfg.RAGConfig().llm_request_budget_s == 120.0

    def test_invalid_cache_ttl_falls_back(self):
        with patch.dict(os.environ, {"REDIS_CACHE_TTL": "not-a-number"}, clear=True):
            from importlib import reload
            import backend.src.rag.config as cfg

            reload(cfg)
            config = cfg.RAGConfig()
            assert config.cache_ttl == 300

    def test_is_configured_false_no_keys(self):
        with patch.dict(os.environ, {}, clear=True):
            from importlib import reload
            import backend.src.rag.config as cfg

            reload(cfg)
            config = cfg.RAGConfig()
            assert config.is_configured is False

    @pytest.mark.parametrize(
        "key",
        [
            "LLM_API_KEY",
            "WANDB_API_KEY",
            "OPENROUTER_API_KEY",
            "TYPESAFE_API_KEY",
        ],
    )
    def test_is_configured_with_any_key(self, key):
        with patch.dict(os.environ, {key: "test-key"}, clear=True):
            from importlib import reload
            import backend.src.rag.config as cfg

            reload(cfg)
            config = cfg.RAGConfig()
            assert config.is_configured is True

    def test_chat_provider_prefers_wandb_then_openrouter(self):
        with patch.dict(
            os.environ,
            {"LLM_API_KEY": "wandb-key", "OPENROUTER_API_KEY": "or-key"},
            clear=True,
        ):
            from importlib import reload
            import backend.src.rag.config as cfg

            reload(cfg)
            provider = cfg.RAGConfig().chat_provider
            assert provider["name"] == "llm"
            assert provider["api_key"] == "wandb-key"

        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "or-key"}, clear=True):
            reload(cfg)
            provider = cfg.RAGConfig().chat_provider
            assert provider["name"] == "openrouter"
            assert provider["api_key"] == "or-key"
            assert provider["base_url"] == cfg.OPENROUTER_BASE_URL
            assert provider["model"] == "google/gemma-4-31b-it"

    def test_openrouter_model_precedence(self):
        with patch.dict(
            os.environ,
            {
                "OPENROUTER_API_KEY": "or-key",
                "LLM_MODEL": "llm/model",
                "OPENROUTER_MODEL": "or/model",
            },
            clear=True,
        ):
            from importlib import reload
            import backend.src.rag.config as cfg

            reload(cfg)
            assert cfg.RAGConfig().chat_provider["model"] == "or/model"

        with patch.dict(
            os.environ,
            {"OPENROUTER_API_KEY": "or-key", "LLM_MODEL": "llm/model"},
            clear=True,
        ):
            reload(cfg)
            assert cfg.RAGConfig().chat_provider["model"] == "llm/model"

    def test_chat_provider_is_none_without_keys(self):
        with patch.dict(os.environ, {}, clear=True):
            from importlib import reload
            import backend.src.rag.config as cfg

            reload(cfg)
            assert cfg.RAGConfig().chat_provider is None
