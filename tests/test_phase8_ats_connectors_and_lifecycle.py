"""Unit tests for Phase 8: ATS Form Filler & Application Lifecycle Tracker.

Verifies:
1. Greenhouse, Lever, and Ashby payload building and field normalization.
2. Smart ATS form filler dry-run mode (safe simulation without network calls).
3. Application lifecycle stage transitions (SUBMITTED -> INTERVIEW -> OFFER).
4. ApplicationEvent audit logging for interview details and recruiter notes.
5. Pipeline summary grouping for Kanban boards.
"""

import unittest
import tempfile
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import (
    Base,
    User as UserModel,
    UserProfile,
    Job as JobModel,
    Application as ApplicationModel,
    ApplicationEvent,
    Notification
)
from browser_agent.ats_connectors import (
    GreenhouseConnector,
    LeverConnector,
    AshbyConnector,
    SmartATSFormFiller
)
from application_engine.status_tracker import ApplicationStatusTracker


class TestPhase8ATSConnectorsAndLifecycle(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.session = self.Session()

        # Seed candidate user
        self.user = UserModel(
            id="user-p8-01",
            email="candidate@example.com",
            name="Levi Ken",
            password_hash="test",
            is_active=True
        )
        self.session.add(self.user)

        self.job = JobModel(
            job_id="job-p8-01",
            company="Datadog",
            role="Backend Engineer",
            description="Python microservices role.",
            source="official-company-careers",
            job_url="https://boards.greenhouse.io/datadog/jobs/123",
            application_url="https://boards.greenhouse.io/datadog/jobs/123#app",
            status="VERIFIED",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(self.job)

        self.application = ApplicationModel(
            application_id="app-p8-01",
            user_id="user-p8-01",
            job_id="job-p8-01",
            status="SUBMITTED",
            is_dry_run=False
        )
        self.session.add(self.application)
        self.session.commit()

        self.candidate_info = {
            "full_name": "Levi Ken",
            "email": "levi@example.com",
            "phone": "+1-555-0199",
            "location": "Remote",
            "linkedin_url": "https://linkedin.com/in/leviken",
            "github_url": "https://github.com/leviken",
            "portfolio_url": "https://leviken.dev",
            "cover_note": "Experienced Python engineer."
        }

    def tearDown(self):
        self.session.close()
        Base.metadata.drop_all(self.engine)

    def test_greenhouse_connector_payload(self):
        """Greenhouse connector splits name and populates standard Greenhouse fields."""
        with tempfile.NamedTemporaryFile(suffix=".pdf") as tmp_pdf:
            connector = GreenhouseConnector()
            payload = connector.build_payload(
                application_url="https://boards.greenhouse.io/datadog/jobs/123#app",
                candidate_info=self.candidate_info,
                resume_pdf_path=tmp_pdf.name,
                answers={"sponsor": "No"}
            )

            self.assertEqual(payload.ats_type, "GREENHOUSE")
            self.assertTrue(payload.is_valid)
            self.assertEqual(payload.fields["first_name"], "Levi")
            self.assertEqual(payload.fields["last_name"], "Ken")
            self.assertEqual(payload.fields["email"], "levi@example.com")
            self.assertEqual(payload.fields["question_sponsor"], "No")
            self.assertEqual(payload.files["resume"], tmp_pdf.name)

    def test_lever_connector_payload(self):
        """Lever connector maps fields to Lever cards and URLs."""
        with tempfile.NamedTemporaryFile(suffix=".pdf") as tmp_pdf:
            connector = LeverConnector()
            payload = connector.build_payload(
                application_url="https://jobs.lever.co/company/456",
                candidate_info=self.candidate_info,
                resume_pdf_path=tmp_pdf.name
            )

            self.assertEqual(payload.ats_type, "LEVER")
            self.assertTrue(payload.is_valid)
            self.assertEqual(payload.fields["name"], "Levi Ken")
            self.assertEqual(payload.fields["urls[GitHub]"], "https://github.com/leviken")

    def test_ashby_connector_payload(self):
        """Ashby connector maps fields to Ashby API format."""
        with tempfile.NamedTemporaryFile(suffix=".pdf") as tmp_pdf:
            connector = AshbyConnector()
            payload = connector.build_payload(
                application_url="https://jobs.ashbyhq.com/startup/789",
                candidate_info=self.candidate_info,
                resume_pdf_path=tmp_pdf.name
            )

            self.assertEqual(payload.ats_type, "ASHBY")
            self.assertTrue(payload.is_valid)
            self.assertEqual(payload.fields["name"], "Levi Ken")
            self.assertEqual(payload.fields["socialLinks"]["linkedin"], "https://linkedin.com/in/leviken")

    def test_smart_ats_form_filler_dry_run_simulation(self):
        """SmartATSFormFiller executes safe dry-run without network dispatch."""
        with tempfile.NamedTemporaryFile(suffix=".pdf") as tmp_pdf:
            filler = SmartATSFormFiller()
            payload = filler.prepare_submission(
                application_url="https://boards.greenhouse.io/company/jobs/999",
                candidate_info=self.candidate_info,
                resume_pdf_path=tmp_pdf.name
            )

            res = filler.execute_submission(payload, dry_run=True)
            self.assertTrue(res["success"])
            self.assertEqual(res["status"], "DRY_RUN_COMPLETED")
            self.assertIn("first_name", res["fields_prepared"])

    def test_application_status_tracker_interview_transition(self):
        """Transitioning to INTERVIEW logs event and dispatches notification."""
        tracker = ApplicationStatusTracker(self.session)
        interview_info = {
            "round": "Technical Screening",
            "interviewer": "Alice Smith (Lead Engineer)",
            "date": "2026-10-15T14:00:00Z"
        }

        res = tracker.update_status(
            application_id="app-p8-01",
            new_status="INTERVIEW",
            notes="Completed take-home project; screening call scheduled.",
            interview_details=interview_info
        )

        self.assertEqual(res["new_status"], "INTERVIEW")
        self.assertIn("Alice Smith", res["notes"])

        # Check ApplicationEvent
        event = self.session.query(ApplicationEvent).filter_by(
            application_id="app-p8-01",
            event_type="STATUS_CHANGED_TO_INTERVIEW"
        ).first()
        self.assertIsNotNone(event)
        self.assertEqual(event.payload_json["interview"]["round"], "Technical Screening")

        # Check Notification
        notif = self.session.query(Notification).filter_by(
            user_id="user-p8-01",
            notification_type="INTERVIEW_SCHEDULED"
        ).first()
        self.assertIsNotNone(notif)
        self.assertIn("Datadog", notif.title)

    def test_application_status_tracker_offer_transition(self):
        """Transitioning to OFFER dispatches OFFER_RECEIVED notification."""
        tracker = ApplicationStatusTracker(self.session)
        res = tracker.update_status(
            application_id="app-p8-01",
            new_status="OFFER",
            notes="Formal offer extended: $140k base + equity."
        )

        self.assertEqual(res["new_status"], "OFFER")
        notif = self.session.query(Notification).filter_by(
            user_id="user-p8-01",
            notification_type="OFFER_RECEIVED"
        ).first()
        self.assertIsNotNone(notif)

    def test_application_pipeline_summary(self):
        """get_pipeline_summary returns applications correctly grouped by stage."""
        tracker = ApplicationStatusTracker(self.session)
        pipeline = tracker.get_pipeline_summary("user-p8-01")

        self.assertIn("SUBMITTED", pipeline)
        self.assertEqual(len(pipeline["SUBMITTED"]), 1)
        self.assertEqual(pipeline["SUBMITTED"][0]["company"], "Datadog")


if __name__ == "__main__":
    unittest.main()
