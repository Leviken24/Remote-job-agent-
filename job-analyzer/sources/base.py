"""Base class for approved job source connectors."""

from __future__ import annotations
import time
from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional
from job_analyzer.models import RawJob
from config.settings import settings


class BaseJobSourceConnector(ABC):
    """Abstract interface that every approved job source must implement."""

    def __init__(
        self,
        source_id: str,
        name: str,
        url: str,
        min_request_interval_seconds: float = 0.5
    ):
        self.source_id = source_id
        self.name = name
        self.url = url
        self.min_request_interval_seconds = min_request_interval_seconds
        self._last_request_time: float = 0.0
        self.policy = settings.load_sources_config().get("policy", {})
        self.blacklist = self.policy.get("explicit_blacklist", [])

    def is_url_blacklisted(self, target_url: str) -> bool:
        """Enforce strict exclusion of generic portals and aggregators."""
        lowered = target_url.lower()
        for banned in self.blacklist:
            if banned in lowered:
                return True
        return False

    def enforce_rate_limit(self) -> None:
        """Enforce a polite pause between HTTP requests to respect source limits."""
        if self.min_request_interval_seconds <= 0:
            return
        elapsed = time.time() - self._last_request_time
        if elapsed < self.min_request_interval_seconds:
            time.sleep(self.min_request_interval_seconds - elapsed)
        self._last_request_time = time.time()

    @abstractmethod
    def fetch_jobs(self, limit: int = 50) -> List[RawJob]:
        """Fetch and normalize job postings from this source."""
        pass
