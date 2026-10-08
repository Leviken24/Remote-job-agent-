"""Unit and integration tests for Database schema, models, and operations."""

import unittest
from datetime import datetime, timezone
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import (
    Base,
    User,
    MasterProfile,
    Resume,
    ResumeVersion,
    JobSource,
    Job,
    JobAnalysis,
    Application,
    ApplicationEvent,
    VerificationRecord,
)


class TestDatabaseModels(unittest.TestCase):
    def setUp(self):
        # Use an in-memory SQLite database for isolated fast testing
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.session = self.Session()

    def tearDown(self):
        self.session.close()
        Base.metadata.drop_all(self.engine)

    def test_user_and_master_profile_creation(self):
        user = User(
            email="developer@example.com",
            password_hash="test_secret_hash_value",
            name="John Doe",
            role="user"
        )
        self.session.add(user)
        self.session.commit()
        self.assertIsNotNone(user.id)

        profile = MasterProfile(
            user_id=user.id,
            full_name="John Doe",
            email="developer@example.com",
            skills_json={"skills": ["Python", "FastAPI"]},
            version="1.0.0"
        )
        self.session.add(profile)
        self.session.commit()
        self.assertIsNotNone(profile.id)
        self.assertEqual(profile.user.email, "developer@example.com")

    def test_job_and_verification_pipeline(self):
        job = Job(
            company="Acme AI",
            role="Backend Engineer",
            description="Build scalable Python backend systems.",
            source="yc-workatastartup",
            job_url="https://www.workatastartup.com/jobs/99999",
            application_url="https://acme.ai/careers/apply/99999",
            remote_status="FULLY_REMOTE",
            remote_confidence=0.95,
            geographic_restriction="Worldwide",
            legitimacy_status="VERIFIED",
            legitimacy_confidence=0.98,
            match_score=85.0,
            status="VERIFIED"
        )
        self.session.add(job)
        self.session.commit()

        v_record = VerificationRecord(
            job_id=job.job_id,
            job_url=job.job_url,
            application_url=job.application_url,
            source_type="startup_accelerator",
            company_domain="acme.ai",
            application_domain="acme.ai",
            verification_status="VERIFIED",
            verification_confidence=0.98,
            verification_evidence_json={"dns_verified": True, "ssl_valid": True}
        )
        self.session.add(v_record)
        self.session.commit()

        self.assertEqual(len(job.verification_records), 1)
        self.assertEqual(job.verification_records[0].company_domain, "acme.ai")

    def test_application_lifecycle_and_events(self):
        job = Job(
            company="CyberSec Labs",
            role="DevSecOps Engineer",
            description="Automate security pipelines and cloud infra.",
            source="official-company-careers",
            job_url="https://cybersec.io/jobs/101",
            remote_status="FULLY_REMOTE",
            remote_confidence=1.0,
            status="MATCHED"
        )
        self.session.add(job)
        self.session.commit()

        app = Application(
            job_id=job.job_id,
            status="IN_PROGRESS",
            notes="Applying with tailored resume"
        )
        self.session.add(app)
        self.session.commit()

        event = ApplicationEvent(
            application_id=app.application_id,
            event_type="FORM_OPENED",
            description="Loaded application portal on company domain",
            payload_json={"url": "https://cybersec.io/apply"}
        )
        self.session.add(event)
        self.session.commit()

        self.assertEqual(len(app.events), 1)
        self.assertEqual(app.events[0].event_type, "FORM_OPENED")


if __name__ == "__main__":
    unittest.main()
