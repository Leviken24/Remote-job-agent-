"""Automated test suite for Phase 20: Recruiter Email & Inbound Response Classifier."""

from __future__ import annotations
import unittest
from fastapi.testclient import TestClient

import sys
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from database.connection import get_db, init_db
from database.models import User, Application, Job
from application_engine.email_classifier import InboundResponseClassifier, ClassifiedResponse
from backend.main import app
from backend.auth_deps import get_current_user


class TestPhase20EmailClassifier(unittest.TestCase):
    """Verifies inbound communication classification, pipeline stage updates, and webhook endpoints."""

    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.classifier = InboundResponseClassifier()

    def test_1_classify_interview_invitation(self):
        """1. InboundResponseClassifier identifies interview invitations and recommends INTERVIEW transition."""
        sub = "Invitation to interview for Senior Backend Engineer at Acme"
        body = "We were impressed with your background and would love to schedule a call with the hiring manager. Please pick a time on calendly.com/acme/intro."
        res = self.classifier.classify_email(sub, body)

        self.assertIsInstance(res, ClassifiedResponse)
        self.assertEqual(res.classification, "INTERVIEW_INVITATION")
        self.assertTrue(res.action_required)
        self.assertEqual(res.recommended_status, "INTERVIEW")
        self.assertGreaterEqual(res.confidence, 0.9)
        self.assertGreaterEqual(len(res.key_phrases), 1)

    def test_2_classify_coding_assessment(self):
        """2. InboundResponseClassifier recognizes take-home challenges and HackerRank links."""
        sub = "Next steps: Coding Challenge for Cloudflare role"
        body = "Please complete this online assessment on codesignal.com within 48 hours to proceed to the next round."
        res = self.classifier.classify_email(sub, body)

        self.assertEqual(res.classification, "CODING_ASSESSMENT")
        self.assertTrue(res.action_required)
        self.assertEqual(res.recommended_status, "INTERVIEW")

    def test_3_classify_rejection(self):
        """3. InboundResponseClassifier classifies standard ATS rejections and recommends REJECTED status."""
        sub = "Update on your application at Datadog"
        body = "Thank you for your interest in Datadog. Unfortunately, we will not be moving forward with your candidacy at this time as we are pursuing other candidates."
        res = self.classifier.classify_email(sub, body)

        self.assertEqual(res.classification, "REJECTION")
        self.assertFalse(res.action_required)
        self.assertEqual(res.recommended_status, "REJECTED")

    def test_4_classify_confirmation(self):
        """4. InboundResponseClassifier recognizes application receipt confirmations."""
        sub = "We have received your application"
        body = "Thank you for applying to the Software Engineer position. Your application has been submitted successfully."
        res = self.classifier.classify_email(sub, body)

        self.assertEqual(res.classification, "CONFIRMATION")
        self.assertEqual(res.recommended_status, "SUBMITTED")

    def test_5_api_inbound_webhook_endpoint(self):
        """5. FastAPI /api/applications/inbound-webhook processes email and updates application status."""
        client = TestClient(app)

        with get_db() as db:
            user = db.query(User).first()
            job = db.query(Job).first()

            app_rec = Application(
                user_id=user.id,
                job_id=job.job_id,
                status="SUBMITTED"
            )
            db.add(app_rec)
            db.commit()
            db.refresh(app_rec)

            target_app_id = app_rec.application_id
            user_id = user.id

        class MockUser:
            def __init__(self):
                self.id = user_id
                self.email = "test@example.com"

        app.dependency_overrides[get_current_user] = lambda: MockUser()

        try:
            resp = client.post(
                "/api/applications/inbound-webhook",
                json={
                    "sender": "recruiter@acme.com",
                    "subject": "Interview Invitation",
                    "body_text": "We would love to schedule a time to speak with the team.",
                    "application_id": target_app_id
                }
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual(data["classification"], "INTERVIEW_INVITATION")

            # Check database transition
            with get_db() as db2:
                updated_app = db2.query(Application).filter_by(application_id=target_app_id).first()
                self.assertEqual(updated_app.status, "INTERVIEW")
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()
