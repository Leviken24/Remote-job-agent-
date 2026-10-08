"""AI Provider abstraction layer with caching and usage tracking.

Allows swapping between local Ollama, cloud LLMs, or mock testing
without modifying upstream matching or resume engines.
"""

from __future__ import annotations
import hashlib
import json
import time
from abc import ABC, abstractmethod
from typing import Optional, Dict, Any
import requests

from config.settings import settings
from database.connection import get_db
from database.models import AIUsage


class BaseAIProvider(ABC):
    """Abstract interface for all LLM providers."""

    def __init__(self, provider_name: str, default_model: str):
        self.provider_name = provider_name
        self.default_model = default_model
        self._memory_cache: Dict[str, Dict[str, Any]] = {}

    def _get_cache_key(self, prompt: str, model: str) -> str:
        content = f"{self.provider_name}:{model}:{prompt.strip()}"
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    @abstractmethod
    def generate_json(
        self,
        prompt: str,
        user_id: Optional[str] = None,
        operation_type: str = "ANALYZE_JOB",
        model: Optional[str] = None,
        timeout: int = 15
    ) -> Optional[Dict[str, Any]]:
        """Generate structured JSON output from LLM."""
        pass


class OllamaProvider(BaseAIProvider):
    """Concrete AI provider connecting to local Ollama instance."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        default_model: Optional[str] = None
    ):
        base = base_url or settings.ollama_base_url
        model = default_model or settings.ollama_model
        super().__init__(provider_name="ollama", default_model=model)
        self.base_url = base

    def generate_json(
        self,
        prompt: str,
        user_id: Optional[str] = None,
        operation_type: str = "ANALYZE_JOB",
        model: Optional[str] = None,
        timeout: int = 15
    ) -> Optional[Dict[str, Any]]:
        target_model = model or self.default_model
        cache_key = self._get_cache_key(prompt, target_model)

        # 1. Check in-memory cache to save compute and time
        if cache_key in self._memory_cache:
            self._record_usage(
                user_id=user_id,
                operation_type=operation_type,
                model=target_model,
                latency_ms=0,
                cached=True
            )
            return self._memory_cache[cache_key]

        start_time = time.time()
        url = f"{self.base_url}/api/generate"
        payload = {
            "model": target_model,
            "prompt": prompt,
            "stream": False,
            "format": "json"
        }

        try:
            resp = requests.post(url, json=payload, timeout=timeout)
            latency_ms = int((time.time() - start_time) * 1000)

            if resp.status_code == 200:
                raw_response = resp.json().get("response", "")
                parsed = json.loads(raw_response)
                
                # Cache response
                self._memory_cache[cache_key] = parsed
                
                self._record_usage(
                    user_id=user_id,
                    operation_type=operation_type,
                    model=target_model,
                    latency_ms=latency_ms,
                    cached=False
                )
                return parsed

        except Exception:
            pass

        return None

    def _record_usage(
        self,
        user_id: Optional[str],
        operation_type: str,
        model: str,
        latency_ms: int,
        cached: bool
    ) -> None:
        """Persist AI execution telemetry for cost tracking and auditing."""
        try:
            with get_db() as session:
                record = AIUsage(
                    user_id=user_id,
                    operation_type=operation_type,
                    provider=self.provider_name,
                    model=model,
                    latency_ms=latency_ms,
                    cached=cached
                )
                session.add(record)
                session.commit()
        except Exception:
            pass


class MockTestAIProvider(BaseAIProvider):
    """Deterministic mock provider used strictly in unit tests."""

    def __init__(self, canned_response: Optional[Dict[str, Any]] = None):
        super().__init__(provider_name="mock_test", default_model="mock-v1")
        self.canned_response = canned_response or {"status": "ok", "mock": True}

    def generate_json(
        self,
        prompt: str,
        user_id: Optional[str] = None,
        operation_type: str = "TEST",
        model: Optional[str] = None,
        timeout: int = 5
    ) -> Optional[Dict[str, Any]]:
        return self.canned_response


def get_default_ai_provider() -> BaseAIProvider:
    """Factory function returning the configured active AI provider."""
    return OllamaProvider()
