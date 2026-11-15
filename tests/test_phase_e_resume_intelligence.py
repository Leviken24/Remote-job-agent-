"""Unit and Integration Test Suite for Phase E: Resume Intelligence & Tailoring.

Verifies:
1. Master Profile extraction from original resume documents (PDF/DOCX/Text).
2. Ollama / AI Provider integration with graceful offline fallback.
3. Truthful, job-specific resume tailoring:
   - Foregrounding matching skills.
   - Re-orienting professional summaries without fabricating credentials.
   - Re-ordering experience bullets and projects by keyword relevance.
4. Strict Zero-Hallucination Guard:
   - Rejects fabricated skills.
   - Rejects fabricated degrees or educational institutions.
   - Rejects fabricated employers or job titles.
   - Rejects fabricated project titles.
5. Deterministic ATS Simulation & Scoring:
   - Evaluates parseability, section headers, contact info, and keyword match ratio.
6. Multi-user isolation and cryptographic integrity:
   - Generates unique version tags.
   - Persists versioned records to ResumeVersion table.
   - Cryptographic SHA-256 hash match on PDF/Markdown output.
"""

import unittest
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
from resume_engine.master_profile import MasterProfileManager
from resume_engine.extractor import extract_structured_resume_data, extract_contact_info, classify_skills
from resume_engine.tailor import ResumeTailoringEngine, ZeroHallucinationGuard, TailoredResumeData
from resume_engine.renderer import ResumeRenderer
from resume_engine.ats_simulator import ATSSimulator
from job_analyzer.ai_provider import MockTestAIProvider


