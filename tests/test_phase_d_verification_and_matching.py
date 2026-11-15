"""Comprehensive Unit & Integration Test Suite for Phase D: Verification & Matching Engine.

Validates:
1. Initial Match Policy:
   - Below 60%: do not apply; mark as a poor match (REJECT_UNDER_THRESHOLD).
   - 60-80%: eligible for resume tailoring and possible auto-apply (ELIGIBLE_AUTO_APPLY).
   - Above 80%: high priority; prepare tailored resume and notify user; do not auto-submit (HIGH_PRIORITY_REVIEW).
2. Independent Safety Gates (never overridden by match scores):
   - Remote Hard-Gate (INELIGIBLE_REMOTE_GATE)
   - Legitimacy Verification Gate (INELIGIBLE_VERIFICATION_GATE)
   - Unverified Gate (INELIGIBLE_UNVERIFIED_GATE)
   - Geographic Eligibility Gate (INELIGIBLE_GEO_GATE)
3. Multi-Factor Deterministic Scoring:
   - Technical skills match
   - Experience match
   - Education match
   - Project relevance
   - Overall match
4. Zero-Hallucination ground-truth enforcement on matched vs missing skills.
5. Handling of missing information (missing skills, education, projects, or job tech specs).
6. Non-hireability disclaimer and transparent explainability in reasoning.
7. User-specific match isolation and database persistence.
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


class TestPhaseDVerificationAndMatching(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.session = self.Session()

        # Seed primary candidate (Levi Ken)
        self.user = UserModel(
            id="user-levi-01",
            email="levi.ken@example.com",
            name="Levi Ken",
            password_hash="argon2-hash-sample",
            is_active=True
        )
        self.session.add(self.user)

        self.profile = UserProfile(
            id="profile-levi-01",
            user_id="user-levi-01",
            full_name="Levi Ken",
            email="levi.ken@example.com",
            location="Bangalore, India",
            summary="Python Backend Engineer specializing in microservices, FastAPI, and Docker.",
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
                    "degree": "Bachelor of Technology",
                    "major": "Computer Science",
                    "graduation_year": 2024
                }
            ],
            work_experience_json=[
                {
                    "company": "CloudSolutions",
                    "role": "Backend Engineering Intern",
                    "duration_months": 8
                }
            ],
            projects_json=[
                {
                    "title": "Scalable REST Gateway",
                    "description": "High-throughput API gateway built with Python, FastAPI, and Docker.",
                    "technologies": ["Python", "FastAPI", "Docker", "PostgreSQL"],
                    "github_url": "https://github.com/leviken/api-gateway"
                },
                {
                    "title": "OAuth2 Auth Microservice",
                    "description": "Centralized authentication server with JWT and OWASP compliance.",
                    "technologies": ["Python", "FastAPI", "JWT", "OAuth2"],
                    "github_url": "https://github.com/leviken/auth-service"
                }
            ]
        )
        self.session.add(self.profile)

        self.preferences = UserPreferences(
            id="pref-levi-01",
            user_id="user-levi-01",
            preferred_categories_json=["Software Engineering", "AI/ML", "Cloud", "Cybersecurity"],
            preferred_employment_types_json=["Internship", "Entry-Level", "Contract"],
            authorized_countries_json=["India", "Worldwide"],
            remote_only=True,
            auto_apply_enabled=False,
            dry_run=True,
            min_match_score=60.0,
            high_priority_threshold=80.0
        )
        self.session.add(self.preferences)
        self.session.commit()

        self.matcher = UserJobMatchingEngine(self.session)

    def tearDown(self):
        self.session.close()
        Base.metadata.drop_all(self.engine)

    # =========================================================================
    # 1. INITIAL MATCH POLICY THRESHOLDS (<60%, 60-80%, >80%)
    # =========================================================================

    def test_threshold_below_60_reject_poor_match(self):
        """Scores < 60% result in REJECT_UNDER_THRESHOLD and DO NOT APPLY policy."""
        job = JobModel(
            job_id="job-unrelated-retail",
            company="MegaRetail Store",
            role="Warehouse Operations Clerk",
            description="Manage inventory logistics, store shelf displays, customer cashiering, and shipping pallets.",
            source="official-company-careers",
            job_url="https://megaretail.com/jobs/101",
            status="VERIFIED",
            legitimacy_status="VERIFIED",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(job)
        self.session.commit()

        match = self.matcher.evaluate_user_match(user_id=self.user.id, job=job)

        self.assertLess(match.overall_match_score, 60.0)
        self.assertEqual(match.eligibility_status, "REJECT_UNDER_THRESHOLD")
        self.assertIn("DO NOT APPLY", match.reasoning)
        self.assertIn("below minimum threshold", match.reasoning)

    def test_threshold_60_to_80_eligible_for_tailoring(self):
        """Scores 60-80% qualify as ELIGIBLE_AUTO_APPLY for resume tailoring & dry-run submission."""
        job = JobModel(
            job_id="job-fullstack-dev",
            company="NextEra Software",
            role="Mid-Level Fullstack Developer",
            description=(
                "We are seeking a developer to build web services using React, Node.js, "
                "Ruby on Rails, and PostgreSQL. 3+ years experience required."
            ),
            source="official-company-careers",
            job_url="https://nextera.com/jobs/202",
            status="VERIFIED",
            legitimacy_status="VERIFIED",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(job)
        self.session.commit()

        match = self.matcher.evaluate_user_match(user_id=self.user.id, job=job)

        self.assertGreaterEqual(match.overall_match_score, 60.0)
        self.assertLessEqual(match.overall_match_score, 80.0)
        self.assertEqual(match.eligibility_status, "ELIGIBLE_AUTO_APPLY")
        self.assertIn("ELIGIBLE FOR TAILORING", match.reasoning)

    def test_threshold_above_80_high_priority_and_notification(self):
        """Scores > 80% mark HIGH_PRIORITY_REVIEW and trigger persistent Notification without auto-submit."""
        job = JobModel(
            job_id="job-perfect-backend",
            company="Distributed AI Labs",
            role="Junior Python Backend Engineer",
            description=(
                "Build scalable microservices and REST APIs using Python, FastAPI, Docker, and AWS. "
                "Collaborate on cloud infrastructure and containerized deployments. "
                "Ideal for recent Computer Science graduates."
            ),
            source="yc-workatastartup",
            job_url="https://workatastartup.com/jobs/dist-ai-1",
            status="VERIFIED",
            legitimacy_status="VERIFIED",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(job)
        self.session.commit()

        match = self.matcher.evaluate_user_match(user_id=self.user.id, job=job)

        self.assertGreater(match.overall_match_score, 80.0)
        self.assertEqual(match.eligibility_status, "HIGH_PRIORITY_REVIEW")
        self.assertIn("HIGH PRIORITY OPPORTUNITY", match.reasoning)
        self.assertIn("auto-submit disabled by default", match.reasoning)

        # Confirm high-priority notification record created in database
        notif = self.session.query(Notification).filter_by(
            user_id=self.user.id,
            notification_type="HIGH_MATCH"
        ).first()
        self.assertIsNotNone(notif)
        self.assertIn("Distributed AI Labs", notif.title)
        self.assertEqual(notif.payload_json["job_id"], "job-perfect-backend")

    # =========================================================================
    # 2. INDEPENDENT SAFETY GATES (Scores Cannot Override Gates)
    # =========================================================================

    def test_remote_hard_gate_overrides_high_technical_fit(self):
        """Even a perfect technical fit must score 0.0 and be disqualified if remote status is not 100% remote."""
        job = JobModel(
            job_id="job-perfect-tech-but-hybrid",
            company="Onsite Cloud Corp",
            role="Junior Python Backend Engineer",
            description="Build microservices using Python, FastAPI, Docker, and AWS. Must work 3 days/week in office.",
            source="official-company-careers",
            job_url="https://onsitecloud.com/jobs/1",
            status="REJECTED",
            legitimacy_status="VERIFIED",
            remote_status="HYBRID"
        )
        self.session.add(job)
        self.session.commit()

        match = self.matcher.evaluate_user_match(user_id=self.user.id, job=job)

        self.assertEqual(match.eligibility_status, "INELIGIBLE_REMOTE_GATE")
        self.assertEqual(match.overall_match_score, 0.0)
        self.assertEqual(match.technical_match_score, 0.0)
        self.assertIn("Remote Hard-Gate", match.reasoning)

    def test_verification_gate_blocks_suspicious_or_rejected_jobs(self):
        """Unverified, suspicious, or rejected listings score 0.0 and are blocked from matching."""
        job = JobModel(
            job_id="job-suspicious-scam",
            company="Crypto Wire Transfer LLC",
            role="Python Developer",
            description="Develop Python backend with FastAPI and Docker.",
            source="official-company-careers",
            job_url="https://suspicious-crypto.biz/job",
            status="REJECTED",
            legitimacy_status="SUSPICIOUS",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(job)
        self.session.commit()

        match = self.matcher.evaluate_user_match(user_id=self.user.id, job=job)

        self.assertEqual(match.eligibility_status, "INELIGIBLE_VERIFICATION_GATE")
        self.assertEqual(match.overall_match_score, 0.0)
        self.assertIn("Verification Gate", match.reasoning)
        self.assertIn("SUSPICIOUS", match.reasoning)

    def test_require_verified_flag_blocks_unverified_status(self):
        """When require_verified=True, jobs with status DISCOVERED are rejected."""
        job = JobModel(
            job_id="job-discovered-pending",
            company="New Startup",
            role="Python Engineer",
            description="Develop APIs with Python and Docker.",
            source="official-company-careers",
            job_url="https://newstartup.com/job/5",
            status="DISCOVERED",
            legitimacy_status="UNKNOWN",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(job)
        self.session.commit()

        match = self.matcher.evaluate_user_match(user_id=self.user.id, job=job, require_verified=True)

        self.assertEqual(match.eligibility_status, "INELIGIBLE_UNVERIFIED_GATE")
        self.assertEqual(match.overall_match_score, 0.0)

    def test_geographic_eligibility_gate_disqualifies_ineligible_regions(self):
        """Jobs restricted to regions where user lacks work authorization score 0.0."""
        job = JobModel(
            job_id="job-us-only-restriction",
            company="US Defense Tech",
            role="Python Backend Engineer",
            description="Build distributed systems with Python, FastAPI, and AWS.",
            source="official-company-careers",
            job_url="https://usdefensetech.com/jobs/9",
            status="VERIFIED",
            legitimacy_status="VERIFIED",
            remote_status="FULLY_REMOTE",
            geographic_restriction="US Only"
        )
        self.session.add(job)
        self.session.commit()

        match = self.matcher.evaluate_user_match(user_id=self.user.id, job=job)

        self.assertEqual(match.eligibility_status, "INELIGIBLE_GEO_GATE")
        self.assertEqual(match.overall_match_score, 0.0)
        self.assertIn("Geographic Eligibility Gate", match.reasoning)

    # =========================================================================
    # 3. MULTI-FACTOR DETERMINISTIC SCORING & ZERO-HALLUCINATION
    # =========================================================================

    def test_zero_hallucination_and_matched_vs_missing_skills(self):
        """Matched skills MUST only contain candidate ground truth; missing skills are correctly identified."""
        job = JobModel(
            job_id="job-multi-tech",
            company="Polyglot Cloud",
            role="Backend Engineer",
            description="Requires Python, FastAPI, Docker, Kubernetes, and Rust for distributed services.",
            source="official-company-careers",
            job_url="https://polyglot.io/jobs/1",
            status="VERIFIED",
            legitimacy_status="VERIFIED",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(job)
        self.session.commit()

        match = self.matcher.evaluate_user_match(user_id=self.user.id, job=job)

        # Candidate has: Python, FastAPI, Docker
        # Missing from candidate: Kubernetes, Rust
        self.assertIn("Python", match.matched_skills_json)
        self.assertIn("FastAPI", match.matched_skills_json)
        self.assertIn("Docker", match.matched_skills_json)

        self.assertNotIn("Kubernetes", match.matched_skills_json)
        self.assertNotIn("Rust", match.matched_skills_json)
        self.assertIn("Kubernetes", match.missing_skills_json)
        self.assertIn("Rust", match.missing_skills_json)

        # 3 out of 5 skills = 60.0% technical score
        self.assertAlmostEqual(match.technical_match_score, 60.0, places=1)

    def test_project_relevance_evaluation_from_portfolio(self):
        """Candidate's projects_json is evaluated against job requirements for project_match_score."""
        job = JobModel(
            job_id="job-gateway-eng",
            company="Gateway Cloud",
            role="API Gateway Engineer",
            description="Seeking an engineer to build high-performance APIs and microservices with FastAPI and Docker.",
            source="yc-workatastartup",
            job_url="https://gatewaycloud.com/jobs/12",
            status="VERIFIED",
            legitimacy_status="VERIFIED",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(job)
        self.session.commit()

        match = self.matcher.evaluate_user_match(user_id=self.user.id, job=job)

        # Levi Ken has 2 projects demonstrating FastAPI and Docker
        self.assertGreaterEqual(match.project_match_score, 85.0)
        self.assertIn("Project Relevance", match.reasoning)
        self.assertIn("demonstrate required technologies", match.reasoning)

    def test_education_match_cs_degree_alignment(self):
        """Accredited CS degree achieves high education alignment."""
        job = JobModel(
            job_id="job-cs-degree-req",
            company="DataScale Systems",
            role="Junior Software Engineer",
            description="Requires a Bachelor's degree in Computer Science or related field. Python and SQL.",
            source="official-company-careers",
            job_url="https://datascale.io/jobs/4",
            status="VERIFIED",
            legitimacy_status="VERIFIED",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(job)
        self.session.commit()

        match = self.matcher.evaluate_user_match(user_id=self.user.id, job=job)

        self.assertGreaterEqual(match.education_match_score, 90.0)
        self.assertIn("Bachelor of Technology in Computer Science", match.reasoning)

    # =========================================================================
    # 4. MISSING INFORMATION & ROBUST FALLBACK HANDLING
    # =========================================================================

    def test_missing_user_skills_handled_gracefully(self):
        """Candidate profile with empty skills scores 0% technical without throwing an exception."""
        user_empty = UserModel(
            id="user-empty-skills",
            email="empty.skills@example.com",
            name="No Skills User",
            password_hash="test",
            is_active=True
        )
        profile_empty = UserProfile(
            id="profile-empty-skills",
            user_id="user-empty-skills",
            full_name="No Skills User",
            email="empty.skills@example.com",
            skills_json={}
        )
        self.session.add_all([user_empty, profile_empty])
        self.session.commit()

        job = JobModel(
            job_id="job-req-python",
            company="PyCorp",
            role="Python Developer",
            description="Python and FastAPI developer needed.",
            source="official-company-careers",
            job_url="https://pycorp.com/jobs/1",
            status="VERIFIED",
            legitimacy_status="VERIFIED",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(job)
        self.session.commit()

        match = self.matcher.evaluate_user_match(user_id="user-empty-skills", job=job)

        self.assertEqual(match.technical_match_score, 0.0)
        self.assertEqual(len(match.matched_skills_json), 0)
        self.assertIn("Python", match.missing_skills_json)

    def test_missing_projects_and_education_handled_gracefully(self):
        """Candidate with no projects and no education receives explainable neutral baselines."""
        user_minimal = UserModel(
            id="user-minimal",
            email="minimal@example.com",
            name="Minimal Candidate",
            password_hash="test",
            is_active=True
        )
        profile_minimal = UserProfile(
            id="profile-minimal",
            user_id="user-minimal",
            full_name="Minimal Candidate",
            email="minimal@example.com",
            skills_json={"languages": ["Python"]},
            education_json=[],
            projects_json=[]
        )
        self.session.add_all([user_minimal, profile_minimal])
        self.session.commit()

        job = JobModel(
            job_id="job-general-swe",
            company="CloudTech",
            role="Junior Python Developer",
            description="Python developer for web services.",
            source="official-company-careers",
            job_url="https://cloudtech.com/jobs/7",
            status="VERIFIED",
            legitimacy_status="VERIFIED",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(job)
        self.session.commit()

        match = self.matcher.evaluate_user_match(user_id="user-minimal", job=job)

        self.assertEqual(match.education_match_score, 60.0)
        self.assertIn("No formal education records listed in profile", match.reasoning)
        self.assertIn("No portfolio projects recorded in master profile", match.reasoning)

    # =========================================================================
    # 5. EXPLAINABILITY & MULTI-USER ISOLATION
    # =========================================================================

    def test_non_hireability_disclaimer_present_in_reasoning(self):
        """Reasoning text MUST contain the explicit non-hireability disclaimer."""
        job = JobModel(
            job_id="job-disclaimer-check",
            company="Standard Corp",
            role="Junior Software Engineer",
            description="Python and Docker backend engineer.",
            source="official-company-careers",
            job_url="https://standardcorp.com/jobs/1",
            status="VERIFIED",
            legitimacy_status="VERIFIED",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(job)
        self.session.commit()

        match = self.matcher.evaluate_user_match(user_id=self.user.id, job=job)

        self.assertIn("does not represent an objective probability of hire", match.reasoning)
        self.assertIn("Dimension Breakdown", match.reasoning)

    def test_multi_user_isolation_on_identical_job(self):
        """Evaluating the same global job for two different users produces independent scores and records."""
        user_b = UserModel(
            id="user-frontend-02",
            email="frontend@example.com",
            name="Alex Frontend",
            password_hash="test",
            is_active=True
        )
        profile_b = UserProfile(
            id="profile-b",
            user_id="user-frontend-02",
            full_name="Alex Frontend",
            email="frontend@example.com",
            skills_json={"languages": ["HTML", "CSS"]}
        )
        self.session.add_all([user_b, profile_b])
        self.session.commit()

        shared_job = JobModel(
            job_id="job-shared-global",
            company="Pythonic Enterprise",
            role="Python Backend Specialist",
            description="Advanced Python, FastAPI, and Docker distributed systems.",
            source="yc-workatastartup",
            job_url="https://workatastartup.com/jobs/shared-1",
            status="VERIFIED",
            legitimacy_status="VERIFIED",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(shared_job)
        self.session.commit()

        match_levi = self.matcher.evaluate_user_match(user_id=self.user.id, job=shared_job)
        match_alex = self.matcher.evaluate_user_match(user_id="user-frontend-02", job=shared_job)

        self.assertEqual(match_levi.user_id, self.user.id)
        self.assertEqual(match_alex.user_id, "user-frontend-02")
        self.assertNotEqual(match_levi.id, match_alex.id)
        self.assertGreater(match_levi.overall_match_score, match_alex.overall_match_score)
        self.assertIn("Python", match_levi.matched_skills_json)
        self.assertNotIn("Python", match_alex.matched_skills_json)


if __name__ == "__main__":
    unittest.main()
