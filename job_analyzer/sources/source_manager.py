"""Source manager and source health tracker.

Dynamically orchestrates source adapters, manages health metrics,
and maps discovered jobs into canonical jobs and JobSourceReferences.
"""

from __future__ import annotations
import time
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session

from config.settings import settings
from database.connection import get_db
from database.models import (
    Job as JobModel,
    JobSource as JobSourceModel,
    JobSourceReference,
    SourceHealth,
    SystemEvent
)
from job_analyzer.models import RawJob, QualityCheckResult, DeduplicationResult
from job_analyzer.sources.base import BaseJobSourceConnector
from job_analyzer.sources.yc_source import YCJobSourceConnector
from job_analyzer.sources.company_careers import DirectCompanyCareersConnector
from job_analyzer.quality_filter import JobQualityFilter
from job_analyzer.deduplicator import JobDeduplicator


class JobSourceAdapter:
    """Wrapper adapting source connectors with unified telemetry and health reporting."""

    def __init__(self, connector: BaseJobSourceConnector):
        self.connector = connector
        self.source_id = connector.source_id
        self.name = connector.name

    def discover_jobs(self, limit: int = 25) -> tuple[List[RawJob], int, Optional[str]]:
        """Fetch jobs and return (jobs, latency_ms, error_message)."""
        start = time.time()
        try:
            jobs = self.connector.fetch_jobs(limit=limit)
            latency_ms = int((time.time() - start) * 1000)
            return jobs, latency_ms, None
        except Exception as e:
            latency_ms = int((time.time() - start) * 1000)
            return [], latency_ms, str(e)


class SourceManager:
    """Central registry and controller for all approved job sources."""

    def __init__(self, session: Optional[Session] = None):
        self.session = session
        self.quality_filter = JobQualityFilter()
        self.adapters: Dict[str, JobSourceAdapter] = {}
        self._register_default_adapters()

    def _register_default_adapters(self) -> None:
        self.register_adapter(JobSourceAdapter(YCJobSourceConnector()))
        self.register_adapter(JobSourceAdapter(DirectCompanyCareersConnector()))

    def register_adapter(self, adapter: JobSourceAdapter) -> None:
        self.adapters[adapter.source_id] = adapter

    def get_enabled_adapters(self, session: Session) -> List[JobSourceAdapter]:
        enabled_db_sources = session.query(JobSourceModel).filter_by(enabled=True).all()
        enabled_ids = {s.id for s in enabled_db_sources}
        return [adapter for sid, adapter in self.adapters.items() if sid in enabled_ids]

    def update_source_health(
        self,
        session: Session,
        source_id: str,
        success: bool,
        discovered_count: int,
        rejected_count: int,
        latency_ms: int,
        error_msg: Optional[str] = None
    ) -> None:
        """Update health records in the database."""
        now = datetime.now(timezone.utc)
        health = session.query(SourceHealth).filter_by(source_id=source_id).first()
        if not health:
            health = SourceHealth(
                source_id=source_id,
                jobs_discovered=0,
                jobs_rejected=0,
                http_errors=0,
                avg_response_time_ms=0.0
            )
            session.add(health)

        if success:
            health.last_successful_run = now
            health.jobs_discovered = (health.jobs_discovered or 0) + discovered_count
            health.jobs_rejected = (health.jobs_rejected or 0) + rejected_count
            health.is_healthy = True
            health.error_message = None
            current_avg = health.avg_response_time_ms or 0.0
            # Rolling average
            health.avg_response_time_ms = round(
                (current_avg * 0.7) + (latency_ms * 0.3), 1
            ) if current_avg > 0 else float(latency_ms)
        else:
            health.last_failure = now
            health.http_errors = (health.http_errors or 0) + 1
            health.is_healthy = False
            health.error_message = error_msg

        session.commit()

    def ingest_canonical_job(
        self,
        session: Session,
        raw_job: RawJob,
        deduplicator: JobDeduplicator
    ) -> tuple[Optional[JobModel], str]:
        """Ingest job as a global canonical job with JobSourceReference.
        
        Returns (JobModel or None, outcome_code)
        """
        # Quality Filter
        q_res: QualityCheckResult = self.quality_filter.evaluate(raw_job)
        if not q_res.is_acceptable:
            return None, "QUALITY_REJECTED"

        # Deduplication
        d_res: DeduplicationResult = deduplicator.check_duplicate(raw_job)
        if d_res.is_duplicate and d_res.existing_job_id:
            # Map as a secondary reference to the canonical existing job
            existing_job = session.query(JobModel).filter_by(job_id=d_res.existing_job_id).first()
            if existing_job:
                ref = JobSourceReference(
                    job_id=existing_job.job_id,
                    source_id=raw_job.source_id,
                    source_url=raw_job.source_url,
                    job_url=raw_job.job_url,
                    application_url=raw_job.application_url,
                    raw_payload_json=raw_job.raw_metadata
                )
                session.add(ref)
                session.commit()
            return existing_job, "DUPLICATE_REFERENCE_LINKED"
        elif d_res.is_duplicate:
            return None, "DUPLICATE_SKIPPED"

        # Create new canonical Job
        canonical_job = JobModel(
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
            is_test_data=False,
            status="DISCOVERED"
        )
        session.add(canonical_job)
        session.flush()

        # Create primary Source Reference
        primary_ref = JobSourceReference(
            job_id=canonical_job.job_id,
            source_id=raw_job.source_id,
            source_url=raw_job.source_url,
            job_url=raw_job.job_url,
            application_url=raw_job.application_url,
            raw_payload_json=raw_job.raw_metadata
        )
        session.add(primary_ref)
        session.commit()

        return canonical_job, "NEW_CANONICAL_CREATED"
