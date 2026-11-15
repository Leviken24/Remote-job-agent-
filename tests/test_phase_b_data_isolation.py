"""Phase B Multi-User Data Isolation and Cross-User Access Security Test Suite.

Verifies strict ownership enforcement across:
- Profiles & Preferences
- Original Resumes & Tailored Versions
- Job Matches & Match Reasoning
- Applications, Status Transitions & Application Events
- Interview Prep Kits & Offer Analyzers
- User Storage Confinement (Path Traversal & Ownership Checks)
- Administrative Role Privilege Gating
"""

import unittest
import uuid
from pathlib import Path
from fastapi.testclient import TestClient

from database.connection import get_db, init_db
from database.models import (
    User,
    UserProfile,
    UserPreferences,
    Job as JobModel,
    UserJobMatch,
    Application,
    ApplicationEvent,
    ResumeVersion,
    Resume as ResumeModel
)
from backend.main import app
from backend.auth_deps import get_current_user
from backend.storage import storage_manager


class TestPhaseBDataIsolation(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.client = TestClient(app)
        self.suffix = uuid.uuid4().hex[:6]
        self.user_a_id = f"user_a_{self.suffix}"
        self.user_b_id = f"user_b_{self.suffix}"
        self.job_id = f"job_iso_{self.suffix}"
        self.app_b_id = f"app_b_{self.suffix}"

        with get_db() as session:
            # 1. User A (Candidate)
            user_a = User(
                id=self.user_a_id,
                email=f"alice_{self.suffix}@test.com",
                name="Alice Candidate",
                password_hash="hash_a",
                role="user",
                is_active=True
            )
            profile_a = UserProfile(
                user_id=self.user_a_id,
                full_name="Alice Candidate",
                email=f"alice_{self.suffix}@test.com",
                skills_json={"languages": ["Python", "Go"]},
                summary="Alice's Private Summary"
            )
            pref_a = UserPreferences(
                user_id=self.user_a_id,
                remote_only=True,
                auto_apply_enabled=False,
                dry_run=True,
                min_match_score=70.0
            )

            # 2. User B (Candidate)
            user_b = User(
                id=self.user_b_id,
                email=f"bob_{self.suffix}@test.com",
                name="Bob Candidate",
                password_hash="hash_b",
                role="user",
                is_active=True
            )
            profile_b = UserProfile(
                user_id=self.user_b_id,
                full_name="Bob Candidate",
                email=f"bob_{self.suffix}@test.com",
                skills_json={"languages": ["Rust", "TypeScript"]},
                summary="Bob's Confidential Profile"
            )
            pref_b = UserPreferences(
                user_id=self.user_b_id,
                remote_only=True,
                auto_apply_enabled=False,
                dry_run=True,
                min_match_score=65.0
            )

            # 3. Canonical Global Job
            job = JobModel(
                job_id=self.job_id,
                company="Acme Global Inc",
                role="Senior Distributed Systems Engineer",
                description="Looking for Rust and Distributed Systems experts.",
                source="yc-workatastartup",
                job_url=f"https://acme.com/jobs/{self.job_id}",
                remote_status="FULLY_REMOTE",
                remote_confidence=1.0,
                is_test_data=False
            )

            # 4. User B's Application & Match
            match_b = UserJobMatch(
                user_id=self.user_b_id,
                job_id=self.job_id,
                overall_match_score=88.5,
                technical_match_score=90.0,
                experience_match_score=85.0,
                education_match_score=80.0,
                project_match_score=88.0,
                domain_match_score=85.0,
                role_preference_score=90.0,
                matched_skills_json=["Rust"],
                missing_skills_json=[],
                reasoning="Strong match on Rust",
                eligibility_status="HIGH_PRIORITY_REVIEW"
            )
            app_b = Application(
                application_id=self.app_b_id,
                user_id=self.user_b_id,
                job_id=self.job_id,
                status="PREPARED",
                is_dry_run=True
            )

            # 5. User B's Tailored Resume Version
            resume_b = ResumeVersion(
                user_id=self.user_b_id,
                job_id=self.job_id,
                version_tag=f"RESUME-BOB-{self.suffix}",
                file_path=f"data/storage/users/{self.user_b_id}/resumes/tailored/bob_resume.pdf",
                file_hash="hash_bob_resume",
                tailored_markdown="# Bob's Tailored Resume Content",
                tailored_content_json={"skills": ["Rust"]},
                changes_summary='{"emphasized": ["Rust"]}'
            )

            session.add_all([user_a, profile_a, pref_a, user_b, profile_b, pref_b, job, match_b, app_b, resume_b])
            session.commit()

        # Mock User Instances for fast API dependency overriding
        class MockUser:
            def __init__(self, uid, email, name, role="user"):
                self.id = uid
                self.email = email
                self.name = name
                self.role = role
                self.org_id = None
                self.is_active = True

        self.mock_user_a = MockUser(self.user_a_id, f"alice_{self.suffix}@test.com", "Alice Candidate")
        self.mock_user_b = MockUser(self.user_b_id, f"bob_{self.suffix}@test.com", "Bob Candidate")

    def tearDown(self):
        app.dependency_overrides.clear()
        with get_db() as session:
            session.query(ApplicationEvent).filter(
                ApplicationEvent.application_id == self.app_b_id
            ).delete(synchronize_session=False)
            session.query(Application).filter(
                Application.application_id == self.app_b_id
            ).delete(synchronize_session=False)
            session.query(ResumeVersion).filter(
                ResumeVersion.user_id.in_([self.user_a_id, self.user_b_id])
            ).delete(synchronize_session=False)
            session.query(UserJobMatch).filter(
                UserJobMatch.user_id.in_([self.user_a_id, self.user_b_id])
            ).delete(synchronize_session=False)
            session.query(UserPreferences).filter(
                UserPreferences.user_id.in_([self.user_a_id, self.user_b_id])
            ).delete(synchronize_session=False)
            session.query(UserProfile).filter(
                UserProfile.user_id.in_([self.user_a_id, self.user_b_id])
            ).delete(synchronize_session=False)
            session.query(User).filter(
                User.id.in_([self.user_a_id, self.user_b_id])
            ).delete(synchronize_session=False)
            session.query(JobModel).filter_by(job_id=self.job_id).delete(synchronize_session=False)
            session.commit()

    def test_profile_isolation(self):
        """User A requests /profile and sees ONLY User A's data, never User B's."""
        app.dependency_overrides[get_current_user] = lambda: self.mock_user_a

        resp = self.client.get("/api/onboarding/profile")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["full_name"], "Alice Candidate")
        self.assertIn("Python", str(data["skills"]))
        self.assertNotIn("Bob", data["full_name"])
        self.assertNotIn("Confidential", str(data.get("summary")))

    def test_matches_isolation(self):
        """User A requests /matches and sees 0 matches, cannot see User B's match."""
        # 1. As User B -> sees match
        app.dependency_overrides[get_current_user] = lambda: self.mock_user_b
        resp_b = self.client.get("/api/matches/")
        self.assertEqual(resp_b.status_code, 200)
        self.assertEqual(len(resp_b.json()), 1)
        self.assertEqual(resp_b.json()[0]["job_id"], self.job_id)

        # 2. As User A -> receives empty match list
        app.dependency_overrides[get_current_user] = lambda: self.mock_user_a
        resp_a = self.client.get("/api/matches/")
        self.assertEqual(resp_a.status_code, 200)
        self.assertEqual(len(resp_a.json()), 0)

    def test_tailored_resume_isolation(self):
        """User A attempts to access User B's tailored resume and is rejected with 404."""
        app.dependency_overrides[get_current_user] = lambda: self.mock_user_a

        resp = self.client.get(f"/api/matches/{self.job_id}/resume")
        self.assertEqual(resp.status_code, 404)
        self.assertIn("No tailored resume found", resp.json()["detail"])

    def test_application_list_isolation(self):
        """User A lists applications and cannot view User B's application."""
        app.dependency_overrides[get_current_user] = lambda: self.mock_user_a

        resp = self.client.get("/api/applications/")
        self.assertEqual(resp.status_code, 200)
        apps = resp.json()
        self.assertEqual(len(apps), 0)

    def test_unauthorized_application_status_mutation(self):
        """User A attempts to modify User B's application status and is rejected."""
        app.dependency_overrides[get_current_user] = lambda: self.mock_user_a

        resp = self.client.put(
            f"/api/applications/{self.app_b_id}/status",
            json={"status": "WITHDRAWN", "notes": "Malicious status update attempt"}
        )
        # Must be rejected because User A does not own this application
        self.assertEqual(resp.status_code, 404)

        # Verify in DB that User B's application remained unchanged
        with get_db() as session:
            app_b = session.query(Application).filter_by(application_id=self.app_b_id).first()
            self.assertEqual(app_b.status, "PREPARED")

    def test_unauthorized_interview_prep_access(self):
        """User A attempts to access User B's interview prep kit and is rejected with 404."""
        app.dependency_overrides[get_current_user] = lambda: self.mock_user_a

        resp = self.client.get(f"/api/interviews/{self.app_b_id}/prep-kit")
        self.assertEqual(resp.status_code, 404)

    def test_unauthorized_browser_fill_execution(self):
        """User A attempts to trigger browser automation on User B's application and is blocked."""
        app.dependency_overrides[get_current_user] = lambda: self.mock_user_a

        resp = self.client.post(f"/api/applications/{self.app_b_id}/browser-fill")
        self.assertEqual(resp.status_code, 404)

    def test_unauthorized_offer_analysis(self):
        """User A attempts to trigger offer analysis on User B's application and is blocked."""
        app.dependency_overrides[get_current_user] = lambda: self.mock_user_a

        resp = self.client.post(
            f"/api/applications/{self.app_b_id}/analyze-offer",
            json={"base_salary_usd": 150000}
        )
        self.assertEqual(resp.status_code, 404)

    def test_storage_boundary_confinement(self):
        """Storage manager strictly rejects cross-user file access and path traversal."""
        # Simulated User B file in User B's directory
        user_b_dir = storage_manager.get_user_original_dir(self.user_b_id)
        user_b_file = user_b_dir / "confidential_resume.pdf"
        user_b_file.write_text("Confidential Content")

        try:
            # User B has access to User B's file
            self.assertTrue(storage_manager.verify_user_file_access(self.user_b_id, user_b_file))

            # User A is denied access to User B's file
            self.assertFalse(storage_manager.verify_user_file_access(self.user_a_id, user_b_file))

            # Traversal attempt (trying to reach user B from user A base)
            fake_traversal_path = Path(f"{storage_manager.base_dir}/{self.user_a_id}/../{self.user_b_id}/confidential_resume.pdf")
            self.assertFalse(storage_manager.verify_user_file_access(self.user_a_id, fake_traversal_path))
        finally:
            if user_b_file.exists():
                user_b_file.unlink()

    def test_unauthorized_admin_role_elevation(self):
        """Candidate User A cannot elevate their own or any other user's role."""
        app.dependency_overrides[get_current_user] = lambda: self.mock_user_a

        resp = self.client.put(
            f"/api/admin/users/{self.user_a_id}/role",
            json={"role": "admin"}
        )
        self.assertEqual(resp.status_code, 403)
        self.assertIn("Access forbidden", resp.json()["detail"])


if __name__ == "__main__":
    unittest.main()
