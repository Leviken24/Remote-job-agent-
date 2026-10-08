"""Automated test suite for Phase 22: Contract, Equity & Offer Compensation Term Sheet Analyzer."""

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
from job_analyzer.offer_analyzer import OfferTermAnalyzer, OfferTerms, OfferAnalysisReport
from backend.main import app
from backend.auth_deps import get_current_user


class TestPhase22OfferAnalyzer(unittest.TestCase):
    """Verifies offer compensation math, equity vesting evaluation, contract clause auditing, and API endpoints."""

    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.analyzer = OfferTermAnalyzer()

        self.sample_terms = OfferTerms(
            company="RemoteUnicorn",
            base_salary_usd=165000.0,
            signing_bonus_usd=15000.0,
            equity_type="RSU",
            equity_total_value_usd=120000.0,
            vesting_years=4,
            has_one_year_cliff=True,
            remote_stipend_annual_usd=3000.0
        )

    def test_1_compensation_calculations(self):
        """1. OfferTermAnalyzer accurately computes first-year cash, annual equity, and 4-year totals."""
        rep = self.analyzer.analyze_offer(self.sample_terms)

        self.assertIsInstance(rep, OfferAnalysisReport)
        # First year cash = base (165k) + signing (15k) + remote stipend (3k) = 183k
        self.assertEqual(rep.first_year_cash_usd, 183000.0)
        # Annualized total = base (165k) + equity/4 (30k) + stipend (3k) = 198k
        self.assertEqual(rep.annualized_total_comp_usd, 198000.0)
        # 4-year total = (165k*4) + 120k + 15k + (3k*4) = 660k + 120k + 15k + 12k = 807k
        self.assertEqual(rep.four_year_expected_comp_usd, 807000.0)

    def test_2_non_compete_clause_detection(self):
        """2. OfferTermAnalyzer flags post-employment non-compete clauses as legal risks."""
        contract_text = "The Employee agrees that during employment and for 12 months thereafter, they shall not engage in competing businesses."
        rep = self.analyzer.analyze_offer(self.sample_terms, contract_text=contract_text)

        self.assertTrue(any("non-compete" in flag.lower() for flag in rep.legal_risk_flags))

    def test_3_broad_ip_clause_detection(self):
        """3. OfferTermAnalyzer flags broad intellectual property claims over off-hours inventions."""
        contract_text = "Company owns all inventions developed by employee during personal time or outside working hours."
        rep = self.analyzer.analyze_offer(self.sample_terms, contract_text=contract_text)

        self.assertTrue(any("broad ip" in flag.lower() for flag in rep.legal_risk_flags))

    def test_4_counter_offer_playbook_generation(self):
        """4. OfferTermAnalyzer generates actionable counter-offer playbook and talking points."""
        rep = self.analyzer.analyze_offer(self.sample_terms)

        self.assertGreaterEqual(len(rep.counter_offer_playbook), 3)
        self.assertTrue(any("base salary" in pt.lower() for pt in rep.counter_offer_playbook))

    def test_5_api_analyze_offer_endpoint(self):
        """5. FastAPI /api/applications/{id}/analyze-offer returns structured offer analysis."""
        client = TestClient(app)

        with get_db() as db:
            user = db.query(User).first()
            job = db.query(Job).first()

            app_rec = Application(
                user_id=user.id,
                job_id=job.job_id,
                status="OFFER"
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
                f"/api/applications/{target_app_id}/analyze-offer",
                json={
                    "base_salary_usd": 150000.0,
                    "signing_bonus_usd": 10000.0,
                    "equity_type": "RSU",
                    "equity_total_value_usd": 80000.0
                }
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertIn("first_year_cash_usd", data)
            self.assertIn("annualized_total_comp_usd", data)
            self.assertIn("counter_offer_playbook", data)
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()
