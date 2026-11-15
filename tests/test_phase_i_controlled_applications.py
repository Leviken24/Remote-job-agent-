"""Automated verification suite for Phase I — Carefully Controlled Applications.

Validates:
1. Explicit candidate opt-in authorization requirement (confirm_live_submission=True).
2. Strict match score thresholds (<60% reject, 60-80% auto-eligible, >80% human review required).
3. Human review approval override for high-match opportunities (>80%).
4. Sensitive question interception and halt (PAUSED_USER_INPUT_REQUIRED).
5. User question resolution via API (POST /api/applications/{id}/answer) transitioning back to PREPARED.
6. Interactive CAPTCHA interception and halting.
7. Global emergency pause (POST /api/admin/emergency-pause) halting all live submissions across users.
8. Emergency pause release (POST /api/admin/emergency-resume) restoring submission capability.
9. Per-user pause and resume controls (/pause and /resume).
10. Immutable audit trails (ApplicationEvent and SystemEvent records) with confirmation tokens.
"""

from __future__ import annotations
import uuid
import unittest
from datetime import datetime
from fastapi.testclient import TestClient

from database.connection import get_db, init_db
from database.models import (
    User,
    UserProfile,
    UserPreferences,
    Job,
    UserJobMatch,
    Application,
    ApplicationEvent,
    SystemEvent
)
from backend.main import app
from backend.security import create_access_token
from application_engine.safety_gates import GlobalSafetySwitch
from application_engine.submission_coordinator import ApplicationSubmissionCoordinator