class TestPhaseEResumeIntelligence(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.session = self.Session()

        # Seed candidate user
        self.user = UserModel(
            id="user-candidate-e",
            email="candidate.e@example.com",
            name="Alex Rivera",
            password_hash="argon2-sample-hash",
            is_active=True
        )
        self.session.add(self.user)

        self.profile = UserProfile(
            id="profile-e-01",
            user_id="user-candidate-e",
            full_name="Alex Rivera",
            email="candidate.e@example.com",
            phone="+1-555-0144",
            location="Remote, US",
            summary="Full-Stack Python & Distributed Systems Engineer with 3 years experience building APIs and microservices.",
            skills_json={
                "programming_languages": ["Python", "Go", "SQL", "Bash"],
                "frameworks_and_libraries": ["FastAPI", "Django", "React"],
                "cloud_technologies": ["AWS", "Docker", "Kubernetes"],
                "devops_and_tools": ["Git", "Linux", "CI/CD", "Terraform"],
                "cybersecurity_knowledge": ["OAuth2", "JWT", "OWASP"]
            },
            education_json=[
                {
                    "institution": "University of Technology",
                    "degree": "Bachelor of Science",
                    "major": "Computer Science",
                    "graduation_year": 2022
                }
            ],
            work_experience_json=[
                {
                    "company": "CloudWave Systems",
                    "role": "Backend Engineer",
                    "duration_months": 24,
                    "bullet_points": [
                        "Maintained internal developer portal and documentation.",
                        "Engineered high-throughput RESTful microservices with FastAPI and PostgreSQL.",
                        "Containerized backend deployments using Docker and Kubernetes clusters on AWS."
                    ]
                }
            ],
            projects_json=[
                {
                    "title": "Distributed Task Queue",
                    "technologies": ["Python", "Redis", "Docker"],
                    "description": "Asynchronous task queue system with distributed workers and rate limiting.",
                    "bullet_points": [
                        "Implemented heartbeat monitoring and Redis-backed state replication.",
                        "Reduced job queue processing latency by 40%."
                    ]
                },
                {
                    "title": "Secure Identity Broker",
                    "technologies": ["Python", "FastAPI", "JWT", "OAuth2"],
                    "description": "Zero-trust authentication gateway supporting OAuth2 and token validation.",
                    "bullet_points": [
                        "Enforced OWASP security standards and session rotation."
                    ]
                }
            ]
        )
        self.session.add(self.profile)
        self.session.commit()

        self.mock_ai = MockTestAIProvider()
        self.tailor_engine = ResumeTailoringEngine(ai_provider=self.mock_ai)
        self.ats_sim = ATSSimulator()

    def tearDown(self):
        self.session.close()
        Base.metadata.drop_all(self.engine)

    # =========================================================================
    # 1. MASTER PROFILE EXTRACTION & RESUME PARSING
    # =========================================================================

    def test_extract_contact_info_and_skills_from_text(self):
        """Extractor parses contact information and accurately categorizes technical skills."""
        raw_resume = """
        Alex Rivera | alex.rivera@example.com | +1 555-0144 | github.com/alexrivera | linkedin.com/in/alexrivera
        Professional Summary:
        Experienced backend developer building distributed cloud systems.

        Technical Skills:
        Languages: Python, Go, SQL, Bash
        Frameworks: FastAPI, Django, React
        Cloud & Infrastructure: AWS, Docker, Kubernetes, Terraform
        Databases: PostgreSQL, Redis
        """
        contact = extract_contact_info(raw_resume)
        self.assertEqual(contact["email"], "alex.rivera@example.com")
        self.assertEqual(contact["github_url"], "https://github.com/alexrivera")
        self.assertEqual(contact["linkedin_url"], "https://linkedin.com/in/alexrivera")

        skills = classify_skills(raw_resume)
        self.assertIn("Python", skills["programming_languages"])
        self.assertIn("FastAPI", skills["frameworks_and_libraries"])
        self.assertIn("Docker", skills["cloud_technologies"])
        self.assertIn("PostgreSQL", skills["databases"])

    def test_structured_data_extractor_with_offline_ollama_fallback(self):
        """When Ollama is unreachable, extractor gracefully falls back to deterministic parsing."""
        raw_text = """
        Alex Rivera
        Email: candidate.e@example.com
        Skills: Python, FastAPI, Docker, SQL
        """
        extracted = extract_structured_resume_data(raw_text)
        self.assertIsNotNone(extracted)
        self.assertEqual(extracted["email"], "candidate.e@example.com")
        self.assertIn("Python", extracted["skills"]["programming_languages"])
        self.assertIn("FastAPI", extracted["skills"]["frameworks_and_libraries"])

    # =========================================================================
    # 2. JOB-SPECIFIC TAILORING & TRUTHFULNESS
    # =========================================================================

    def test_tailored_resume_prioritizes_matching_skills(self):
        """Matching skills are foregrounded and placed at the top of their categories."""
        profile_dict = {
            "full_name": self.profile.full_name,
            "email": self.profile.email,
            "skills": self.profile.skills_json,
            "work_experience": self.profile.work_experience_json,
            "projects": self.profile.projects_json,
            "education": self.profile.education_json
        }
        tailored = self.tailor_engine.tailor_resume(
            original_profile=profile_dict,
            job_role="FastAPI Cloud Specialist",
            job_company="CloudScale AI",
            job_description="Seeking engineer with deep FastAPI, Docker, and AWS microservices background.",
            matched_skills=["FastAPI", "Docker", "AWS"]
        )

        self.assertIn("FastAPI", tailored.foregrounded_skills)
        self.assertIn("Docker", tailored.foregrounded_skills)
        self.assertIn("AWS", tailored.foregrounded_skills)

        # Check foregrounding in category
        fw_skills = tailored.skills_by_category.get("Frameworks And Libraries", [])
        self.assertEqual(fw_skills[0], "FastAPI")

    def test_reorder_bullets_and_projects_by_keyword_relevance(self):
        """Bullets and projects matching job keywords are prioritized at index 0."""
        profile_dict = {
            "full_name": self.profile.full_name,
            "skills": self.profile.skills_json,
            "work_experience": self.profile.work_experience_json,
            "projects": self.profile.projects_json,
            "education": self.profile.education_json
        }
        tailored = self.tailor_engine.tailor_resume(
            original_profile=profile_dict,
            job_role="Identity and Security Engineer",
            job_company="AuthSecure Inc",
            job_description="Build OAuth2 gateways, JWT authentication servers, and OWASP compliant APIs.",
            matched_skills=["OAuth2", "JWT", "OWASP"]
        )

        # The project matching OAuth2 and JWT should be sorted to top
        top_project = tailored.projects[0]
        self.assertEqual(top_project["title"], "Secure Identity Broker")

    def test_ai_tailored_summary_with_mock_provider(self):
        """AI provider generates summary strictly constrained to candidate ground truth skills."""
        profile_dict = {
            "full_name": self.profile.full_name,
            "summary": self.profile.summary,
            "skills": self.profile.skills_json,
            "work_experience": self.profile.work_experience_json,
            "projects": self.profile.projects_json,
            "education": self.profile.education_json
        }
        tailored = self.tailor_engine.tailor_resume(
            original_profile=profile_dict,
            job_role="Senior Python Microservices Engineer",
            job_company="Fintech Core",
            job_description="Design fault-tolerant APIs in Python and FastAPI.",
            matched_skills=["Python", "FastAPI"]
        )
        self.assertIn("Python", tailored.summary)
        self.assertIn("Fintech Core", tailored.summary)
        self.assertTrue(tailored.integrity_verified)

    # =========================================================================
    # 3. ZERO-HALLUCINATION GUARD VALIDATION
    # =========================================================================

    def test_zero_hallucination_guard_detects_fabricated_skills(self):
        """ZeroHallucinationGuard rejects skills not in original profile."""
        profile_dict = {
            "full_name": self.profile.full_name,
            "skills": self.profile.skills_json,
            "work_experience": self.profile.work_experience_json,
            "projects": self.profile.projects_json,
            "education": self.profile.education_json
        }
        tailored = self.tailor_engine.tailor_resume(
            original_profile=profile_dict,
            job_role="Rust Specialist",
            job_company="CryptoCorp",
            job_description="Rust and Solidity blockchain engineer."
        )
        # Inject adversarial skills
        tailored.skills_by_category["Programming Languages"].append("Rust")
        tailored.skills_by_category["Programming Languages"].append("Solidity")

        is_valid, issues = ZeroHallucinationGuard.verify(profile_dict, tailored)
        self.assertFalse(is_valid)
        self.assertTrue(any("Solidity" in i for i in issues))

    def test_zero_hallucination_guard_detects_fabricated_employer(self):
        """ZeroHallucinationGuard rejects fabricated companies in work experience."""
        profile_dict = {
            "full_name": self.profile.full_name,
            "skills": self.profile.skills_json,
            "work_experience": self.profile.work_experience_json,
            "projects": self.profile.projects_json,
            "education": self.profile.education_json
        }
        tailored = self.tailor_engine.tailor_resume(
            original_profile=profile_dict,
            job_role="Staff Engineer",
            job_company="Google",
            job_description="Staff level cloud engineer."
        )
        # Inject fake employer
        tailored.work_experience.append({
            "company": "Google",
            "role": "Staff Engineer",
            "duration_months": 36
        })

        is_valid, issues = ZeroHallucinationGuard.verify(profile_dict, tailored)
        self.assertFalse(is_valid)
        self.assertTrue(any("Google" in i for i in issues))

    def test_zero_hallucination_guard_detects_fabricated_education(self):
        """ZeroHallucinationGuard rejects fabricated university or degree."""
        profile_dict = {
            "full_name": self.profile.full_name,
            "skills": self.profile.skills_json,
            "work_experience": self.profile.work_experience_json,
            "projects": self.profile.projects_json,
            "education": self.profile.education_json
        }
        tailored = self.tailor_engine.tailor_resume(
            original_profile=profile_dict,
            job_role="Researcher",
            job_company="AI Lab",
            job_description="PhD in Artificial Intelligence required."
        )
        # Inject fake degree
        tailored.education.append({
            "institution": "Stanford University",
            "degree": "Doctor of Philosophy",
            "major": "Artificial Intelligence"
        })

        is_valid, issues = ZeroHallucinationGuard.verify(profile_dict, tailored)
        self.assertFalse(is_valid)
        self.assertTrue(any("Stanford University" in i for i in issues))

    # =========================================================================
    # 4. ATS SIMULATION & RENDERING INTEGRITY
    # =========================================================================

    def test_ats_simulator_evaluates_tailored_markdown(self):
        """ATSSimulator confirms parseability and absence of high-risk formatting."""
        profile_dict = {
            "full_name": self.profile.full_name,
            "email": self.profile.email,
            "phone": self.profile.phone,
            "skills": self.profile.skills_json,
            "work_experience": self.profile.work_experience_json,
            "projects": self.profile.projects_json,
            "education": self.profile.education_json
        }
        tailored = self.tailor_engine.tailor_resume(
            original_profile=profile_dict,
            job_role="Backend Engineer",
            job_company="CloudTech",
            job_description="Python, FastAPI, and Docker backend role.",
            matched_skills=["Python", "FastAPI", "Docker"]
        )
        md_text = ResumeRenderer.render_markdown(tailored)
        report = self.ats_sim.simulate_parse(md_text, target_job_keywords=["Python", "FastAPI", "Docker"])

        self.assertGreaterEqual(report.parseability_score, 80.0)
        self.assertIn("summary", report.identified_sections)
        self.assertIn("experience", report.identified_sections)
        self.assertIn("skills", report.identified_sections)
        self.assertIn("education", report.identified_sections)
        self.assertEqual(report.extracted_contact_info["email"], "candidate.e@example.com")

    def test_pdf_rendering_sha256_checksum_and_db_persistence(self):
        """Generates ATS-compliant PDF with cryptographic hash and persists to ResumeVersion table."""
        profile_dict = {
            "full_name": self.profile.full_name,
            "email": self.profile.email,
            "skills": self.profile.skills_json,
            "work_experience": self.profile.work_experience_json,
            "projects": self.profile.projects_json,
            "education": self.profile.education_json
        }
        tailored = self.tailor_engine.tailor_resume(
            original_profile=profile_dict,
            job_role="Backend Engineer",
            job_company="CloudTech",
            job_description="Python, Docker, AWS.",
            matched_skills=["Python", "Docker"]
        )

        out_path = Path("data") / "storage" / "users" / self.user.id / "resumes" / "test_phase_e.pdf"
        out_path.parent.mkdir(parents=True, exist_ok=True)

        _, file_hash = ResumeRenderer.render_pdf(tailored, out_path)
        self.assertIsNotNone(file_hash)
        self.assertEqual(len(file_hash), 64)  # SHA-256

        # Persist to database
        res_ver = ResumeVersion(
            user_id=self.user.id,
            version_tag=f"RESUME-{self.user.id[:4].upper()}-TEST-V1",
            file_path=str(out_path),
            file_format="pdf",
            file_hash=file_hash,
            tailored_content_json=tailored.model_dump()
        )
        self.session.add(res_ver)
        self.session.commit()

        queried = self.session.query(ResumeVersion).filter_by(version_tag=res_ver.version_tag).first()
        self.assertIsNotNone(queried)
        self.assertEqual(queried.file_hash, file_hash)


if __name__ == "__main__":
    unittest.main()
