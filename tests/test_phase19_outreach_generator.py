"""Automated test suite for Phase 19: Cover Letter & Asynchronous Outreach Generator."""

from __future__ import annotations
import unittest
from fastapi.testclient import TestClient

import sys
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from database.connection import get_db, init_db
from database.models import User, Job
from resume_engine.outreach_generator import OutreachGenerator, OutreachMessage
from backend.main import app
from backend.auth_deps import get_current_user


class TestPhase19OutreachGenerator(unittest.TestCase):
    """Verifies zero-fluff cover letters, brevity constraints, and API endpoints."""

    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.generator = OutreachGenerator()
        self.verified_skills = ["Python", "FastAPI", "PostgreSQL", "Docker"]

    def test_1_hiring_manager_letter_word_count_and_content(self):
        """1. OutreachGenerator produces a concise (<180 words) technical letter referencing candidate projects."""
        msg = self.generator.generate_hiring_manager_letter(
            candidate_name="Alex Mercer",
            target_company="Stripe",
            target_role="Backend Engineer",
            verified_skills=self.verified_skills,
            top_project_title="FastAPI Microservice",
            top_project_desc="Engineered an event-driven payment ledger with idempotent retries."
        )

        self.assertIsInstance(msg, OutreachMessage)
        self.assertEqual(msg.outreach_type, "HIRING_MANAGER_LETTER")
        self.assertLessEqual(msg.word_count, 180)
        self.assertIn("Alex Mercer", msg.message_body)
        self.assertIn("Stripe", msg.message_body)
        self.assertIn("Python", msg.message_body)
        self.assertIn("FastAPI Microservice", msg.message_body)

    def test_2_recruiter_cold_message_brevity(self):
        """2. OutreachGenerator produces ultra-concise (<100 words) recruiter direct messages."""
        msg = self.generator.generate_recruiter_cold_message(
            candidate_name="Alex Mercer",
            target_company="Canonical",
            target_role="Systems Engineer",
            verified_skills=self.verified_skills
        )

        self.assertLessEqual(msg.word_count, 90)
        self.assertIn("Canonical", msg.message_body)
        self.assertIn("Python", msg.message_body)

    def test_3_zero_fluff_cliche_filter(self):
        """3. OutreachGenerator strictly enforces a cliche-free standard."""
        msg = self.generator.generate_hiring_manager_letter(
            candidate_name="Alex Mercer",
            target_company="TechCorp",
            target_role="Software Engineer",
            verified_skills=self.verified_skills
        )

        lower_body = msg.message_body.lower()
        self.assertNotIn("passionate and hardworking", lower_body)
        self.assertNotIn("dynamic team player", lower_body)
        self.assertNotIn("go-getter", lower_body)

    def test_4_api_outreach_endpoint(self):
        """4. FastAPI /api/matches/{job_id}/outreach returns generated outreach notes."""
        client = TestClient(app)

        with get_db() as db:
            job = db.query(Job).first()
            user = db.query(User).first()
            target_job_id = job.job_id
            user_id = user.id

        class MockUser:
            def __init__(self):
                self.id = user_id
                self.email = "test@example.com"

        app.dependency_overrides[get_current_user] = lambda: MockUser()

        try:
            # Test Hiring Manager Letter
            resp1 = client.post(
                f"/api/matches/{target_job_id}/outreach",
                json={"outreach_type": "HIRING_MANAGER_LETTER"}
            )
            self.assertEqual(resp1.status_code, 200)
            data1 = resp1.json()
            self.assertIn("subject_line", data1)
            self.assertIn("message_body", data1)
            self.assertIn("key_hooks", data1)

            # Test Recruiter Cold DM
            resp2 = client.post(
                f"/api/matches/{target_job_id}/outreach",
                json={"outreach_type": "RECRUITER_DM"}
            )
            self.assertEqual(resp2.status_code, 200)
            data2 = resp2.json()
            self.assertLessEqual(data2["word_count"], 100)
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()
