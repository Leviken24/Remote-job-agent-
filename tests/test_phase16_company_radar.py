"""Automated test suite for Phase 16: Company Culture, Burnout Risk & Financial Stability Radar."""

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
from job_analyzer.company_radar import CompanyRadarAnalyzer, CompanyRadarReport
from backend.main import app
from backend.auth_deps import get_current_user


class TestPhase16CompanyRadar(unittest.TestCase):
    """Verifies burnout risk heuristics, culture health index, async remote maturity, and API routing."""

    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.analyzer = CompanyRadarAnalyzer()

    def test_1_healthy_culture_and_async_first(self):
        """1. CompanyRadarAnalyzer recognizes async-first and healthy work-life balance signals."""
        healthy_desc = """
        We are an asynchronous team prioritizing written documentation and psychological safety.
        We offer flexible hours, no-meeting days, and a $2,000 home office stipend with transparent compensation.
        """
        rep = self.analyzer.analyze_company_signals("AsyncLabs", healthy_desc)

        self.assertIsInstance(rep, CompanyRadarReport)
        self.assertEqual(rep.remote_maturity_rating, "ASYNC_FIRST")
        self.assertGreaterEqual(rep.culture_health_score, 80.0)
        self.assertLessEqual(rep.burnout_risk_score, 30.0)
        self.assertEqual(rep.radar_recommendation, "HIGHLY_RECOMMENDED")
        self.assertGreaterEqual(len(rep.green_flag_triggers), 2)
        self.assertEqual(len(rep.red_flag_triggers), 0)

    def test_2_burnout_red_flags_detection(self):
        """2. CompanyRadarAnalyzer catches crunch time, hustle culture, and toxic buzzwords."""
        toxic_desc = """
        Fast-paced startup looking for a rockstar engineer who can wear many hats.
        Must be willing to grind, handle high-pressure deadlines, and contribute during crunch time and weekend work.
        """
        rep = self.analyzer.analyze_company_signals("GrindCo", toxic_desc)

        self.assertGreaterEqual(rep.burnout_risk_score, 65.0)
        self.assertLessEqual(rep.culture_health_score, 45.0)
        self.assertEqual(rep.radar_recommendation, "HIGH_BURNOUT_RISK")
        self.assertGreaterEqual(len(rep.red_flag_triggers), 3)

    def test_3_remote_maturity_ratings(self):
        """3. CompanyRadarAnalyzer stratifies remote maturity based on working practices."""
        desc_async = "We believe in asynchronous communication and clear documentation-first specs."
        self.assertEqual(self.analyzer.analyze_company_signals("Co1", desc_async).remote_maturity_rating, "ASYNC_FIRST")

        desc_flex = "We provide flexible hours and work-life balance across US time zones."
        self.assertEqual(self.analyzer.analyze_company_signals("Co2", desc_flex).remote_maturity_rating, "FLEXIBLE_REMOTE")

    def test_4_financial_stability_index(self):
        """4. CompanyRadarAnalyzer boosts stability score for proven funding stages."""
        desc_series_b = "Backed by top tier VCs, we recently closed our Series B funding round and are profitable."
        rep = self.analyzer.analyze_company_signals("GrowthTech", desc_series_b, source_trust_level="HIGH")

        self.assertGreaterEqual(rep.financial_stability_score, 90.0)

    def test_5_api_company_radar_endpoint(self):
        """5. FastAPI /api/jobs/{job_id}/company-radar returns full radar report."""
        client = TestClient(app)

        with get_db() as db:
            job = db.query(Job).first()
            if not job:
                job = Job(
                    company="RadarTestCo",
                    role="Systems Engineer",
                    job_url="https://radartest.example/jobs/sys-eng",
                    description="Asynchronous remote team with flexible hours and competitive pay.",
                    source="direct_careers",
                    remote_status="FULLY_REMOTE",
                    legitimacy_status="VERIFIED"
                )
                db.add(job)
                db.commit()
                db.refresh(job)
            target_job_id = job.job_id

        class MockUser:
            def __init__(self):
                self.id = "mock-usr-radar"
                self.email = "radar@example.com"

        app.dependency_overrides[get_current_user] = lambda: MockUser()

        try:
            resp = client.get(f"/api/jobs/{target_job_id}/company-radar")
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertIn("culture_health_score", data)
            self.assertIn("burnout_risk_score", data)
            self.assertIn("remote_maturity_rating", data)
            self.assertIn("radar_recommendation", data)
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()
