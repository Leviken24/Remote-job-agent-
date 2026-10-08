"""Tests for Phase 4: Multi-Dimensional Job Matching & Scoring Engine.

Verifies:
1. 5-factor scoring formula (Tech 40%, Exp 20%, Domain 15%, Role Pref 15%, Edu 10%).
2. Zero-hallucination ground truth enforcement on matched skills.
3. Seniority level alignment and senior role penalties.
4. Remote Hard-Gate gating before score calculation.
5. Action threshold routing (<60% Reject, 60-80% Auto-apply eligible, >80% High priority).
6. High-priority notification creation.
7. JobAnalysis table extraction and persistence.
"""

import unittest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import (
    Base,
    User as UserModel,
    UserProfile,
    UserPreferences,
    Job as JobModel,
    JobAnalysis,
    UserJobMatch,
    Notification
)
from job_analyzer.user_matcher import UserJobMatchingEngine


class TestPhase4MatchingEngine(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.session = self.Session()

        # Seed candidate user: early-career Python/Backend engineer
        self.user = UserModel(
            id="user-candidate-01",
            email="candidate@example.com",
            name="Levi Ken",
            password_hash="test-hash",
            is_active=True
        )
        self.session.add(self.user)

        self.profile = UserProfile(
            id="profile-01",
            user_id="user-candidate-01",
            full_name="Levi Ken",
            email="candidate@example.com",
            summary="Python backend engineer with experience in FastAPI, Docker, and AWS.",
            skills_json={
                "programming_languages": ["Python", "SQL", "TypeScript", "Bash"],
                "frameworks_and_libraries": ["FastAPI", "Flask", "React"],
                "cloud_technologies": ["AWS", "Docker"],
                "devops_and_tools": ["Git", "Linux", "GitHub Actions"],
                "cybersecurity_knowledge": ["JWT", "OAuth2", "OWASP"]
            },
            education_json=[
                {
                    "institution": "Tech University",
                    "degree": "Bachelor of Engineering",
                    "major": "Computer Science",
                    "graduation_year": 2024
                }
            ],
            work_experience_json=[
                {
                    "company": "Startup Labs",
                    "role": "Backend Engineering Intern",
                    "duration_months": 6
                }
            ]
        )
        self.session.add(self.profile)

        self.preferences = UserPreferences(
            id="pref-01",
            user_id="user-candidate-01",
            preferred_categories_json=["Software Engineering", "AI/ML", "Cloud", "Cybersecurity"],
            preferred_employment_types_json=["Internship", "Entry-Level", "Contract"],
            remote_only=True,
            auto_apply_enabled=False,
            dry_run=True
        )
        self.session.add(self.preferences)
        self.session.commit()

        self.matcher = UserJobMatchingEngine(self.session)

    def tearDown(self):
        self.session.close()
        Base.metadata.drop_all(self.engine)

    def test_remote_hard_gate_ineligibility(self):
        """Job that fails remote certainty is immediately disqualified with score 0.0."""
        job = JobModel(
            job_id="job-hybrid-01",
            company="Legacy Corp",
            role="Python Developer",
            description="Hybrid role requiring 3 days in office.",
            source="test",
            job_url="https://example.com/job1",
            status="REJECTED",
            remote_status="HYBRID"
        )
        self.session.add(job)
        self.session.commit()

        match = self.matcher.evaluate_user_match("user-candidate-01", job)
        self.assertEqual(match.eligibility_status, "INELIGIBLE_REMOTE_GATE")
        self.assertEqual(match.overall_match_score, 0.0)
        self.assertEqual(len(match.matched_skills_json), 0)

    def test_technical_skill_matching_and_zero_hallucination(self):
        """Matched skills must ONLY contain skills present in candidate profile."""
        job = JobModel(
            job_id="job-python-01",
            company="CloudFlow",
            role="Backend Engineer (Remote)",
            description="We are seeking an engineer proficient in Python, FastAPI, Docker, and Kubernetes.",
            source="official-company-careers",
            job_url="https://example.com/job2",
            status="VERIFIED",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(job)
        self.session.commit()

        match = self.matcher.evaluate_user_match("user-candidate-01", job)

        # Candidate has: Python, FastAPI, Docker
        # Job requires: Python, FastAPI, Docker, Kubernetes
        self.assertIn("Python", match.matched_skills_json)
        self.assertIn("FastAPI", match.matched_skills_json)
        self.assertIn("Docker", match.matched_skills_json)

        # Zero Hallucination: Candidate lacks Kubernetes -> must NOT be in matched skills
        self.assertNotIn("Kubernetes", match.matched_skills_json)
        self.assertIn("Kubernetes", match.missing_skills_json)

        # 3 out of 4 skills matched = 75.0% technical score
        self.assertAlmostEqual(match.technical_match_score, 75.0, places=1)

    def test_seniority_entry_level_alignment(self):
        """Internship or entry-level roles achieve high experience alignment for early-career candidate."""
        job = JobModel(
            job_id="job-intern-01",
            company="NextGen AI",
            role="Software Engineer Intern",
            description="Graduate or student internship building Python backend microservices.",
            source="yc-workatastartup",
            job_url="https://example.com/job3",
            status="VERIFIED",
            remote_status="REMOTE_INTERNSHIP"
        )
        self.session.add(job)
        self.session.commit()

        match = self.matcher.evaluate_user_match("user-candidate-01", job)
        self.assertGreaterEqual(match.experience_match_score, 90.0)

    def test_seniority_senior_role_penalty(self):
        """Senior roles requiring 5+ years experience receive an appropriate seniority mismatch penalty."""
        job = JobModel(
            job_id="job-senior-01",
            company="Enterprise Data",
            role="Principal Staff Software Engineer",
            description="Requires 8+ years of experience leading engineering teams and distributed systems architecture.",
            source="official-company-careers",
            job_url="https://example.com/job4",
            status="VERIFIED",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(job)
        self.session.commit()

        match = self.matcher.evaluate_user_match("user-candidate-01", job)
        self.assertLessEqual(match.experience_match_score, 50.0)

    def test_threshold_reject_under_60(self):
        """Unrelated non-technical job yields score < 60% and REJECT_UNDER_THRESHOLD."""
        job = JobModel(
            job_id="job-unrelated-01",
            company="Retail Mart",
            role="Store Operations Associate",
            description="Manage inventory logistics, store display, and cashier duties.",
            source="test",
            job_url="https://example.com/job5",
            status="VERIFIED",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(job)
        self.session.commit()

        match = self.matcher.evaluate_user_match("user-candidate-01", job)
        self.assertEqual(match.eligibility_status, "REJECT_UNDER_THRESHOLD")
        self.assertLess(match.overall_match_score, 60.0)

    def test_threshold_auto_apply_eligible_60_to_80(self):
        """Moderate match (60-80%) qualifies as ELIGIBLE_AUTO_APPLY."""
        job = JobModel(
            job_id="job-moderate-01",
            company="WebTech",
            role="Mid-Level Fullstack Developer",
            description="Build applications using React, Node.js, Ruby, and PostgreSQL. 3+ years experience.",
            source="official-company-careers",
            job_url="https://example.com/job6",
            status="VERIFIED",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(job)
        self.session.commit()

        match = self.matcher.evaluate_user_match("user-candidate-01", job)
        self.assertGreaterEqual(match.overall_match_score, 60.0)
        self.assertLessEqual(match.overall_match_score, 80.0)
        self.assertEqual(match.eligibility_status, "ELIGIBLE_AUTO_APPLY")

    def test_threshold_high_priority_review_and_notification(self):
        """Score > 80% marks HIGH_PRIORITY_REVIEW and generates a Notification record."""
        job = JobModel(
            job_id="job-perfect-01",
            company="Pythonic Cloud",
            role="Junior Backend Engineer",
            description=(
                "Entry-level software engineer to build scalable APIs using Python, FastAPI, "
                "Docker, and AWS. Ideal for recent graduates with computer science background."
            ),
            source="yc-workatastartup",
            job_url="https://example.com/job7",
            status="VERIFIED",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(job)
        self.session.commit()

        match = self.matcher.evaluate_user_match("user-candidate-01", job)
        self.assertGreater(match.overall_match_score, 80.0)
        self.assertEqual(match.eligibility_status, "HIGH_PRIORITY_REVIEW")

        # Verify notification dispatched to database
        notif = self.session.query(Notification).filter_by(
            user_id="user-candidate-01",
            notification_type="HIGH_MATCH"
        ).first()
        self.assertIsNotNone(notif)
        self.assertIn("Pythonic Cloud", notif.title)
        self.assertEqual(notif.payload_json["job_id"], "job-perfect-01")

    def test_job_analysis_extraction_and_persistence(self):
        """JobAnalysis is created and populated with technical domains and required skills."""
        job = JobModel(
            job_id="job-analysis-01",
            company="DevSec Ops Inc",
            role="Junior DevSecOps Engineer",
            description="Deploy CI/CD pipelines, configure Docker, Kubernetes, and enforce OWASP security.",
            source="official-company-careers",
            job_url="https://example.com/job8",
            status="VERIFIED",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(job)
        self.session.commit()

        self.matcher.evaluate_user_match("user-candidate-01", job)

        analysis = self.session.query(JobAnalysis).filter_by(job_id="job-analysis-01").first()
        self.assertIsNotNone(analysis)
        self.assertEqual(analysis.seniority_level, "Entry-Level")
        self.assertIn("Docker", analysis.required_skills_json)
        self.assertIn("OWASP", analysis.required_skills_json)
        self.assertIn("devops_devsecops", analysis.technical_domains_json)


if __name__ == "__main__":
    unittest.main()
