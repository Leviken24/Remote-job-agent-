"""Phase C Tests: Modular Approved Source Adapters, Telemetry & Rate-Limiting.

Tests:
1. Greenhouse Public API normalization into canonical RawJob.
2. Lever Public API normalization into canonical RawJob.
3. Ashby Public API normalization into canonical RawJob.
4. Rate-limiting and politeness enforcement.
5. Dynamic company configuration from allowlist.
6. Disabling sources dynamically without application restarts.
7. Telemetry & error logging in SourceHealth.
8. Unverified discovery state invariant (status="DISCOVERED", legitimacy_status="UNKNOWN").
9. Linking secondary sources into JobSourceReference upon duplicate detection.
"""

import unittest
import time
from unittest.mock import patch, MagicMock
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import (
    Base,
    Job as JobModel,
    JobSource as JobSourceModel,
    JobSourceReference,
    SourceHealth
)
from job_analyzer.models import RawJob
from job_analyzer.sources.base import BaseJobSourceConnector
from job_analyzer.sources.company_careers import DirectCompanyCareersConnector
from job_analyzer.sources.source_manager import SourceManager, JobSourceAdapter
from job_analyzer.deduplicator import JobDeduplicator


class TestPhaseCSourceAdapters(unittest.TestCase):

    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.session = self.Session()
        self.connector = DirectCompanyCareersConnector(min_request_interval_seconds=0.05)

    def tearDown(self):
        self.session.close()
        Base.metadata.drop_all(self.engine)

    @patch("requests.get")
    def test_greenhouse_api_normalization(self, mock_get):
        """Greenhouse API returns structured jobs normalized to RawJob."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "jobs": [
                {
                    "id": 12345,
                    "title": "Senior Cloud Infrastructure Engineer",
                    "absolute_url": "https://boards.greenhouse.io/canonical/jobs/12345",
                    "location": {"name": "Home Based - Americas (Remote)"},
                    "content": "<p>Build cloud-native systems with Python and Kubernetes.</p>"
                }
            ]
        }
        mock_get.return_value = mock_resp

        jobs = self.connector.fetch_jobs_from_greenhouse("canonical", "Canonical")
        self.assertEqual(len(jobs), 1)
        j = jobs[0]
        self.assertEqual(j.company, "Canonical")
        self.assertEqual(j.role, "Senior Cloud Infrastructure Engineer")
        self.assertEqual(j.remote_status_hint, "FULLY_REMOTE")
        self.assertEqual(j.job_url, "https://boards.greenhouse.io/canonical/jobs/12345")
        self.assertEqual(j.source_id, "official-company-careers")
        self.assertEqual(j.raw_metadata.get("ats"), "greenhouse")

    @patch("requests.get")
    def test_lever_api_normalization(self, mock_get):
        """Lever API returns structured postings normalized to RawJob."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = [
            {
                "id": "lever-99",
                "text": "Full Stack Engineer - Distributed Systems",
                "hostedUrl": "https://jobs.lever.co/posthog/lever-99",
                "applyUrl": "https://jobs.lever.co/posthog/lever-99/apply",
                "categories": {
                    "location": "Remote - Worldwide",
                    "commitment": "Full-Time"
                },
                "descriptionPlain": "Build open-source analytics platforms."
            }
        ]
        mock_get.return_value = mock_resp

        jobs = self.connector.fetch_jobs_from_lever("posthog", "PostHog")
        self.assertEqual(len(jobs), 1)
        j = jobs[0]
        self.assertEqual(j.company, "PostHog")
        self.assertEqual(j.role, "Full Stack Engineer - Distributed Systems")
        self.assertEqual(j.remote_status_hint, "FULLY_REMOTE")
        self.assertEqual(j.application_url, "https://jobs.lever.co/posthog/lever-99/apply")
        self.assertEqual(j.raw_metadata.get("ats"), "lever")

    @patch("requests.get")
    def test_ashby_api_normalization(self, mock_get):
        """Ashby API returns structured job listings normalized to RawJob."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "jobs": [
                {
                    "id": "ashby-abc",
                    "title": "Staff Backend Engineer",
                    "location": "San Francisco or Remote",
                    "isRemote": True,
                    "jobUrl": "https://jobs.ashbyhq.com/linear/ashby-abc",
                    "applyUrl": "https://jobs.ashbyhq.com/linear/ashby-abc/application",
                    "descriptionPlain": "Work on high performance synchronization engine."
                }
            ]
        }
        mock_get.return_value = mock_resp

        jobs = self.connector.fetch_jobs_from_ashby("linear", "Linear")
        self.assertEqual(len(jobs), 1)
        j = jobs[0]
        self.assertEqual(j.company, "Linear")
        self.assertEqual(j.role, "Staff Backend Engineer")
        self.assertEqual(j.remote_status_hint, "FULLY_REMOTE")
        self.assertEqual(j.job_url, "https://jobs.ashbyhq.com/linear/ashby-abc")
        self.assertEqual(j.raw_metadata.get("ats"), "ashby")

    def test_rate_limiting_enforcement(self):
        """Connector enforces minimum request intervals to protect source servers."""
        connector = DirectCompanyCareersConnector(min_request_interval_seconds=0.1)
        t0 = time.time()
        connector.enforce_rate_limit()
        connector.enforce_rate_limit()
        elapsed = time.time() - t0
        self.assertGreaterEqual(elapsed, 0.08)

    def test_blacklist_blocks_aggregators(self):
        """Connector strictly drops aggregators and job portals."""
        self.assertTrue(self.connector.is_url_blacklisted("https://www.linkedin.com/jobs/view/100"))
        self.assertTrue(self.connector.is_url_blacklisted("https://indeed.com/viewjob?jk=200"))
        self.assertTrue(self.connector.is_url_blacklisted("https://naukri.com/job-123"))
        self.assertFalse(self.connector.is_url_blacklisted("https://boards.greenhouse.io/canonical/jobs/1"))
        self.assertFalse(self.connector.is_url_blacklisted("https://jobs.ashbyhq.com/linear/abc"))

    def test_dynamic_source_disabling_without_restart(self):
        """Sources disabled in database or allowlist are excluded from execution."""
        mgr = SourceManager(self.session)
        # Seed sources in DB: one enabled, one disabled
        s1 = JobSourceModel(id="source-active", name="Active Source", base_url="https://active.com", source_type="company_careers", enabled=True)
        s2 = JobSourceModel(id="source-inactive", name="Inactive Source", base_url="https://inactive.com", source_type="company_careers", enabled=False)
        self.session.add_all([s1, s2])
        self.session.commit()

        # Register adapters
        conn1 = MagicMock(spec=BaseJobSourceConnector)
        conn1.source_id = "source-active"
        conn1.name = "Active Source"

        conn2 = MagicMock(spec=BaseJobSourceConnector)
        conn2.source_id = "source-inactive"
        conn2.name = "Inactive Source"

        mgr.register_adapter(JobSourceAdapter(conn1))
        mgr.register_adapter(JobSourceAdapter(conn2))

        enabled_adapters = mgr.get_enabled_adapters(self.session)
        enabled_ids = [a.source_id for a in enabled_adapters]
        self.assertIn("source-active", enabled_ids)
        self.assertNotIn("source-inactive", enabled_ids)

    def test_health_telemetry_recording(self):
        """Source manager records latencies, discovered counts, and error messages."""
        mgr = SourceManager(self.session)

        # 1. Success run
        mgr.update_source_health(
            session=self.session,
            source_id="yc-workatastartup",
            success=True,
            discovered_count=10,
            rejected_count=2,
            latency_ms=350
        )
        h = self.session.query(SourceHealth).filter_by(source_id="yc-workatastartup").first()
        self.assertTrue(h.is_healthy)
        self.assertEqual(h.jobs_discovered, 10)
        self.assertGreater(h.avg_response_time_ms, 0)

        # 2. Failure run
        mgr.update_source_health(
            session=self.session,
            source_id="yc-workatastartup",
            success=False,
            discovered_count=0,
            rejected_count=0,
            latency_ms=1200,
            error_msg="Connection timed out (12s)"
        )
        self.session.refresh(h)
        self.assertFalse(h.is_healthy)
        self.assertEqual(h.http_errors, 1)
        self.assertIn("timed out", h.error_message)

    def test_unverified_discovery_invariant(self):
        """Newly discovered jobs are stored as UNKNOWN and DISCOVERED, never automatically verified."""
        mgr = SourceManager(self.session)
        dedup = JobDeduplicator(self.session)

        raw = RawJob(
            company="DuckDuckGo",
            role="Senior DevOps Engineer",
            description="We are seeking an experienced Senior DevOps and Cloud Platform Engineer to manage privacy-first distributed infrastructure across the globe with Terraform, Kubernetes, and Ansible. You will design, build, and maintain our reliable production systems.",
            source_id="official-company-careers",
            source_url="https://duckduckgo.com/careers",
            job_url="https://boards.greenhouse.io/duckduckgo/jobs/991",
            application_url="https://boards.greenhouse.io/duckduckgo/jobs/991",
            remote_status_hint="FULLY_REMOTE"
        )

        canonical_job, outcome = mgr.ingest_canonical_job(self.session, raw, dedup)
        self.assertEqual(outcome, "NEW_CANONICAL_CREATED")
        self.assertIsNotNone(canonical_job)
        self.assertEqual(canonical_job.status, "DISCOVERED")
        self.assertEqual(canonical_job.legitimacy_status, "UNKNOWN")
        self.assertEqual(canonical_job.company, "DuckDuckGo")

        # Source reference preserved
        ref = self.session.query(JobSourceReference).filter_by(job_id=canonical_job.job_id).first()
        self.assertIsNotNone(ref)
        self.assertEqual(ref.job_url, "https://boards.greenhouse.io/duckduckgo/jobs/991")

    def test_duplicate_source_reference_linking(self):
        """Discovered job from a secondary source links as a reference rather than creating a duplicate job."""
        mgr = SourceManager(self.session)
        dedup = JobDeduplicator(self.session)

        # First discovery: YC
        desc = "Join our global distributed team building high-performance backend infrastructure and developer tooling with Python, PostgreSQL, and Docker. You will collaborate on core platform systems and scale microservices for millions of users worldwide."
        raw1 = RawJob(
            company="Automattic",
            role="Senior Python Engineer",
            description=desc,
            source_id="yc-workatastartup",
            source_url="https://workatastartup.com",
            job_url="https://workatastartup.com/jobs/automattic-1",
            application_url="https://automattic.com/apply"
        )
        job1, outcome1 = mgr.ingest_canonical_job(self.session, raw1, dedup)
        self.assertEqual(outcome1, "NEW_CANONICAL_CREATED")

        # Second discovery of same job: Official Career board
        raw2 = RawJob(
            company="Automattic Inc",
            role="Senior Python Engineer",
            description=desc,
            source_id="official-company-careers",
            source_url="https://boards.greenhouse.io/automattic",
            job_url="https://boards.greenhouse.io/automattic/jobs/1",
            application_url="https://automattic.com/apply"
        )
        job2, outcome2 = mgr.ingest_canonical_job(self.session, raw2, dedup)
        self.assertEqual(outcome2, "DUPLICATE_REFERENCE_LINKED")
        self.assertEqual(job2.job_id, job1.job_id)

        # Verify only 1 canonical job exists in database
        self.assertEqual(self.session.query(JobModel).count(), 1)
        # Verify 2 source references exist for this single job
        refs = self.session.query(JobSourceReference).filter_by(job_id=job1.job_id).all()
        self.assertEqual(len(refs), 2)


if __name__ == "__main__":
    unittest.main()
