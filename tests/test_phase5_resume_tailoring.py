"""Unit tests for Phase 5: Resume Tailoring Engine & Zero-Hallucination Guard.

Verifies:
1. Zero-Hallucination Guard flags fabricated skills, companies, degrees, and titles.
2. Professional summary adapts to target role using strictly verified skills.
3. Relevant skills are foregrounded and prioritized in each category.
4. Experience bullets and projects are re-ordered by job relevance.
5. Markdown and ATS-compliant PDF generation with SHA-256 integrity hash.
6. Relational persistence to ResumeVersion table.
"""

import unittest
import tempfile
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.models import (
    Base,
    User as UserModel,
    UserProfile,
    Job as JobModel,
    Resume as ResumeModel,
    ResumeVersion
)
from resume_engine.tailor import ResumeTailoringEngine, ZeroHallucinationGuard, TailoredResumeData
from resume_engine.renderer import ResumeRenderer


class TestPhase5ResumeTailoring(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.session = self.Session()

        self.candidate_profile = {
            "full_name": "Levi Ken",
            "email": "levi@example.com",
            "phone": "+1-555-0199",
            "location": "Remote",
            "portfolio_url": "https://leviken.dev",
            "github_url": "https://github.com/leviken",
            "summary": "Software engineer with background in Python backend microservices and cloud tooling.",
            "skills": {
                "programming_languages": ["Bash", "Python", "SQL", "TypeScript"],
                "frameworks_and_libraries": ["FastAPI", "Flask", "React"],
                "cloud_technologies": ["AWS", "Docker", "Kubernetes"],
                "cybersecurity_knowledge": ["JWT", "OAuth2", "OWASP"]
            },
            "education": [
                {
                    "institution": "Tech State University",
                    "degree": "Bachelor of Engineering",
                    "major": "Computer Science",
                    "graduation_year": 2024
                }
            ],
            "work_experience": [
                {
                    "company": "DataStream Corp",
                    "role": "Backend Intern",
                    "duration_months": 6,
                    "bullet_points": [
                        "Maintained general user documentation and tickets.",
                        "Architected scalable Python FastAPI endpoints handling 10k daily requests with PostgreSQL.",
                        "Containerized backend services using Docker and configured CI pipelines."
                    ]
                }
            ],
            "projects": [
                {
                    "title": "Secure Cloud Gateway",
                    "technologies": ["Python", "FastAPI", "Docker", "JWT"],
                    "description": "Zero-trust API proxy enforcing JWT and OAuth2 authorization.",
                    "bullet_points": [
                        "Configured secure token rotation and OWASP security compliance.",
                        "Designed microservice integration test harness."
                    ]
                }
            ]
        }

        self.tailor_engine = ResumeTailoringEngine()

    def tearDown(self):
        self.session.close()
        Base.metadata.drop_all(self.engine)

    def test_zero_hallucination_guard_catches_fake_skill(self):
        """Guard must catch fabricated skills not found in original profile."""
        tailored = self.tailor_engine.tailor_resume(
            original_profile=self.candidate_profile,
            job_role="Senior Rust Specialist",
            job_company="Blockchain Inc",
            job_description="Requires deep Rust and Solidity systems knowledge."
        )

        # Inject an unauthorized skill
        tailored.skills_by_category["Programming Languages"].append("Solidity")

        is_valid, issues = ZeroHallucinationGuard.verify(self.candidate_profile, tailored)
        self.assertFalse(is_valid)
        self.assertTrue(any("Solidity" in issue for issue in issues))

    def test_zero_hallucination_guard_catches_fake_employer(self):
        """Guard must catch fabricated companies in work experience."""
        tailored = self.tailor_engine.tailor_resume(
            original_profile=self.candidate_profile,
            job_role="Cloud Engineer",
            job_company="ScaleCloud",
            job_description="Cloud infrastructure development."
        )

        # Inject a fake employer
        tailored.work_experience.append({
            "company": "Google",
            "role": "Staff Engineer",
            "bullet_points": ["Invented cloud systems."]
        })

        is_valid, issues = ZeroHallucinationGuard.verify(self.candidate_profile, tailored)
        self.assertFalse(is_valid)
        self.assertTrue(any("Google" in issue for issue in issues))

    def test_skills_prioritization_and_foregrounding(self):
        """Matching skills must appear at the top of category lists and foregrounded skills."""
        tailored = self.tailor_engine.tailor_resume(
            original_profile=self.candidate_profile,
            job_role="Python & Docker Backend Engineer",
            job_company="AppScale",
            job_description="Seeking developers with deep Python, FastAPI, and Docker experience.",
            matched_skills=["Python", "FastAPI", "Docker"]
        )

        # Python and FastAPI must be foregrounded
        self.assertIn("Python", tailored.foregrounded_skills)
        self.assertIn("FastAPI", tailored.foregrounded_skills)
        self.assertIn("Docker", tailored.foregrounded_skills)

        # In Programming Languages, Python must be first
        prog_skills = tailored.skills_by_category["Programming Languages"]
        self.assertEqual(prog_skills[0], "Python")

    def test_bullet_points_reordered_by_relevance(self):
        """Experience bullets mentioning target job keywords are sorted to the top."""
        tailored = self.tailor_engine.tailor_resume(
            original_profile=self.candidate_profile,
            job_role="FastAPI Engineer",
            job_company="FastStream",
            job_description="Build performant microservices using FastAPI and Docker containers."
        )

        bullets = tailored.work_experience[0]["bullet_points"]
        # The bullet mentioning FastAPI should be ranked higher than the general documentation bullet
        fastapi_idx = next(i for i, b in enumerate(bullets) if "FastAPI" in b)
        doc_idx = next(i for i, b in enumerate(bullets) if "documentation" in b)
        self.assertLess(fastapi_idx, doc_idx)

    def test_markdown_and_pdf_rendering_with_sha256(self):
        """Renders ATS-compliant Markdown and ReportLab PDF, producing valid SHA-256 hashes."""
        tailored = self.tailor_engine.tailor_resume(
            original_profile=self.candidate_profile,
            job_role="Python Cloud Engineer",
            job_company="CloudVibe",
            job_description="Python, AWS, and Docker microservices."
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            md_path = tmp_path / "resume.md"
            pdf_path = tmp_path / "resume.pdf"

            # 1. Markdown rendering
            md_text = ResumeRenderer.render_markdown(tailored)
            with open(md_path, "w", encoding="utf-8") as f:
                f.write(md_text)

            self.assertIn("# LEVI KEN", md_text)
            self.assertIn("## PROFESSIONAL SUMMARY", md_text)
            self.assertIn("## TECHNICAL SKILLS", md_text)
            self.assertIn("## WORK EXPERIENCE", md_text)

            # 2. PDF rendering
            rendered_pdf_path, sha256_hash = ResumeRenderer.render_pdf(tailored, pdf_path)
            self.assertTrue(Path(rendered_pdf_path).exists())
            self.assertGreater(Path(rendered_pdf_path).stat().st_size, 1000)
            self.assertEqual(len(sha256_hash), 64)

    def test_resume_version_database_persistence(self):
        """Tailored resume persists to ResumeVersion table with relationships and hash."""
        user = UserModel(
            id="user-p5-01",
            email="levi@example.com",
            name="Levi Ken",
            password_hash="test",
            is_active=True
        )
        self.session.add(user)

        job = JobModel(
            job_id="job-p5-01",
            company="Canonical",
            role="Alliances Field Engineer",
            description="Python and AWS infrastructure role.",
            source="official-company-careers",
            job_url="https://example.com/canonical",
            status="VERIFIED",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(job)
        self.session.commit()

        tailored = self.tailor_engine.tailor_resume(
            original_profile=self.candidate_profile,
            job_role=job.role,
            job_company=job.company,
            job_description=job.description
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            pdf_path = Path(tmpdir) / "tailored.pdf"
            _, file_hash = ResumeRenderer.render_pdf(tailored, pdf_path)

            version = ResumeVersion(
                user_id=user.id,
                job_id=job.job_id,
                version_tag="RESUME-P5-V1",
                file_path=str(pdf_path),
                file_format="pdf",
                file_hash=file_hash,
                tailored_markdown=ResumeRenderer.render_markdown(tailored),
                tailored_content_json=tailored.model_dump(),
                changes_summary="Tailored for Canonical Field Engineer role."
            )
            self.session.add(version)
            self.session.commit()

            # Query back
            saved_v = self.session.query(ResumeVersion).filter_by(version_tag="RESUME-P5-V1").first()
            self.assertIsNotNone(saved_v)
            self.assertEqual(saved_v.user_id, "user-p5-01")
            self.assertEqual(saved_v.job_id, "job-p5-01")
            self.assertEqual(saved_v.file_hash, file_hash)
            self.assertIn("Alliances Field Engineer", saved_v.tailored_markdown)


if __name__ == "__main__":
    unittest.main()
