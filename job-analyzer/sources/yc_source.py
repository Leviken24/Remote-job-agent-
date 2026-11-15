"""Y Combinator Work at a Startup connector."""

from __future__ import annotations
import re
import urllib.parse
from typing import List, Optional, Dict, Any
import requests
from bs4 import BeautifulSoup

from job_analyzer.sources.base import BaseJobSourceConnector
from job_analyzer.models import RawJob


class YCJobSourceConnector(BaseJobSourceConnector):
    """Connector for Y Combinator Work at a Startup & YC Jobs Directory."""

    YC_JOBS_BASE_URL = "https://www.ycombinator.com"
    YC_JOBS_URL = "https://www.ycombinator.com/jobs"

    def __init__(
        self,
        source_id: str = "yc-workatastartup",
        name: str = "Y Combinator Work at a Startup",
        url: str = "https://www.workatastartup.com",
        min_request_interval_seconds: float = 0.35
    ):
        super().__init__(source_id, name, url, min_request_interval_seconds=min_request_interval_seconds)
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }

    def fetch_jobs(self, limit: int = 25) -> List[RawJob]:
        """Discover live jobs from Y Combinator directory with rate-limiting."""
        discovered: List[RawJob] = []

        try:
            self.enforce_rate_limit()
            resp = requests.get(self.YC_JOBS_URL, headers=self.headers, timeout=12)
            if resp.status_code != 200:
                return discovered

            # Extract job links
            # Pattern: /companies/[company-slug]/jobs/[job-id]-[role-slug]
            links = re.findall(
                r'href=[\"\'](/companies/[^\"\']+/jobs/[^\"\']+)[\"\']',
                resp.text
            )
            # Deduplicate links preserving order
            unique_links = list(dict.fromkeys(links))[:limit]

            for rel_link in unique_links:
                job_full_url = urllib.parse.urljoin(self.YC_JOBS_BASE_URL, rel_link)
                
                # Enforce blacklist policy
                if self.is_url_blacklisted(job_full_url):
                    continue

                job_item = self._fetch_job_details(job_full_url, rel_link)
                if job_item:
                    discovered.append(job_item)

        except Exception as e:
            # Gracefully handle connection errors or timeouts
            pass

        return discovered

    def _fetch_job_details(self, job_url: str, rel_path: str) -> Optional[RawJob]:
        """Fetch individual job page and parse structured fields with rate-limiting."""
        try:
            self.enforce_rate_limit()
            resp = requests.get(job_url, headers=self.headers, timeout=10)
            if resp.status_code != 200:
                return None

            soup = BeautifulSoup(resp.text, "html.parser")

            # Extract Company Name from URL or page
            # /companies/<company>/jobs/...
            parts = rel_path.strip("/").split("/")
            company_slug = parts[1].replace("-", " ").title() if len(parts) >= 2 else "YC Startup"

            # Role Title
            h1 = soup.find("h1")
            role_title = h1.text.strip() if h1 else "Software Engineer"

            # Clean full text description
            # Usually inside description containers or article
            body_container = (
                soup.find("div", class_=lambda c: c and "job-description" in c.lower())
                or soup.find("article")
                or soup.find("main")
            )
            description = body_container.get_text(separator="\n").strip() if body_container else soup.get_text()

            # Application URL
            app_url = None
            for a in soup.find_all("a", href=True):
                href = a["href"]
                text = a.text.strip().lower()
                if "apply" in text or "workatastartup.com/application" in href:
                    app_url = urllib.parse.urljoin(self.YC_JOBS_BASE_URL, href)
                    break

            if not app_url:
                app_url = job_url

            # Remote hint detection
            text_lower = soup.get_text().lower()
            remote_hint = "UNKNOWN"
            if "fully remote" in text_lower or "100% remote" in text_lower:
                remote_hint = "FULLY_REMOTE"
            elif "remote" in text_lower and "hybrid" not in text_lower:
                remote_hint = "REMOTE_CANDIDATE"
            elif "hybrid" in text_lower:
                remote_hint = "HYBRID"
            elif "onsite" in text_lower or "in-office" in text_lower:
                remote_hint = "ONSITE"

            return RawJob(
                company=company_slug,
                role=role_title,
                description=description[:8000],
                source_id=self.source_id,
                source_url=self.url,
                job_url=job_url,
                application_url=app_url,
                remote_status_hint=remote_hint,
                categories=["Software Engineering", "Startup"],
                raw_metadata={"company_slug": company_slug, "source_type": "startup_accelerator"}
            )
        except Exception:
            return None