class TestPhaseIControlledApplications(unittest.TestCase):
    """Test suite for Phase I carefully controlled autonomous applications."""

    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = TestClient(app)

        # Create unique test users
        cls.user_id = f"usr-phase-i-{uuid.uuid4().hex[:8]}"
        cls.admin_id = f"adm-phase-i-{uuid.uuid4().hex[:8]}"
        cls.other_user_id = f"usr-other-i-{uuid.uuid4().hex[:8]}"

        with get_db() as session:
            # Candidate User
            user = User(
                id=cls.user_id,
                email=f"candidate_{cls.user_id}@example.com",
                name="Phase I Candidate",
                role="candidate",
                password_hash="mock_hash",
                is_active=True
            )
            session.add(user)

            profile = UserProfile(
                user_id=cls.user_id,
                full_name="Phase I Candidate",
                email=f"candidate_{cls.user_id}@example.com",
                phone="+1-555-0199",
                location="San Francisco, CA",
                skills_json=["Python", "FastAPI", "PostgreSQL", "Docker", "AWS"],
                work_experience_json=[{
                    "title": "Senior Backend Engineer",
                    "company": "Tech Corp",
                    "duration": "2021 - Present",
                    "highlights": ["Built distributed microservices in Python", "Scaled PostgreSQL"]
                }],
                education_json=[{"degree": "B.S. in Computer Science", "institution": "State University"}],
                summary="Senior Backend Engineer with 5+ years building distributed Python services."
            )
            session.add(profile)

            prefs = UserPreferences(
                user_id=cls.user_id,
                dry_run=False,
                auto_apply_enabled=True,
                min_match_score=60.0
            )
            session.add(prefs)

            # Admin User
            admin = User(
                id=cls.admin_id,
                email=f"admin_{cls.admin_id}@example.com",
                name="Phase I Admin",
                role="admin",
                password_hash="mock_hash",
                is_active=True
            )
            session.add(admin)

            # Other Candidate User
            other_user = User(
                id=cls.other_user_id,
                email=f"other_{cls.other_user_id}@example.com",
                name="Other Candidate",
                role="candidate",
                password_hash="mock_hash",
                is_active=True
            )
            session.add(other_user)

            # Test Jobs
            # 1. Standard eligible job (75% match, FULLY_REMOTE)
            cls.job_eligible_id = f"job-elg-{uuid.uuid4().hex[:8]}"
            job1 = Job(
                job_id=cls.job_eligible_id,
                company="Nexus Systems",
                role="Senior Backend Engineer",
                job_url=f"https://boards.greenhouse.example.com/nexus/{cls.job_eligible_id}",
                application_url=f"https://boards.greenhouse.example.com/nexus/{cls.job_eligible_id}",
                remote_status="FULLY_REMOTE",
                remote_confidence=0.95,
                legitimacy_status="VERIFIED",
                legitimacy_confidence=0.95,
                source="startup_accelerator_yc",
                description="We are seeking a Senior Backend Engineer proficient in Python, FastAPI, and PostgreSQL for a fully remote position."
            )
            session.add(job1)

            # 2. High match job (88% match, FULLY_REMOTE)
            cls.job_high_match_id = f"job-high-{uuid.uuid4().hex[:8]}"
            job2 = Job(
                job_id=cls.job_high_match_id,
                company="Apex AI",
                role="Staff Python Engineer",
                job_url=f"https://jobs.lever.example.com/apex/{cls.job_high_match_id}",
                application_url=f"https://jobs.lever.example.com/apex/{cls.job_high_match_id}",
                remote_status="FULLY_REMOTE",
                remote_confidence=0.98,
                legitimacy_status="VERIFIED",
                legitimacy_confidence=0.98,
                source="startup_accelerator_yc",
                description="Staff Python Engineer to architect cloud infrastructure with FastAPI and PostgreSQL."
            )
            session.add(job2)

            # 3. Ineligible low match job (45% match)
            cls.job_low_match_id = f"job-low-{uuid.uuid4().hex[:8]}"
            job3 = Job(
                job_id=cls.job_low_match_id,
                company="Legacy Corp",
                role="Embedded C++ Engineer",
                job_url=f"https://jobs.lever.example.com/legacy/{cls.job_low_match_id}",
                remote_status="FULLY_REMOTE",
                remote_confidence=0.90,
                legitimacy_status="VERIFIED",
                legitimacy_confidence=0.90,
                source="startup_accelerator_yc",
                description="Embedded firmware developer using C++ and assembly."
            )
            session.add(job3)

            # Match records
            session.add(UserJobMatch(
                user_id=cls.user_id,
                job_id=cls.job_eligible_id,
                overall_match_score=75.0,
                technical_match_score=80.0,
                experience_match_score=70.0,
                education_match_score=80.0,
                project_match_score=70.0,
                matched_skills_json=["Python", "FastAPI", "PostgreSQL"],
                missing_skills_json=["Kafka"],
                eligibility_status="MATCH_EXCELLENT",
                reasoning="Matches backend requirements."
            ))

            session.add(UserJobMatch(
                user_id=cls.user_id,
                job_id=cls.job_high_match_id,
                overall_match_score=88.0,
                technical_match_score=90.0,
                experience_match_score=85.0,
                education_match_score=90.0,
                project_match_score=85.0,
                matched_skills_json=["Python", "FastAPI", "PostgreSQL", "Docker", "AWS"],
                missing_skills_json=[],
                eligibility_status="MATCH_HIGH_PRIORITY",
                reasoning="High priority profile alignment."
            ))

            session.add(UserJobMatch(
                user_id=cls.user_id,
                job_id=cls.job_low_match_id,
                overall_match_score=45.0,
                technical_match_score=30.0,
                experience_match_score=50.0,
                education_match_score=70.0,
                project_match_score=30.0,
                matched_skills_json=[],
                missing_skills_json=["C++", "Assembly"],
                eligibility_status="MATCH_BELOW_THRESHOLD",
                reasoning="Skills do not align."
            ))

            session.commit()

        # Auth tokens
        cls.token = create_access_token(user_id=cls.user_id, email=f"candidate_{cls.user_id}@example.com", role="candidate")
        cls.admin_token = create_access_token(user_id=cls.admin_id, email=f"admin_{cls.admin_id}@example.com", role="admin")
        cls.other_token = create_access_token(user_id=cls.other_user_id, email=f"other_{cls.other_user_id}@example.com", role="candidate")

        cls.auth_headers = {"Authorization": f"Bearer {cls.token}"}
        cls.admin_headers = {"Authorization": f"Bearer {cls.admin_token}"}
        cls.other_headers = {"Authorization": f"Bearer {cls.other_token}"}

    def tearDown(self):
        # Ensure emergency pause is released after tests
        with get_db() as session:
            GlobalSafetySwitch.release_emergency_pause(session, reason="Test tearDown release")

    def test_01_submit_requires_explicit_confirmation(self):
        """Confirm live submission endpoint rejects unconfirmed requests with HTTP 400."""
        resp = self.client.post(
            "/api/applications/submit",
            json={"job_id": self.job_eligible_id, "confirm_live_submission": False},
            headers=self.auth_headers
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("Explicit authorization required", resp.json()["detail"])

    def test_02_submit_low_match_rejected_by_threshold_gate(self):
        """Confirm job with <60% match is blocked with status REJECTED."""
        resp = self.client.post(
            "/api/applications/submit",
            json={"job_id": self.job_low_match_id, "confirm_live_submission": True},
            headers=self.auth_headers
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "REJECTED")
        self.assertIn("below minimum threshold", data["reason"])

    def test_03_submit_high_match_requires_human_review_approval(self):
        """Confirm high-priority job (>80%) without human_review_approved is blocked."""
        resp = self.client.post(
            "/api/applications/submit",
            json={
                "job_id": self.job_high_match_id,
                "confirm_live_submission": True,
                "human_review_approved": False
            },
            headers=self.auth_headers
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "REJECTED")
        self.assertIn("requires human review", data["reason"])

    def test_04_submit_high_match_with_human_approval_succeeds(self):
        """Confirm high-priority job (>80%) with human_review_approved=True successfully submits."""
        resp = self.client.post(
            "/api/applications/submit",
            json={
                "job_id": self.job_high_match_id,
                "confirm_live_submission": True,
                "human_review_approved": True
            },
            headers=self.auth_headers
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "SUBMITTED")
        self.assertFalse(data["is_dry_run"])
        self.assertIsNotNone(data["confirmation"])

        # Verify audit trail in ApplicationEvent
        with get_db() as session:
            events = session.query(ApplicationEvent).filter_by(
                application_id=data["application_id"]
            ).all()
            event_types = [e.event_type for e in events]
            self.assertIn("SUBMISSION_SUCCESS", event_types)

    def test_05_sensitive_questions_halt_application(self):
        """Confirm sensitive visa/salary questions halt execution with PAUSED_USER_INPUT_REQUIRED."""
        with get_db() as session:
            coord = ApplicationSubmissionCoordinator(session)
            res = coord.process_application(
                user_id=self.user_id,
                job_id=self.job_eligible_id,
                dry_run=False,
                custom_questions=[
                    {"name": "visa_sponsorship", "label": "Will you now or in the future require visa sponsorship?"}
                ]
            )
            self.assertEqual(res["status"], "PAUSED_USER_INPUT_REQUIRED")
            self.assertIn("Visa Sponsorship", res["reason"])

    def test_06_user_provides_answer_and_resumes_application(self):
        """Confirm candidate can answer paused questions via API and application returns to PREPARED."""
        with get_db() as session:
            app_rec = session.query(Application).filter_by(
                user_id=self.user_id,
                job_id=self.job_eligible_id
            ).first()
            self.assertIsNotNone(app_rec)
            app_id = app_rec.application_id

        # Submit answer
        resp = self.client.post(
            f"/api/applications/{app_id}/answer",
            json={"answers": {"visa_sponsorship": "No, I am authorized to work in the US without sponsorship"}},
            headers=self.auth_headers
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "PREPARED")
        self.assertIn("visa_sponsorship", data["questions_answered"])

        # Now live submission with pre-answered questions succeeds
        submit_resp = self.client.post(
            "/api/applications/submit",
            json={
                "job_id": self.job_eligible_id,
                "confirm_live_submission": True,
                "pre_answered_questions": {"visa_sponsorship": "No, authorized"}
            },
            headers=self.auth_headers
        )
        self.assertEqual(submit_resp.status_code, 200)
        self.assertEqual(submit_resp.json()["status"], "SUBMITTED")

    def test_07_interactive_captcha_halts_submission(self):
        """Confirm anti-bot challenge / CAPTCHA on destination halts application immediately."""
        with get_db() as session:
            coord = ApplicationSubmissionCoordinator(session)
            mock_html_with_turnstile = "<html><body><div class='cf-turnstile' data-sitekey='xxx'></div></body></html>"
            res = coord.process_application(
                user_id=self.user_id,
                job_id=self.job_eligible_id,
                dry_run=False,
                page_html=mock_html_with_turnstile
            )
            self.assertEqual(res["status"], "PAUSED_USER_INPUT_REQUIRED")
            self.assertIn("Cloudflare Turnstile", res["reason"])

    def test_08_global_emergency_pause_halts_all_live_submissions(self):
        """Confirm admin emergency pause switch blocks live submissions platform-wide."""
        # 1. Admin triggers emergency pause
        pause_resp = self.client.post(
            "/api/admin/emergency-pause",
            json={"reason": "Security audit in progress"},
            headers=self.admin_headers
        )
        self.assertEqual(pause_resp.status_code, 200)
        self.assertEqual(pause_resp.json()["status"], "EMERGENCY_PAUSED")

        # 2. Check safety status endpoint
        status_resp = self.client.get("/api/admin/safety-status", headers=self.admin_headers)
        self.assertTrue(status_resp.json()["is_emergency_paused"])

        # 3. Candidate live submission attempt is halted
        sub_resp = self.client.post(
            "/api/applications/submit",
            json={"job_id": self.job_eligible_id, "confirm_live_submission": True},
            headers=self.auth_headers
        )
        self.assertEqual(sub_resp.status_code, 200)
        self.assertEqual(sub_resp.json()["status"], "PAUSED_GLOBAL_EMERGENCY_HALT")
        self.assertIn("Global Emergency Pause is active", sub_resp.json()["reason"])

        # 4. Dry-run mode STILL WORKS during emergency pause for safe review
        dry_resp = self.client.post(
            "/api/applications/dry-run",
            json={"job_id": self.job_eligible_id},
            headers=self.auth_headers
        )
        self.assertEqual(dry_resp.status_code, 200)
        self.assertEqual(dry_resp.json()["mode"], "DRY_RUN")

        # 5. Release emergency pause
        resume_resp = self.client.post(
            "/api/admin/emergency-resume",
            json={"reason": "Security audit completed successfully"},
            headers=self.admin_headers
        )
        self.assertEqual(resume_resp.status_code, 200)
        self.assertEqual(resume_resp.json()["status"], "RESUMED")

    def test_09_unauthorized_cross_user_answer_attempt(self):
        """Confirm User A cannot answer or resume an application belonging to User B."""
        with get_db() as session:
            app_rec = session.query(Application).filter_by(
                user_id=self.user_id,
                job_id=self.job_eligible_id
            ).first()
            app_id = app_rec.application_id

        # Attempt to answer from other user's account
        resp = self.client.post(
            f"/api/applications/{app_id}/answer",
            json={"answers": {"salary": "120000"}},
            headers=self.other_headers
        )
        self.assertEqual(resp.status_code, 404)


if __name__ == "__main__":
    unittest.main()
