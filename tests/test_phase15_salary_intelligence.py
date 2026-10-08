"""Automated test suite for Phase 15: Salary Intelligence & Remote Compensation Benchmark Engine."""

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
from job_analyzer.salary_engine import SalaryEngine, NormalizedSalary, SalaryBenchmarkResult
from backend.main import app
from backend.auth_deps import get_current_user


class TestPhase15SalaryIntelligence(unittest.TestCase):
    """Verifies salary extraction, currency normalization, market benchmarking, and API endpoints."""

    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.engine = SalaryEngine()

    def test_1_salary_extraction_yearly_k_format(self):
        """1. SalaryEngine extracts $130k - $175k USD annual compensation range."""
        text = "Compensation range is $130k - $175k USD annually depending on experience."
        norm = self.engine.extract_salary(text)

        self.assertTrue(norm.has_salary)
        self.assertEqual(norm.currency, "USD")
        self.assertEqual(norm.period, "YEARLY")
        self.assertEqual(norm.min_amount, 130000.0)
        self.assertEqual(norm.max_amount, 175000.0)
        self.assertEqual(norm.annual_min_usd, 130000.0)
        self.assertEqual(norm.annual_max_usd, 175000.0)

    def test_2_salary_extraction_hourly_format(self):
        """2. SalaryEngine normalizes hourly rates to 2080-hour annual equivalents."""
        text = "This contract role pays $75 - $95/hr fully remote."
        norm = self.engine.extract_salary(text)

        self.assertTrue(norm.has_salary)
        self.assertEqual(norm.period, "HOURLY")
        self.assertEqual(norm.min_amount, 75.0)
        self.assertEqual(norm.max_amount, 95.0)
        self.assertEqual(norm.annual_min_usd, 75.0 * 2080)
        self.assertEqual(norm.annual_max_usd, 95.0 * 2080)

    def test_3_salary_extraction_foreign_currencies(self):
        """3. SalaryEngine converts foreign currencies (EUR, GBP) into USD baselines."""
        eur_text = "Salary: €80,000 - €110,000 EUR per year."
        norm_eur = self.engine.extract_salary(eur_text)
        self.assertTrue(norm_eur.has_salary)
        self.assertEqual(norm_eur.currency, "EUR")
        self.assertAlmostEqual(norm_eur.annual_min_usd, 80000.0 * 1.08, places=1)

    def test_4_salary_benchmark_competitiveness_tiers(self):
        """4. SalaryEngine categorizes roles into market competitiveness tiers."""
        # Top-tier role: $260k Senior Backend
        high_text = "Offering $220,000 - $260,000 USD per annum."
        res_high = self.engine.benchmark_salary(high_text, domain="Software Engineering", seniority="Senior")
        self.assertEqual(res_high.competitiveness_tier, "TOP_TIER")
        self.assertTrue(res_high.target_satisfaction)

        # Below-market role: $90k Senior Backend
        low_text = "Offering $75,000 - $90,000 USD per annum."
        res_low = self.engine.benchmark_salary(low_text, domain="Software Engineering", seniority="Senior")
        self.assertEqual(res_low.competitiveness_tier, "BELOW_MARKET")

    def test_5_negotiation_counter_offer_and_talking_points(self):
        """5. SalaryEngine calculates counter offer anchor and generates talking points."""
        text = "Base salary is $140,000 - $160,000 USD."
        res = self.engine.benchmark_salary(
            text,
            domain="Software Engineering",
            seniority="Mid-Level",
            candidate_min_target_usd=150000.0
        )

        self.assertIsNotNone(res.suggested_counter_offer_usd)
        self.assertGreater(res.suggested_counter_offer_usd, 160000.0)
        self.assertGreaterEqual(len(res.negotiation_talking_points), 2)
        self.assertTrue(any("anchor" in pt.lower() for pt in res.negotiation_talking_points))

    def test_6_api_salary_insights_endpoint(self):
        """6. FastAPI /api/jobs/{job_id}/salary-insights returns structured benchmark report."""
        client = TestClient(app)

        with get_db() as db:
            job = db.query(Job).first()
            if not job:
                job = Job(
                    company="RemoteLabs",
                    role="Cloud Engineer",
                    job_url="https://remotelabs.example/jobs/cloud-eng",
                    description="Cloud role paying $150,000 - $180,000 USD per year.",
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
                self.id = "mock-usr-salary"
                self.email = "salary@example.com"

        app.dependency_overrides[get_current_user] = lambda: MockUser()

        try:
            resp = client.get(f"/api/jobs/{target_job_id}/salary-insights")
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertIn("market_p50_usd", data)
            self.assertIn("competitiveness_tier", data)
            self.assertIn("negotiation_talking_points", data)
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()
