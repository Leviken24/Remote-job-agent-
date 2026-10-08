"""Automated test suite for Phase 17: Portfolio & GitHub Repository Deep-Scan Recommender."""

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
from job_analyzer.repo_recommender import ProjectRecommender, CandidateProject, ProjectRecommenderResult
from backend.main import app
from backend.auth_deps import get_current_user


class TestPhase17RepoRecommender(unittest.TestCase):
    """Verifies candidate project scoring, repository ranking, and API endpoints."""

    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.recommender = ProjectRecommender()

        self.project_backend = CandidateProject(
            title="FastGateway",
            description="Distributed API gateway with token rate limiting and PostgreSQL caching.",
            technologies=["Python", "FastAPI", "Docker", "PostgreSQL", "Redis"],
            repo_url="https://github.com/candidate/fast-gateway",
            has_tests=True,
            has_ci_cd=True
        )

        self.project_frontend = CandidateProject(
            title="DesignSystemUI",
            description="Component library built with React, TailwindCSS, and Storybook.",
            technologies=["React", "TypeScript", "TailwindCSS"],
            repo_url="https://github.com/candidate/design-system-ui",
            has_tests=True,
            has_ci_cd=False
        )

        self.project_ml = CandidateProject(
            title="VisionClassifier",
            description="Image segmentation pipeline using PyTorch and OpenCV.",
            technologies=["Python", "PyTorch", "OpenCV"],
            repo_url="https://github.com/candidate/vision-classifier",
            has_tests=False,
            has_ci_cd=False
        )

        self.backend_job_desc = """
        Looking for a Remote Senior Backend Engineer to build high-scale microservices using Python, FastAPI, Docker, and PostgreSQL.
        Experience with Redis caching and asynchronous distributed systems required.
        """

    def test_1_score_project_relevance_matching_skills(self):
        """1. ProjectRecommender awards high scores to projects with overlapping technologies."""
        rec = self.recommender.score_project_relevance(
            self.project_backend,
            self.backend_job_desc,
            ["Python", "FastAPI", "PostgreSQL", "Docker", "Redis"]
        )

        self.assertGreaterEqual(rec.relevance_score, 80.0)
        self.assertGreaterEqual(len(rec.matched_skills), 4)
        self.assertIn("Python", rec.matched_skills)
        self.assertIn("FastAPI", rec.matched_skills)
        self.assertIn("FastGateway", rec.application_talking_point)

    def test_2_recommend_top_projects_ranking(self):
        """2. ProjectRecommender correctly ranks backend project over frontend and ML projects for a backend role."""
        projects = [self.project_frontend, self.project_backend, self.project_ml]
        res = self.recommender.recommend_top_projects(
            job_id="job-backend-101",
            role="Backend Engineer",
            company="ScalableCo",
            job_description=self.backend_job_desc,
            candidate_projects=projects,
            top_n=2
        )

        self.assertIsInstance(res, ProjectRecommenderResult)
        self.assertEqual(len(res.top_recommendations), 2)
        # Top recommended project must be FastGateway
        self.assertEqual(res.top_recommendations[0].project.title, "FastGateway")
        self.assertGreater(
            res.top_recommendations[0].relevance_score,
            res.top_recommendations[1].relevance_score
        )

    def test_3_quality_boost_tests_and_cicd(self):
        """3. ProjectRecommender applies quality boosts for repositories with automated tests and CI/CD."""
        p_with_quality = CandidateProject(
            title="TestRunner",
            description="Utility with tests and CI.",
            technologies=["Go"],
            has_tests=True,
            has_ci_cd=True
        )
        p_without_quality = CandidateProject(
            title="TestRunnerNoCI",
            description="Utility without tests or CI.",
            technologies=["Go"],
            has_tests=False,
            has_ci_cd=False
        )

        rec_with = self.recommender.score_project_relevance(p_with_quality, "Go job", ["Go"])
        rec_without = self.recommender.score_project_relevance(p_without_quality, "Go job", ["Go"])

        self.assertGreater(rec_with.relevance_score, rec_without.relevance_score)

    def test_4_api_recommended_projects_endpoint(self):
        """4. FastAPI /api/matches/{job_id}/recommended-projects returns structured project recommendations."""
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
            resp = client.get(f"/api/matches/{target_job_id}/recommended-projects")
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertIn("top_recommendations", data)
            self.assertIn("total_evaluated_projects", data)
        finally:
            app.dependency_overrides.clear()


if __name__ == "__main__":
    unittest.main()
