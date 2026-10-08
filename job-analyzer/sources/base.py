"""Base class for approved job source connectors."""

from __future__ import annotations
from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional
from job_analyzer.models import RawJob
from config.settings import settings


class BaseJobSourceConnector(ABC):
    """Abstract interface that every approved job source must implement."""

    def __init__(self, source_id: str, name: str, url: str):
        self.source_id = source_id
        self.name = name
        self.url = url
        self.policy = settings.load_sources_config().get("policy", {})
        self.blacklist = self.policy.get("explicit_blacklist", [])

    def is_url_blacklisted(self, target_url: str) -> bool:
        """Enforce strict exclusion of generic portals and aggregators."""
        lowered = target_url.lower()
        for banned in self.blacklist:
            if banned in lowered:
                return True
        return False

    @abstractmethod
    def fetch_jobs(self, limit: int = 50) -> List[RawJob]:
        """Fetch and normalize job postings from this source."""
        pass
