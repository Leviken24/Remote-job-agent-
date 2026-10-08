"""Comprehensive tests for Phase 3: Legitimacy Verification, Remote Hard-Gate, and Geo-Eligibility."""

import unittest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import Base, Job as JobModel, VerificationRecord
from job_analyzer.legitimacy_verifier import LegitimacyVerifier
from job_analyzer.remote_classifier import RemoteClassifier
from job_analyzer.geo_eligibility import GeographicEligibilityGate
from job_analyzer.verification_pipeline import VerificationPipeline


class TestPhase3VerificationAndRemoteGate(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.session = self.Session()

        # Offline verifier for deterministic testing without external network calls
        self.legitimacy_verifier = LegitimacyVerifier(check_network=False)
        self.remote_classifier = RemoteClassifier()
        self.geo_gate = GeographicEligibilityGate()
        self.pipeline = VerificationPipeline(check_network=False)

    def tearDown(self):
        self.session.close()
        Base.metadata.drop_all(self.engine)

    def test_legitimate_fully_remote_job(self):
        """Case 1: Authentic startup role hosted on recognized ATS with fully remote status."""
        title = "Senior Backend Engineer (Fully Remote)"
        desc = (
            "We are a remote-first, distributed engineering team building high-performance APIs "
            "using Python and PostgreSQL. This position is 100% remote. You will collaborate across "
            "global timezones with our engineering leadership to build secure backend microservices."
        )
        job_url = "https://boards.greenhouse.io/datadog/jobs/555123"
        app_url = "https://boards.greenhouse.io/datadog/jobs/555123#app"

        legit_res = self.legitimacy_verifier.verify_opportunity(
            company="Datadog",
            job_url=job_url,
            application_url=app_url,
            description=desc,
            source_id="official-company-careers"
        )
        self.assertEqual(legit_res.status, "VERIFIED")
        self.assertTrue(legit_res.is_legitimate)
        self.assertGreaterEqual(legit_res.confidence, 0.85)

        remote_res = self.remote_classifier.classify(title=title, description=desc)
        self.assertEqual(remote_res.status, "FULLY_REMOTE")
        self.assertTrue(remote_res.is_eligible)
        self.assertGreaterEqual(remote_res.confidence, 0.85)

    def test_hybrid_job_hard_gate_rejection(self):
        """Case 2: Hybrid role is strictly rejected by the remote hard-gate."""
        title = "Software Engineer - Hybrid"
        desc = (
            "Great opportunity for a developer. We operate on a hybrid schedule requiring 2-3 days "
            "in office in New York, and the remainder working from home."
        )
        remote_res = self.remote_classifier.classify(title=title, description=desc)
        self.assertFalse(remote_res.is_eligible)
        self.assertEqual(remote_res.status, "HYBRID")
        self.assertEqual(remote_res.confidence, 0.0)

    def test_onsite_job_rejection(self):
        """Case 3: Onsite job is strictly rejected."""
        title = "Systems Administrator"
        desc = "Must be onsite daily at our data center facility in Austin, Texas. Relocation required."
        remote_res = self.remote_classifier.classify(title=title, description=desc)
        self.assertFalse(remote_res.is_eligible)
        self.assertEqual(remote_res.status, "ONSITE")

    def test_ambiguous_remote_friendly_rejection(self):
        """Case 4: Ambiguous 'remote-friendly' or 'flexible' terms must NOT be accepted as fully remote."""
        title = "Full Stack Developer"
        desc = (
            "We are a remote-friendly company with flexible working arrangements. Employees may work "
            "from home occasionally after completing their 90-day probationary period in office."
        )
        remote_res = self.remote_classifier.classify(title=title, description=desc)
        self.assertFalse(remote_res.is_eligible)
        self.assertIn(remote_res.status, ["HYBRID", "ONSITE"])

    def test_scam_job_detection(self):
        """Case 5: Job demanding upfront fee, crypto deposit, or wire transfer is marked REJECTED."""
        desc = (
            "Urgent hiring for online assistant. Earn $1000 daily with easy money. "
            "Requires upfront fee for software setup. We will reimburse you after you wire transfer "
            "the registration fee via Western Union."
        )
        legit_res = self.legitimacy_verifier.verify_opportunity(
            company="Global Express",
            job_url="https://scam-site.org/jobs/1",
            application_url="https://scam-site.org/apply",
            description=desc,
            source_id="unverified"
        )
        self.assertEqual(legit_res.status, "REJECTED")
        self.assertFalse(legit_res.is_legitimate)
        self.assertTrue(len(legit_res.reasons) > 0)

    def test_suspicious_application_domain(self):
        """Case 6: Application URL redirecting to Telegram or Google Forms is rejected."""
        desc = "Software developer needed for fast-growing startup. Submit your resume to start immediately."
        legit_res = self.legitimacy_verifier.verify_opportunity(
            company="Startup Labs",
            job_url="https://startuplabs.io/careers/1",
            application_url="https://t.me/recruiter_direct_chat",
            description=desc,
            source_id="yc-workatastartup"
        )
        self.assertEqual(legit_res.status, "REJECTED")
        self.assertFalse(legit_res.is_legitimate)

    def test_remote_internship_and_part_time(self):
        """Case 7 & 8: Remote internships and remote part-time positions are recognized as eligible."""
        intern_desc = "Fully remote summer software engineer internship for computer science students."
        res_intern = self.remote_classifier.classify(title="SWE Intern", description=intern_desc)
        self.assertEqual(res_intern.status, "REMOTE_INTERNSHIP")
        self.assertTrue(res_intern.is_eligible)

        part_time_desc = "100% remote part-time Python developer role, 20 hours per week."
        res_part = self.remote_classifier.classify(title="Part-time Backend Dev", description=part_time_desc)
        self.assertEqual(res_part.status, "REMOTE_PART_TIME")
        self.assertTrue(res_part.is_eligible)

    def test_geographic_restriction_gate(self):
        """Case 9: Geographic gate evaluates candidate authorization against job region."""
        # Worldwide job -> Candidate in India is eligible
        geo_res_world = self.geo_gate.evaluate(
            job_restriction="Worldwide",
            user_authorized_countries=["India"],
            user_location="Bangalore, India"
        )
        self.assertTrue(geo_res_world.is_eligible)

        # US Only job -> Candidate without US work authorization is rejected
        geo_res_us = self.geo_gate.evaluate(
            job_restriction="US only",
            user_authorized_countries=["India"],
            user_location="Bangalore, India"
        )
        self.assertFalse(geo_res_us.is_eligible)
        self.assertIn("US work authorization", geo_res_us.reason)

        # India Only job -> Candidate in India is eligible
        geo_res_india = self.geo_gate.evaluate(
            job_restriction="India only",
            user_authorized_countries=["India"],
            user_location="Bangalore, India"
        )
        self.assertTrue(geo_res_india.is_eligible)

    def test_end_to_end_verification_pipeline(self):
        """Case 10: Complete pipeline execution, database state transition, and record generation."""
        job = JobModel(
            company="Sentry",
            role="Python Infrastructure Engineer (Fully Remote)",
            description=(
                "Join Sentry's distributed team building open-source developer tooling in Python. "
                "This role is 100% fully remote worldwide. You will maintain our core ingestion pipelines."
            ),
            source="official-company-careers",
            job_url="https://boards.greenhouse.io/sentry/jobs/888999",
            application_url="https://boards.greenhouse.io/sentry/jobs/888999#apply",
            status="DISCOVERED"
        )
        self.session.add(job)
        self.session.commit()

        # Run pipeline
        res = self.pipeline.verify_job(self.session, job)
        self.assertEqual(res["final_status"], "VERIFIED")
        self.assertEqual(res["legitimacy_status"], "VERIFIED")
        self.assertEqual(res["remote_status"], "FULLY_REMOTE")

        # Verify audit record stored in VerificationRecord table
        v_records = self.session.query(VerificationRecord).filter_by(job_id=job.job_id).all()
        self.assertEqual(len(v_records), 1)
        self.assertEqual(v_records[0].verification_status, "VERIFIED")
        self.assertIn("boards.greenhouse.io", v_records[0].application_domain)


if __name__ == "__main__":
    unittest.main()
