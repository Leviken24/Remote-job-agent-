"""Tests for Phase 2: Job discovery connectors, quality filtering, and deduplication."""

import unittest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import Base, Job as JobModel
from job_analyzer.models import RawJob
from job_analyzer.quality_filter import JobQualityFilter
from job_analyzer.deduplicator import (
    JobDeduplicator,
    normalize_company_name,
    normalize_role_title,
    calculate_jaccard_similarity
)
from job_analyzer.sources.base import BaseJobSourceConnector


class DummyConnector(BaseJobSourceConnector):
    def fetch_jobs(self, limit: int = 50):
        return []


class TestPhase2DiscoveryAndDeduplication(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.session = self.Session()
        self.quality_filter = JobQualityFilter()
        self.deduplicator = JobDeduplicator(self.session)

    def tearDown(self):
        self.session.close()
        Base.metadata.drop_all(self.engine)

    def test_source_blacklist_policy(self):
        connector = DummyConnector("test-source", "Test Source", "https://example.com")
        self.assertTrue(connector.is_url_blacklisted("https://www.linkedin.com/jobs/view/123"))
        self.assertTrue(connector.is_url_blacklisted("https://www.naukri.com/job-listings-123"))
        self.assertTrue(connector.is_url_blacklisted("https://www.indeed.com/viewjob?jk=123"))
        self.assertTrue(connector.is_url_blacklisted("https://internshala.com/internship/detail/123"))
        self.assertFalse(connector.is_url_blacklisted("https://www.workatastartup.com/jobs/999"))
        self.assertFalse(connector.is_url_blacklisted("https://boards.greenhouse.io/canonical/jobs/123"))

    def test_quality_filter_valid_job(self):
        valid_job = RawJob(
            company="Stripe",
            role="Software Engineer, Infrastructure",
            description="We are looking for a Software Engineer to design, build, and maintain scalable distributed cloud systems in Python and Go. You will collaborate with cross-functional teams to improve reliability and security across all global payment services.",
            source_id="yc-workatastartup",
            source_url="https://www.workatastartup.com",
            job_url="https://www.workatastartup.com/jobs/stripe-infra",
            application_url="https://stripe.com/apply"
        )
        res = self.quality_filter.evaluate(valid_job)
        self.assertTrue(res.is_acceptable)
        self.assertEqual(len(res.rejection_reasons), 0)

    def test_quality_filter_scam_detection(self):
        scam_job = RawJob(
            company="Crypto Quick Inc",
            role="Data Assistant",
            description="Earn $1000 daily with no experience. Upfront fee of $50 required for materials. Wire transfer only.",
            source_id="unverified",
            source_url="https://example.com",
            job_url="https://example.com/job/1",
            application_url="https://t.me/quickcash"
        )
        res = self.quality_filter.evaluate(scam_job)
        self.assertFalse(res.is_acceptable)
        self.assertTrue(any("scam" in r.lower() or "suspicious" in r.lower() for r in res.rejection_reasons))

    def test_quality_filter_vague_description(self):
        short_job = RawJob(
            company="Unknown Corp",
            role="Dev",
            description="Do coding stuff.",
            source_id="yc-workatastartup",
            source_url="https://www.workatastartup.com",
            job_url="https://example.com/short",
        )
        res = self.quality_filter.evaluate(short_job)
        self.assertFalse(res.is_acceptable)
        self.assertTrue(any("too vague" in r.lower() for r in res.rejection_reasons))

    def test_exact_url_deduplication(self):
        existing = JobModel(
            company="Linear",
            role="Full Stack Engineer",
            description="Build fast software development tools in TypeScript and React.",
            source="yc-workatastartup",
            job_url="https://linear.app/careers/full-stack",
            application_url="https://linear.app/apply/full-stack",
            status="DISCOVERED"
        )
        self.session.add(existing)
        self.session.commit()

        # Same Job URL
        duplicate_candidate = RawJob(
            company="Linear",
            role="Full Stack Engineer",
            description="Build fast software development tools in TypeScript and React.",
            source_id="yc-workatastartup",
            source_url="https://www.workatastartup.com",
            job_url="https://linear.app/careers/full-stack",
            application_url="https://linear.app/apply/full-stack"
        )
        dedup_res = self.deduplicator.check_duplicate(duplicate_candidate)
        self.assertTrue(dedup_res.is_duplicate)
        self.assertEqual(dedup_res.duplicate_type, "EXACT_JOB_URL")

    def test_repost_deduplication(self):
        existing = JobModel(
            company="PostHog Inc",
            role="Site Reliability Engineer",
            description="Join our infrastructure team to scale ClickHouse and Kubernetes clusters worldwide.",
            source="official-company-careers",
            job_url="https://posthog.com/careers/sre-v1",
            status="DISCOVERED"
        )
        self.session.add(existing)
        self.session.commit()

        # Reposted with slightly different URL
        repost_candidate = RawJob(
            company="PostHog",
            role="Site Reliability Engineer - Remote",
            description="Join our infrastructure team to scale ClickHouse and Kubernetes clusters worldwide.",
            source_id="yc-workatastartup",
            source_url="https://www.workatastartup.com",
            job_url="https://posthog.com/careers/sre-v2-repost",
        )
        dedup_res = self.deduplicator.check_duplicate(repost_candidate)
        self.assertTrue(dedup_res.is_duplicate)
        self.assertIn(dedup_res.duplicate_type, ["REPOST_IDENTICAL", "COMPANY_ROLE_MATCH", "DESCRIPTION_SIMILARITY"])

    def test_unique_job_passes_deduplication(self):
        unique_candidate = RawJob(
            company="Vercel",
            role="Security Engineer",
            description="Secure edge computing infrastructure and manage zero-trust architecture.",
            source_id="official-company-careers",
            source_url="https://vercel.com/careers",
            job_url="https://vercel.com/careers/security-engineer-101",
        )
        dedup_res = self.deduplicator.check_duplicate(unique_candidate)
        self.assertFalse(dedup_res.is_duplicate)


if __name__ == "__main__":
    unittest.main()
