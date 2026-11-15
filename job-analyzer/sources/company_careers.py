"""Official direct company career pages and ATS connector."""

from __future__ import annotations
import urllib.parse
from typing import List, Optional, Dict, Any
import requests

from job_analyzer.sources.base import BaseJobSourceConnector
from job_analyzer.models import RawJob
from config.settings import settings


class DirectCompanyCareersConnector(BaseJobSourceConnector):
    """Connector for official direct career pages and verified company ATS boards (Greenhouse, Lever, Ashby)."""

    def __init__(
        self,
        source_id: str = "official-company-careers",
        name: str = "Verified Direct Company Careers",
        url: str = "direct://official-career-pages",
        min_request_interval_seconds: float = 0.25
    ):
        super().__init__(source_id, name, url, min_request_interval_seconds=min_request_interval_seconds)

    def _load_configured_companies(self) -> List[Dict[str, str]]:
        """Load configured remote employer targets from config/sources.json."""
        try:
            sources_cfg = settings.load_sources_config()
            for s in sources_cfg.get("sources", []):
                if s.get("id") == self.source_id:
                    cfg_comps = s.get("discovery_config", {}).get("verified_companies")
                    if cfg_comps and isinstance(cfg_comps, list):
                        return cfg_comps
        except Exception:
            pass

        # Fallback default verified remote-first tech employers
        return [
            {"token": "canonical", "name": "Canonical", "ats": "greenhouse"},
            {"token": "gitlab", "name": "GitLab", "ats": "greenhouse"},
            {"token": "duckduckgo", "name": "DuckDuckGo", "ats": "greenhouse"},
            {"token": "automattic", "name": "Automattic", "ats": "greenhouse"},
            {"token": "linear", "name": "Linear", "ats": "ashby"}
        ]

    def fetch_jobs_from_greenhouse(self, company_board_token: str, company_name: str) -> List[RawJob]:
        """Fetch jobs directly from official Greenhouse public API."""
        self.enforce_rate_limit()
        api_url = f"https://boards-api.greenhouse.io/v1/boards/{company_board_token}/jobs?content=true"
        jobs: List[RawJob] = []

        try:
            resp = requests.get(api_url, timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                for item in data.get("jobs", []):
                    job_url = item.get("absolute_url")
                    if not job_url or self.is_url_blacklisted(job_url):
                        continue

                    title = item.get("title", "")
                    content = item.get("content", "")
                    location = item.get("location", {}).get("name", "")

                    remote_hint = "UNKNOWN"
                    loc_lower = location.lower()
                    if "remote" in loc_lower or "remote" in title.lower():
                        remote_hint = "FULLY_REMOTE" if "hybrid" not in loc_lower else "HYBRID"

                    jobs.append(RawJob(
                        company=company_name,
                        role=title,
                        description=content[:8000],
                        source_id=self.source_id,
                        source_url=f"https://boards.greenhouse.io/{company_board_token}",
                        job_url=job_url,
                        application_url=job_url,
                        location_raw=location,
                        remote_status_hint=remote_hint,
                        categories=["Software Engineering", "Direct Careers"],
                        raw_metadata={"ats": "greenhouse", "board_token": company_board_token}
                    ))
        except Exception:
            pass

        return jobs

    def fetch_jobs_from_lever(self, company_id: str, company_name: str) -> List[RawJob]:
        """Fetch jobs directly from official Lever public API."""
        self.enforce_rate_limit()
        api_url = f"https://api.lever.co/v0/postings/{company_id}?mode=json"
        jobs: List[RawJob] = []

        try:
            resp = requests.get(api_url, timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                for item in data:
                    job_url = item.get("hostedUrl")
                    apply_url = item.get("applyUrl") or job_url
                    if not job_url or self.is_url_blacklisted(job_url):
                        continue

                    title = item.get("text", "")
                    desc = item.get("descriptionPlain", "")
                    categories = item.get("categories", {})
                    location = categories.get("location", "")
                    commitment = categories.get("commitment", "")

                    remote_hint = "UNKNOWN"
                    if "remote" in location.lower() or "remote" in commitment.lower() or "remote" in title.lower():
                        remote_hint = "FULLY_REMOTE"

                    jobs.append(RawJob(
                        company=company_name,
                        role=title,
                        description=desc[:8000],
                        source_id=self.source_id,
                        source_url=f"https://jobs.lever.co/{company_id}",
                        job_url=job_url,
                        application_url=apply_url,
                        location_raw=location,
                        remote_status_hint=remote_hint,
                        categories=["Software Engineering", "Direct Careers"],
                        raw_metadata={"ats": "lever", "company_id": company_id}
                    ))
        except Exception:
            pass

        return jobs

    def fetch_jobs_from_ashby(self, organization_slug: str, company_name: str) -> List[RawJob]:
        """Fetch jobs directly from official Ashby public Job Board API."""
        self.enforce_rate_limit()
        api_url = f"https://api.ashbyhq.com/posting-api/job-board/{organization_slug}"
        jobs: List[RawJob] = []

        try:
            resp = requests.get(api_url, timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                for item in data.get("jobs", []):
                    job_url = item.get("jobUrl") or f"https://jobs.ashbyhq.com/{organization_slug}/{item.get('id')}"
                    apply_url = item.get("applyUrl") or job_url
                    if not job_url or self.is_url_blacklisted(job_url):
                        continue

                    title = item.get("title", "")
                    desc = item.get("descriptionPlain") or item.get("descriptionHtml") or ""
                    location = item.get("location", "")
                    is_remote = item.get("isRemote", False)

                    remote_hint = "UNKNOWN"
                    if is_remote or "remote" in location.lower() or "remote" in title.lower():
                        remote_hint = "FULLY_REMOTE"

                    jobs.append(RawJob(
                        company=company_name,
                        role=title,
                        description=desc[:8000],
                        source_id=self.source_id,
                        source_url=f"https://jobs.ashbyhq.com/{organization_slug}",
                        job_url=job_url,
                        application_url=apply_url,
                        location_raw=location,
                        remote_status_hint=remote_hint,
                        categories=["Software Engineering", "Direct Careers"],
                        raw_metadata={"ats": "ashby", "organization_slug": organization_slug}
                    ))
        except Exception:
            pass

        return jobs

    def fetch_jobs(self, limit: int = 50) -> List[RawJob]:
        """Fetch jobs across configured direct company boards with rate-limiting."""
        all_jobs: List[RawJob] = []
        companies = self._load_configured_companies()

        for c in companies:
            token = c.get("token")
            comp_name = c.get("name", "Company")
            ats_type = c.get("ats", "").lower()

            if not token:
                continue

            if ats_type == "greenhouse":
                all_jobs.extend(self.fetch_jobs_from_greenhouse(token, comp_name))
            elif ats_type == "lever":
                all_jobs.extend(self.fetch_jobs_from_lever(token, comp_name))
            elif ats_type == "ashby":
                all_jobs.extend(self.fetch_jobs_from_ashby(token, comp_name))

            if len(all_jobs) >= limit:
                break

        return all_jobs[:limit]
