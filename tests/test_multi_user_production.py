"""Comprehensive tests for multi-user architecture, authentication, and user data isolation."""

import unittest
import tempfile
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import (
    Base,
    User,
    UserProfile,
    UserPreferences,
    Job as JobModel,
    UserJobMatch,
    Application,
    Resume as ResumeModel
)
from backend.security import hash_password, verify_password, create_access_token, decode_access_token
from backend.storage import UserStorageManager
from job_analyzer.user_matcher import UserJobMatchingEngine
from job_analyzer.ai_provider import MockTestAIProvider


class TestMultiUserProduction(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.session = self.Session()
        
        self.tmp_storage = tempfile.TemporaryDirectory()
        self.storage_manager = UserStorageManager(Path(self.tmp_storage.name))

    def tearDown(self):
        self.session.close()
        Base.metadata.drop_all(self.engine)
        self.tmp_storage.cleanup()

    def test_password_hashing_and_jwt(self):
        pwd = "SecurePassword123!"
        hashed = hash_password(pwd)
        self.assertNotEqual(pwd, hashed)
        self.assertTrue(verify_password(pwd, hashed))
        self.assertFalse(verify_password("WrongPassword", hashed))

        token = create_access_token(user_id="user-123", email="user@test.com", role="user")
        payload = decode_access_token(token)
        self.assertIsNotNone(payload)
        self.assertEqual(payload["sub"], "user-123")
        self.assertEqual(payload["email"], "user@test.com")

    def test_user_data_isolation(self):
        """Prove that User A and User B cannot access each other's private data."""
        # Create User A
        user_a = User(
            email="user_a@test.com",
            password_hash=hash_password("PassA1234!"),
            name="Alice",
            role="user"
        )
        self.session.add(user_a)
        self.session.flush()

        # Create User B
        user_b = User(
            email="user_b@test.com",
            password_hash=hash_password("PassB1234!"),
            name="Bob",
            role="user"
        )
        self.session.add(user_b)
        self.session.commit()

        # User A saves private file
        dummy_file = Path(self.tmp_storage.name) / "dummy_resume.pdf"
        dummy_file.write_text("Alice Resume Content")
        
        stored_a = self.storage_manager.store_original_resume(
            user_id=user_a.id,
            source_file_path=dummy_file,
            file_hash="abcdef1234567890"
        )

        # Verification: User A has access to User A's file
        self.assertTrue(self.storage_manager.verify_user_file_access(user_a.id, stored_a))

        # Security assertion: User B has NO access to User A's file
        self.assertFalse(self.storage_manager.verify_user_file_access(user_b.id, stored_a))

    def test_shared_job_with_separate_user_matches(self):
        """Global job exists once, but yields independent matches for User A and User B."""
        # User A: Python + AWS Developer
        user_a = User(id="user-a", email="alice@test.com", password_hash="x", name="Alice")
        self.session.add(user_a)
        self.session.flush()

        profile_a = UserProfile(
            user_id=user_a.id,
            full_name="Alice",
            email=user_a.email,
            skills_json={"languages": ["Python", "SQL"], "cloud": ["AWS", "Docker"]}
        )
        pref_a = UserPreferences(user_id=user_a.id, remote_only=True)
        self.session.add_all([profile_a, pref_a])

        # User B: Junior Frontend without Python/AWS
        user_b = User(id="user-b", email="bob@test.com", password_hash="y", name="Bob")
        self.session.add(user_b)
        self.session.flush()

        profile_b = UserProfile(
            user_id=user_b.id,
            full_name="Bob",
            email=user_b.email,
            skills_json={"languages": ["HTML", "CSS"]}
        )
        pref_b = UserPreferences(user_id=user_b.id, remote_only=True)
        self.session.add_all([profile_b, pref_b])

        # Shared Global Canonical Job
        global_job = JobModel(
            company="CloudScale AI",
            role="Python Cloud Engineer",
            description="Seeking a Python engineer proficient in AWS, Docker, and SQL for our distributed backend.",
            source="yc-workatastartup",
            job_url="https://workatastartup.com/jobs/cloudscale-1",
            remote_status="FULLY_REMOTE",
            remote_confidence=1.0,
            is_test_data=False
        )
        self.session.add(global_job)
        self.session.commit()

        # Run User Matching
        matcher = UserJobMatchingEngine(self.session)
        match_a = matcher.evaluate_user_match(user_id=user_a.id, job=global_job)
        match_b = matcher.evaluate_user_match(user_id=user_b.id, job=global_job)

        # Assert User A scores high
        self.assertGreaterEqual(match_a.overall_match_score, 75.0)
        self.assertIn("Python", match_a.matched_skills_json)
        self.assertIn("AWS", match_a.matched_skills_json)

        # Assert User B scores lower with missing skills
        self.assertLess(match_b.overall_match_score, match_a.overall_match_score)
        self.assertIn("Python", match_b.missing_skills_json)

        # Total jobs in database is 1
        self.assertEqual(self.session.query(JobModel).count(), 1)
        # Separate user match records exist
        self.assertEqual(self.session.query(UserJobMatch).count(), 2)

    def test_remote_hard_gate_rejection(self):
        """Verify that hybrid roles are rejected immediately by the remote hard-gate."""
        user = User(id="user-r", email="remote@test.com", password_hash="x", name="RemoteSeeker")
        self.session.add(user)
        self.session.flush()

        pref = UserPreferences(user_id=user.id, remote_only=True)
        self.session.add(pref)

        hybrid_job = JobModel(
            company="Office Corp",
            role="Backend Developer",
            description="Work 3 days in office and 2 days home.",
            source="official-careers",
            job_url="https://officecorp.com/careers/1",
            remote_status="HYBRID",
            is_test_data=False
        )
        self.session.add(hybrid_job)
        self.session.commit()

        matcher = UserJobMatchingEngine(self.session)
        match = matcher.evaluate_user_match(user_id=user.id, job=hybrid_job)

        self.assertEqual(match.eligibility_status, "INELIGIBLE_REMOTE_GATE")
        self.assertEqual(match.overall_match_score, 0.0)

    def test_mock_ai_provider_caching(self):
        provider = MockTestAIProvider(canned_response={"analyzed": True, "skills": ["Python"]})
        res1 = provider.generate_json("Analyze job")
        res2 = provider.generate_json("Analyze job")
        self.assertEqual(res1, res2)
        self.assertTrue(res1["analyzed"])


if __name__ == "__main__":
    unittest.main()
