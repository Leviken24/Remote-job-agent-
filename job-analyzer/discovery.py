"""Job discovery coordinator.

Orchestrates multi-source discovery, quality filtration, deduplication,
and database persistence.
"""

from __future__ import annotations
import argparse
import sys
from pathlib import Path
from typing import List, Dict, Any

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from config.settings import settings
from database.connection import get_db, init_db
from database.models import Job as JobModel, JobSource as JobSourceModel
from job_analyzer.models import RawJob, DeduplicationResult, QualityCheckResult
from job_analyzer.sources.yc_source import YCJobSourceConnector
from job_analyzer.sources.company_careers import DirectCompanyCareersConnector
from job_analyzer.quality_filter import JobQualityFilter
from job_analyzer.deduplicator import JobDeduplicator


class DiscoveryCoordinator:
    """Manages the job discovery pipeline across all approved sources."""

    def __init__(self):
        init_db()
        self.quality_filter = JobQualityFilter()

    def get_active_connectors(self) -> List[Any]:
        """Instantiate connectors for currently enabled sources in allowlist."""
        sources_cfg = settings.load_sources_config()
        active_ids = {s["id"] for s in sources_cfg.get("sources", []) if s.get("is_active", True)}
        
        connectors = []
        if "yc-workatastartup" in active_ids or "yc-jobs-api" in active_ids:
            connectors.append(YCJobSourceConnector())
        if "official-company-careers" in active_ids:
            connectors.append(DirectCompanyCareersConnector())

        return connectors

    def run_discovery(self, limit_per_source: int = 15) -> Dict[str, Any]:
        """Execute discovery across all approved connectors with quality gating and deduplication."""
        connectors = self.get_active_connectors()
        total_discovered = 0
        quality_rejected = 0
        duplicates_skipped = 0
        newly_saved = 0
        saved_jobs_info = []

        with get_db() as session:
            deduplicator = JobDeduplicator(session)

            for connector in connectors:
                print(f"[*] Discovering from approved source: {connector.name}...")
                raw_jobs: List[RawJob] = connector.fetch_jobs(limit=limit_per_source)
                total_discovered += len(raw_jobs)

                for raw_job in raw_jobs:
                    # 1. Quality & scam sanity filter
                    q_res: QualityCheckResult = self.quality_filter.evaluate(raw_job)
                    if not q_res.is_acceptable:
                        quality_rejected += 1
                        continue

                    # 2. Multi-factor deduplication
                    d_res: DeduplicationResult = deduplicator.check_duplicate(raw_job)
                    if d_res.is_duplicate:
                        duplicates_skipped += 1
                        continue

                    # 3. Create new Job record in database
                    new_job = JobModel(
                        company=raw_job.company,
                        role=raw_job.role,
                        description=raw_job.description,
                        source=raw_job.source_id,
                        source_url=raw_job.source_url,
                        job_url=raw_job.job_url,
                        application_url=raw_job.application_url,
                        remote_status=raw_job.remote_status_hint or "UNKNOWN",
                        remote_confidence=0.5 if raw_job.remote_status_hint == "FULLY_REMOTE" else 0.0,
                        geographic_restriction="UNKNOWN",
                        legitimacy_status="UNKNOWN",
                        status="DISCOVERED"
                    )
                    session.add(new_job)
                    session.flush()

                    newly_saved += 1
                    saved_jobs_info.append({
                        "job_id": new_job.job_id,
                        "company": new_job.company,
                        "role": new_job.role,
                        "source": new_job.source,
                        "remote_hint": new_job.remote_status
                    })

            session.commit()

        return {
            "total_discovered": total_discovered,
            "quality_rejected": quality_rejected,
            "duplicates_skipped": duplicates_skipped,
            "newly_saved": newly_saved,
            "saved_jobs": saved_jobs_info
        }


def main():
    parser = argparse.ArgumentParser(description="Run Job Discovery across approved sources")
    parser.add_argument("--limit", "-l", type=int, default=10, help="Max jobs to fetch per source")
    args = parser.parse_args()

    print("=== Starting Remote Job Discovery ===")
    coordinator = DiscoveryCoordinator()
    report = coordinator.run_discovery(limit_per_source=args.limit)

    print("\n=== Discovery Summary ===")
    print(f"Total Discovered:     {report['total_discovered']}")
    print(f"Quality Rejected:     {report['quality_rejected']}")
    print(f"Duplicates Skipped:   {report['duplicates_skipped']}")
    print(f"Newly Added to DB:    {report['newly_saved']}")

    if report["saved_jobs"]:
        print("\n=== Sample Newly Discovered Jobs ===")
        for j in report["saved_jobs"][:5]:
            print(f"- [{j['source']}] {j['company']} : {j['role']} (Hint: {j['remote_hint']})")


if __name__ == "__main__":
    main()
