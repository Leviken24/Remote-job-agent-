"""Unit tests for Phase 6: Application Submission Engine & Safety Controls.

Verifies:
1. Strict default dry_run = True executes simulation without network dispatch.
2. Sensitive questions regarding visa/immigration halt with PAUSED_USER_INPUT_REQUIRED.
3. Sensitive questions regarding salary declarations halt with PAUSED_USER_INPUT_REQUIRED.
4. Pre-answered sensitive questions allow submission to proceed safely.
5. Interactive CAPTCHA or 2FA detection halts with PAUSED_USER_INPUT_REQUIRED.
6. Sub-threshold jobs (<60% match score) are blocked by Safety Gate.
7. High-match jobs (>80%) require human review before live submission.
8. Live submission transitions state to SUBMITTED when explicitly enabled.
"""

import unittest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import (
    Base,
    User as UserModel,
    UserProfile,
    UserPreferences,
    Job as JobModel,
    UserJobMatch,
    Application as ApplicationModel,
    ApplicationEvent,
    Notification
)
from application_engine.safety_gates import (
    SensitiveQuestionsGate,
    CaptchaGate,
    SafetyEligibilityGate
)
from application_engine.submission_coordinator import ApplicationSubmissionCoordinator


class TestPhase6ApplicationEngine(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.session = self.Session()

        # Seed candidate user
        self.user = UserModel(
            id="user-app-01",
            email="candidate@example.com",
            name="Levi Ken",
            password_hash="test",
            is_active=True
        )
        self.session.add(self.user)

        self.profile = UserProfile(
            id="prof-app-01",
            user_id="user-app-01",
            full_name="Levi Ken",
            email="candidate@example.com",
            phone="+1-555-0100",
            skills_json={"programming_languages": ["Python", "Bash", "SQL"], "cloud": ["AWS", "Docker"]},
            education_json=[{"degree": "BE", "institution": "Tech Univ", "graduation_year": 2024}],
            work_experience_json=[]
        )
        self.session.add(self.profile)

        self.preferences = UserPreferences(
            id="pref-app-01",
            user_id="user-app-01",
            remote_only=True,
            auto_apply_enabled=False,
            dry_run=True
        )
        self.session.add(self.preferences)

        # Seed verified eligible job
        self.eligible_job = JobModel(
            job_id="job-app-01",
            company="CloudScale",
            role="Python Infrastructure Engineer",
            description="Build scalable Python backend systems in AWS.",
            source="official-company-careers",
            job_url="https://example.com/job1",
            application_url="https://example.com/job1/apply",
            status="VERIFIED",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(self.eligible_job)

        # Seed match record (72% match - falls squarely in 60-80% auto-apply band)
        self.match_record = UserJobMatch(
            id="match-app-01",
            user_id="user-app-01",
            job_id="job-app-01",
            overall_match_score=72.0,
            technical_match_score=75.0,
            experience_match_score=80.0,
            education_match_score=90.0,
            project_match_score=70.0,
            eligibility_status="ELIGIBLE_AUTO_APPLY",
            matched_skills_json=["Python", "AWS", "Docker"],
            missing_skills_json=["Kubernetes"]
        )
        self.session.add(self.match_record)
        self.session.commit()

        self.coordinator = ApplicationSubmissionCoordinator(self.session)

    def tearDown(self):
        self.session.close()
        Base.metadata.drop_all(self.engine)

    def test_default_dry_run_simulation(self):
        """Standard application under default preferences completes in safe DRY_RUN_COMPLETED mode."""
        res = self.coordinator.process_application(
            user_id="user-app-01",
            job_id="job-app-01"
        )

        self.assertEqual(res["status"], "DRY_RUN_COMPLETED")
        self.assertTrue(res["is_dry_run"])
        self.assertIn("resume_version", res)

        # Verify Application record in DB
        app = self.session.query(ApplicationModel).filter_by(job_id="job-app-01").first()
        self.assertIsNotNone(app)
        self.assertEqual(app.status, "DRY_RUN_COMPLETED")
        self.assertTrue(app.is_dry_run)

        # Verify ApplicationEvent audit trail
        event = self.session.query(ApplicationEvent).filter_by(
            application_id=app.application_id,
            event_type="DRY_RUN_SIMULATED"
        ).first()
        self.assertIsNotNone(event)

    def test_sensitive_question_visa_sponsorship_halts(self):
        """Questions regarding visa sponsorship immediately halt application and notify user."""
        custom_questions = [
            {"name": "visa_sponsorship", "label": "Will you now or in the future require visa sponsorship to work?"}
        ]

        res = self.coordinator.process_application(
            user_id="user-app-01",
            job_id="job-app-01",
            custom_questions=custom_questions
        )

        self.assertEqual(res["status"], "PAUSED_USER_INPUT_REQUIRED")
        self.assertIn("Visa Sponsorship", res["reason"])

        # Verify DB status
        app = self.session.query(ApplicationModel).filter_by(job_id="job-app-01").first()
        self.assertEqual(app.status, "PAUSED_USER_INPUT_REQUIRED")

        # Verify Notification generated
        notif = self.session.query(Notification).filter_by(
            user_id="user-app-01",
            notification_type="APPLICATION_PAUSED"
        ).first()
        self.assertIsNotNone(notif)
        self.assertIn("Sensitive Question", notif.title)

    def test_sensitive_question_salary_declaration_halts(self):
        """Questions demanding expected salary halt with PAUSED_USER_INPUT_REQUIRED."""
        custom_questions = [
            {"name": "salary_req", "label": "What is your desired salary or compensation requirement?"}
        ]

        res = self.coordinator.process_application(
            user_id="user-app-01",
            job_id="job-app-01",
            custom_questions=custom_questions
        )

        self.assertEqual(res["status"], "PAUSED_USER_INPUT_REQUIRED")
        self.assertIn("Salary", res["reason"])

    def test_pre_answered_sensitive_question_proceeds(self):
        """When candidate pre-provides explicit answers, sensitive questions do not halt execution."""
        custom_questions = [
            {"name": "visa_sponsorship", "label": "Will you now or in the future require visa sponsorship?"}
        ]
        pre_answered = {
            "visa_sponsorship": "No, I am authorized without restriction."
        }

        res = self.coordinator.process_application(
            user_id="user-app-01",
            job_id="job-app-01",
            custom_questions=custom_questions,
            pre_answered_questions=pre_answered
        )

        self.assertEqual(res["status"], "DRY_RUN_COMPLETED")

    def test_captcha_challenge_halts(self):
        """Presence of Cloudflare Turnstile or reCAPTCHA halts application immediately."""
        fake_page_html = "<html><body><form><div class='cf-turnstile' data-sitekey='xxx'></div></form></body></html>"

        res = self.coordinator.process_application(
            user_id="user-app-01",
            job_id="job-app-01",
            page_html=fake_page_html
        )

        self.assertEqual(res["status"], "PAUSED_USER_INPUT_REQUIRED")
        self.assertIn("Cloudflare Turnstile", res["reason"])

        # Check CAPTCHA_DETECTED event
        app = self.session.query(ApplicationModel).filter_by(job_id="job-app-01").first()
        event = self.session.query(ApplicationEvent).filter_by(
            application_id=app.application_id,
            event_type="CAPTCHA_DETECTED"
        ).first()
        self.assertIsNotNone(event)

    def test_ineligible_job_under_60_blocked(self):
        """Job with match score < 60% is blocked by Safety Gate and rejected."""
        # Lower match score to 45%
        self.match_record.overall_match_score = 45.0
        self.session.commit()

        res = self.coordinator.process_application(
            user_id="user-app-01",
            job_id="job-app-01"
        )

        self.assertEqual(res["status"], "REJECTED")
        self.assertIn("below minimum threshold", res["reason"])

    def test_high_match_over_80_requires_human_approval_for_live(self):
        """Job with score > 80% is blocked from automated live submission without human oversight."""
        self.match_record.overall_match_score = 88.0
        self.session.commit()

        res = self.coordinator.process_application(
            user_id="user-app-01",
            job_id="job-app-01",
            dry_run=False  # Attempting live submission
        )

        self.assertEqual(res["status"], "REJECTED")
        self.assertIn("requires human review", res["reason"])

    def test_live_submission_when_explicitly_enabled(self):
        """When candidate explicitly enables auto-apply and dry_run=False, live submission executes."""
        self.preferences.auto_apply_enabled = True
        self.session.commit()

        res = self.coordinator.process_application(
            user_id="user-app-01",
            job_id="job-app-01",
            dry_run=False
        )

        self.assertEqual(res["status"], "SUBMITTED")
        self.assertFalse(res["is_dry_run"])
        self.assertIn("LIVE_CONFIRMATION", res["confirmation"])

        # Verify SUBMISSION_SUCCESS notification
        notif = self.session.query(Notification).filter_by(
            user_id="user-app-01",
            notification_type="SUBMISSION_SUCCESS"
        ).first()
        self.assertIsNotNone(notif)


if __name__ == "__main__":
    unittest.main()
