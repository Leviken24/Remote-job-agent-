"""Automated test suite for Phase 21: Take-Home Technical Assessment & Code Challenge Analyzer."""

from __future__ import annotations
import unittest
from fastapi.testclient import TestClient

import sys
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from database.connection import get_db, init_db
from database.models import User
from job_analyzer.assessment_analyzer import AssessmentAnalyzer, TakeHomeAnalysisReport
from backend.main import app
from backend.auth_deps import get_current_user


class TestPhase21AssessmentAnalyzer(unittest.TestCase):
    """Verifies technical take-home assignment decomposition, scaffolding, and API endpoints."""

    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.analyzer = AssessmentAnalyzer()
        self.sample_prompt = """
        # Real-Time Event Ledger Challenge
        
        Requirements:
        - Build a REST API supporting POST /events and GET /events/summary.
        - Implement SQLite or PostgreSQL persistence with index on timestamp.
        - Implement input validation and error handling.
        
        Bonus:
        - Containerize using docker-compose.
        - Add Redis caching for the summary endpoint.
        """
        self.candidate_skills = ["Python", "FastAPI", "Docker", "PostgreSQL", "Redis"]

    def test_1_analyze_prompt_core_and_bonus_requirements(self):
        """1. AssessmentAnalyzer extracts core requirements and separates bonus items."""
        rep = self.analyzer.analyze_prompt(self.sample_prompt, self.candidate_skills)

        self.assertIsInstance(rep, TakeHomeAnalysisReport)
        self.assertEqual(rep.assignment_title, "Real-Time Event Ledger Challenge")
        self.assertGreaterEqual(len(rep.core_requirements), 2)
        self.assertGreaterEqual(len(rep.bonus_expectations), 1)
        self.assertGreaterEqual(rep.estimated_effort_hours, 1)

    def test_2_recommended_stack_grounding(self):
        """2. AssessmentAnalyzer grounds recommended stack strictly in candidate verified skills."""
        rep = self.analyzer.analyze_prompt(self.sample_prompt, self.candidate_skills)

        self.assertIn("Python", rep.recommended_tech_stack)
        self.assertIn("FastAPI", rep.recommended_tech_stack)
        self.assertIn("PostgreSQL", rep.recommended_tech_stack)

    def test_3_scaffolding_directory_and_testing_strategy(self):
        """3. AssessmentAnalyzer generates standard modular file hierarchy and testing rubric."""
        rep = self.analyzer.analyze_prompt(self.sample_prompt, self.candidate_skills)

        self.assertIn("app/main.py", rep.scaffolding.directory_structure)
        self.assertIn("Dockerfile", rep.scaffolding.directory_structure)
        self.assertGreaterEqual(len(rep.scaffolding.suggested_endpoints), 2)
        self.assertGreaterEqual(len(rep.senior_reviewer_rubric), 3)

    def test_4_api_analyze_assessment_endpoint(self):
        """4. FastAPI /api/interviews/analyze-assessment returns structured take-home plan."""
        client = TestClient(app)

        with get_db() as db:
            user = db.query(User).first()
            user_id = user.id

        class MockUser:
            def __init__(self):
                self.id = user_id
                self.email = "test@example.com"

        app.dependency_overrides[get_current_user] = lambda: MockUser()

        try:
            resp = client.post(
                "/api/interviews/analyze-assessment",
                json={"prompt_text": self.sample_prompt}
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertIn("assignment_title", data)
            self.assertIn("core_requirements", data)
            self.assertIn("scaffolding", data)
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()
