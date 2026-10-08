"""Automated test suite for Phase 14: Interview Preparation Engine & Mock Recruiter Coach."""

from __future__ import annotations
import unittest
from fastapi.testclient import TestClient
from pathlib import Path

import sys
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from database.connection import get_db, init_db
from database.models import User, UserProfile, Job, Application
from job_analyzer.interview_prep import InterviewPrepGenerator, InterviewPrepKit
from agent.interview_coach import InterviewCoach, ResponseEvaluationResult
from backend.main import app
from backend.auth_deps import get_current_user


class TestPhase14InterviewPrepAndCoach(unittest.TestCase):
    """Verifies targeted interview prep kit generation, answer evaluation, and API endpoints."""

    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.generator = InterviewPrepGenerator()
        self.coach = InterviewCoach()

        self.candidate_skills = ["Python", "FastAPI", "Docker", "PostgreSQL", "Redis", "Security"]
        self.candidate_projects = [{"title": "Cloud Scaler", "description": "Auto-scaling microservices on AWS"}]
        self.candidate_experience = [{"company": "Tech Corp", "role": "Backend Engineer"}]

        self.job_desc = """
        We are seeking a Senior Remote Backend Engineer at CloudScale to build resilient microservices,
        optimize low-latency database queries in PostgreSQL, and maintain secure authentication APIs using Docker and JWT.
        """

    def test_1_interview_prep_generator_technical_questions(self):
        """1. InterviewPrepGenerator creates technical questions matching job requirements."""
        kit = self.generator.generate_prep_kit(
            application_id="app-101",
            company="CloudScale",
            role="Backend Engineer",
            job_description=self.job_desc,
            candidate_skills=self.candidate_skills,
            candidate_projects=self.candidate_projects,
            candidate_experience=self.candidate_experience
        )

        self.assertIsInstance(kit, InterviewPrepKit)
        self.assertGreaterEqual(len(kit.technical_questions), 2)
        q_texts = [q.question for q in kit.technical_questions]
        self.assertTrue(any("latency" in q.lower() or "api" in q.lower() for q in q_texts))

        # Check skills alignment
        for tq in kit.technical_questions:
            self.assertTrue(len(tq.related_skills) > 0)
            self.assertTrue(len(tq.suggested_topics) > 0)

    def test_2_interview_prep_generator_behavioral_star(self):
        """2. InterviewPrepGenerator creates behavioral questions grounded in candidate projects."""
        kit = self.generator.generate_prep_kit(
            application_id="app-102",
            company="CloudScale",
            role="Backend Engineer",
            job_description=self.job_desc,
            candidate_skills=self.candidate_skills,
            candidate_projects=self.candidate_projects,
            candidate_experience=self.candidate_experience
        )

        self.assertGreaterEqual(len(kit.behavioral_questions), 2)
        star_hooks = [bq.sample_experience_hook for bq in kit.behavioral_questions]
        # Should reference the candidate's actual project 'Cloud Scaler'
        self.assertTrue(any("Cloud Scaler" in hook for hook in star_hooks))

    def test_3_interview_prep_generator_reverse_questions_and_talking_points(self):
        """3. InterviewPrepGenerator supplies questions for interviewer and company talking points."""
        kit = self.generator.generate_prep_kit(
            application_id="app-103",
            company="CloudScale",
            role="Backend Engineer",
            job_description=self.job_desc,
            candidate_skills=self.candidate_skills
        )

        self.assertGreaterEqual(len(kit.questions_for_interviewer), 4)
        self.assertGreaterEqual(len(kit.company_talking_points), 3)
        self.assertTrue(any("CloudScale" in tp for tp in kit.company_talking_points))

    def test_4_interview_coach_evaluates_technical_response(self):
        """4. InterviewCoach grades a detailed technical answer with depth and vocabulary."""
        strong_answer = """
        When designing our high-throughput REST API at Tech Corp, we faced severe latency bottlenecks during peak traffic.
        I analyzed database connection pooling in PostgreSQL and implemented an async Redis cache layer for read-heavy routes.
        Additionally, we containerized the backend using multi-stage Docker builds to ensure consistent CI/CD deployments.
        As a measurable result, our 99th percentile API latency dropped by 65% and database throughput increased threefold.
        """

        res = self.coach.evaluate_response(
            question="How do you optimize API endpoints under heavy load?",
            question_type="technical",
            candidate_answer=strong_answer,
            candidate_skills=self.candidate_skills
        )

        self.assertIsInstance(res, ResponseEvaluationResult)
        self.assertGreaterEqual(res.overall_score, 70.0)
        self.assertGreaterEqual(res.technical_depth_score, 70.0)
        self.assertGreaterEqual(res.star_structure_score, 50.0)
        self.assertGreater(len(res.strengths), 0)

    def test_5_interview_coach_evaluates_behavioral_star_response(self):
        """5. InterviewCoach identifies Situation, Task, Action, and Result markers."""
        star_answer = """
        In my previous project, we encountered a critical production deadlock during database migrations.
        My objective was to resolve the issue without taking down our payment services.
        I quickly implemented an automated rollback script, isolated the unindexed foreign key lock, and tested the patch.
        The result was zero lost transactions and we reduced our planned deployment window by 40%.
        """

        res = self.coach.evaluate_response(
            question="Tell me about a technical risk you resolved under pressure.",
            question_type="behavioral",
            candidate_answer=star_answer,
            candidate_skills=self.candidate_skills
        )

        self.assertGreaterEqual(res.star_structure_score, 75.0)
        self.assertGreaterEqual(res.overall_score, 65.0)

    def test_6_interview_coach_penalizes_vague_or_short_answers(self):
        """6. InterviewCoach penalizes short answers and offers constructive restructuring guidance."""
        short_answer = "I just used Docker and it made things faster."

        res = self.coach.evaluate_response(
            question="How do you handle containerization?",
            question_type="technical",
            candidate_answer=short_answer,
            candidate_skills=self.candidate_skills
        )

        self.assertLess(res.overall_score, 65.0)
        self.assertGreater(len(res.improvement_areas), 0)
        self.assertIn("STAR", res.coaching_tip)

    def test_7_interview_api_routes_integration(self):
        """7. FastAPI /api/interviews endpoints return prep-kit and evaluate answers."""
        client = TestClient(app)

        with get_db() as db:
            user = db.query(User).first()
            app_rec = db.query(Application).filter_by(user_id=user.id).first()

            if not app_rec:
                job = db.query(Job).first()
                app_rec = Application(
                    user_id=user.id,
                    job_id=job.job_id,
                    status="INTERVIEW"
                )
                db.add(app_rec)
                db.commit()
                db.refresh(app_rec)

            target_app_id = app_rec.application_id
            user_id = user.id

        class MockUser:
            def __init__(self, uid):
                self.id = uid
                self.email = "candidate@example.com"

        app.dependency_overrides[get_current_user] = lambda: MockUser(user_id)

        try:
            # Test Prep Kit endpoint
            resp1 = client.get(f"/api/interviews/{target_app_id}/prep-kit")
            self.assertEqual(resp1.status_code, 200)
            data1 = resp1.json()
            self.assertIn("technical_questions", data1)
            self.assertIn("behavioral_questions", data1)
            self.assertIn("architecture_scenarios", data1)

            # Test Evaluate Response endpoint
            resp2 = client.post(
                f"/api/interviews/{target_app_id}/evaluate-response",
                json={
                    "question": "How do you handle API security?",
                    "question_type": "technical",
                    "candidate_answer": "I use JWT tokens with short expiry, validate input schemas with Pydantic, and run automated unit tests in CI/CD."
                }
            )
            self.assertEqual(resp2.status_code, 200)
            data2 = resp2.json()
            self.assertIn("overall_score", data2)
            self.assertIn("coaching_tip", data2)
            self.assertIn("strengths", data2)
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()
