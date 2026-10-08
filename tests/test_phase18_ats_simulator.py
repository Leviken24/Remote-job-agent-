"""Automated test suite for Phase 18: ATS Resume Parsing & Scoring Simulator."""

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
from resume_engine.ats_simulator import ATSSimulator, ATSSimulationReport
from backend.main import app
from backend.auth_deps import get_current_user


class TestPhase18ATSSimulator(unittest.TestCase):
    """Verifies commercial ATS text parsing emulation, warning triggers, and API endpoints."""

    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.simulator = ATSSimulator()

        self.good_resume = """
        John Doe
        john.doe@example.com | (555) 321-4567 | linkedin.com/in/johndoe
        
        Summary
        Senior Backend Engineer with 6+ years of distributed systems and cloud experience.
        
        Skills
        Python, FastAPI, Docker, PostgreSQL, Redis, AWS, Git
        
        Experience
        Senior Software Engineer - Tech Solutions (2021 - Present)
        - Engineered microservices handling 25M daily transactions.
        - Optimized database queries decreasing p99 latency by 45%.
        
        Education
        Bachelor of Science in Computer Science - State University (2020)
        
        Projects
        Distributed Queue - High throughput message queue in Python and Redis.
        """

    def test_1_simulate_standard_well_formatted_resume(self):
        """1. ATSSimulator awards high parseability score to well-structured standard resumes."""
        rep = self.simulator.simulate_parse(
            self.good_resume,
            target_job_keywords=["Python", "FastAPI", "Docker", "PostgreSQL"]
        )

        self.assertIsInstance(rep, ATSSimulationReport)
        self.assertGreaterEqual(rep.parseability_score, 85.0)
        self.assertEqual(rep.ats_readiness, "ATS_OPTIMIZED")
        self.assertEqual(rep.extracted_contact_info["email"], "john.doe@example.com")
        self.assertIn("experience", rep.identified_sections)
        self.assertIn("skills", rep.identified_sections)
        self.assertEqual(rep.keyword_match_ratio, 1.0)

    def test_2_simulate_missing_sections_and_contact_info(self):
        """2. ATSSimulator penalizes resumes missing crucial contact information and headers."""
        bad_resume = """
        Anonymous Coder
        
        About Me
        I like coding in Python and building games.
        
        Achievements
        Won hackathon in 2022.
        """
        rep = self.simulator.simulate_parse(bad_resume)

        self.assertLess(rep.parseability_score, 65.0)
        self.assertIn(rep.ats_readiness, ["MINOR_ISSUES", "POOR_PARSEABILITY"])
        self.assertIsNone(rep.extracted_contact_info["email"])
        self.assertIn("experience", rep.missing_standard_sections)
        warning_categories = [w.category for w in rep.warnings]
        self.assertIn("CONTACT_INFO", warning_categories)
        self.assertIn("SECTION_HEADERS", warning_categories)

    def test_3_keyword_match_ratio_and_warnings(self):
        """3. ATSSimulator calculates keyword match ratio and triggers keyword density warnings."""
        rep = self.simulator.simulate_parse(
            self.good_resume,
            target_job_keywords=["Kubernetes", "Rust", "Solidity", "GraphQL", "Haskell"]
        )

        self.assertLess(rep.keyword_match_ratio, 0.5)
        warning_messages = [w.message for w in rep.warnings]
        self.assertTrue(any("keywords" in m.lower() for m in warning_messages))

    def test_4_table_delimiter_warning(self):
        """4. ATSSimulator warns on excessive pipes/table delimiters that disrupt ATS parsing order."""
        table_heavy_resume = self.good_resume + ("\n| col1 | col2 | col3 | col4 | col5 |" * 10)
        rep = self.simulator.simulate_parse(table_heavy_resume)

        warning_cats = [w.category for w in rep.warnings]
        self.assertIn("FORMATTING", warning_cats)

    def test_5_api_simulate_ats_endpoint(self):
        """5. FastAPI /api/onboarding/resume/simulate-ats endpoint returns parsed ATS audit."""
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
                "/api/onboarding/resume/simulate-ats",
                json={
                    "resume_text": self.good_resume,
                    "target_keywords": ["Python", "Docker"]
                }
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertIn("parseability_score", data)
            self.assertIn("ats_readiness", data)
            self.assertIn("identified_sections", data)
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()
