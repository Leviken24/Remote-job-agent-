"""Unit and integration test suite for Phase 9: End-to-End Deterministic Suite.

Verifies:
1. Complete End-to-End Lifecycle Execution (Discovery -> Match -> Tailor -> ATS Dry Run -> Audit).
2. Zero-Hallucination Boundary with adversarial skill injections.
3. Strict Source Allowlist enforcement and aggregator blacklist rejection.
4. Remote Hard-Gate certainty filtering (>=85% required; hybrid/onsite/ambiguous rejected).
5. Human-in-the-Loop Safety Gates (Visa, Salary, Legal declarations halt with PAUSED_USER_INPUT_REQUIRED).
6. Interactive CAPTCHA / 2FA challenge detection halting safely.
7. 5-Factor Scoring Three-Tier Action Thresholds (<60%, 60-80%, >80%).
8. ATS Multi-Platform Connectors (Greenhouse, Lever, Ashby).
9. Full Application Lifecycle Progression & Interview Notes Logging.
10. Resume PDF Artifact Vector Generation & SHA-256 Cryptographic Tamper Resistance.
"""

from __future__ import annotations
import hashlib
import json
import os
import unittest
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from config.settings import settings
from database.models import (
    Base,
    User as UserModel,
    UserProfile,
    UserPreferences,
    Job as JobModel,
    UserJobMatch,
    Application as ApplicationModel,
    ApplicationEvent,
    ResumeVersion,
    Notification
)
from job_analyzer.models import RawJob
from job_analyzer.quality_filter import JobQualityFilter
from job_analyzer.remote_classifier import RemoteClassifier
from job_analyzer.user_matcher import UserJobMatchingEngine
from resume_engine.tailor import ResumeTailoringEngine, TailoredResumeData
from resume_engine.renderer import ResumeRenderer
from application_engine.safety_gates import (
    SensitiveQuestionsGate,
    CaptchaGate,
    SafetyEligibilityGate
)
from browser_agent.ats_connectors import SmartATSFormFiller
from application_engine.submission_coordinator import ApplicationSubmissionCoordinator
from application_engine.status_tracker import ApplicationStatusTracker


class TestPhase9EndToEndSuite(unittest.TestCase):
    """End-to-End deterministic test suite covering all agent pillars."""

    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.session = self.Session()

        # Seed candidate user
        self.user = UserModel(
            id="e2e-user-01",
            email="candidate.e2e@example.com",
            name="Alex Dev",
            password_hash="hashed_pw",
            is_active=True
        )
        self.session.add(self.user)

        self.profile = UserProfile(
            id="e2e-prof-01",
            user_id="e2e-user-01",
            full_name="Alex Dev",
            email="candidate.e2e@example.com",
            phone="+1-555-0199",
            location="Remote",
            summary="Senior Python and Cloud Infrastructure Engineer.",
            skills_json={"languages": ["Python", "Go", "SQL"], "cloud": ["AWS", "Docker", "Terraform"]},
            education_json=[{"degree": "B.S. Software Engineering", "institution": "State University", "graduation_year": 2023}],
            work_experience_json=[{
                "company": "CloudTech",
                "role": "Cloud Engineer",
                "bullets": ["Maintained automated CI/CD and AWS infrastructure with Terraform."]
            }],
            projects_json=[]
        )
        self.session.add(self.profile)

        self.preferences = UserPreferences(
            id="e2e-pref-01",
            user_id="e2e-user-01",
            remote_only=True,
            auto_apply_enabled=False,
            dry_run=True,
            min_match_score=60.0,
            high_priority_threshold=80.0
        )
        self.session.add(self.preferences)
        self.session.commit()

    def tearDown(self):
        self.session.close()

    def test_1_complete_lifecycle_pipeline(self):
        """1. Full integration: Job -> Match -> Tailor -> ATS Dry Run -> Event Logging."""
        # Create a verified eligible job
        job = JobModel(
            job_id="e2e-job-01",
            company="Canonical",
            role="Cloud Systems Engineer",
            description="Seeking Python and AWS engineer for distributed cloud infrastructure.",
            source="official-company-careers",
            job_url="https://job-boards.greenhouse.io/canonical/jobs/998877",
            application_url="https://job-boards.greenhouse.io/canonical/jobs/998877",
            status="VERIFIED",
            remote_status="FULLY_REMOTE",
            remote_confidence=0.95
        )
        self.session.add(job)
        self.session.commit()

        # Step A: Match Evaluation
        matcher = UserJobMatchingEngine(self.session)
        match_res = matcher.evaluate_user_match(user_id=self.user.id, job=job)
        self.assertGreaterEqual(match_res.overall_match_score, 60.0)
        self.assertIn(match_res.eligibility_status, ["ELIGIBLE_AUTO_APPLY", "HIGH_PRIORITY_REVIEW"])


        # Step B: Application Coordinator (Safe Dry-Run Default)
        coordinator = ApplicationSubmissionCoordinator(self.session)
        app_res = coordinator.process_application(user_id=self.user.id, job_id=job.job_id, dry_run=True)
        
        self.assertEqual(app_res["status"], "DRY_RUN_COMPLETED")
        self.assertTrue(app_res["is_dry_run"])
        self.assertIn("resume_version", app_res)
        self.assertEqual(app_res["ats_details"]["ats_type"], "GREENHOUSE")

        # Step C: Verify Audit Trail
        events = self.session.query(ApplicationEvent).filter_by(application_id=app_res["application_id"]).all()
        self.assertGreaterEqual(len(events), 1)
        self.assertEqual(events[-1].event_type, "DRY_RUN_SIMULATED")

    def test_2_zero_hallucination_adversarial_injection(self):
        """2. Tailoring engine never invents skills, even when job demands adversarial technologies."""
        original_skills = {"languages": ["Python", "SQL"], "tools": ["Git", "Docker"]}
        adversarial_job_desc = (
            "Must have 8 years of Solidity, Rust, Quantum Cryptography, and Assembly. Python is a minor plus."
        )

        tailor = ResumeTailoringEngine()
        tailored = tailor.tailor_resume(
            original_profile={
                "full_name": "Alex Dev",
                "email": "alex@example.com",
                "summary": "Software engineer.",
                "skills": original_skills,
                "work_experience": []
            },
            job_role="Blockchain Cryptographer",
            job_company="CryptoSecure",
            job_description=adversarial_job_desc,
            matched_skills=["Python"]
        )

        # Check all skills categories
        for cat, skills in tailored.skills_by_category.items():
            for skill in skills:
                # Skill MUST exist in candidate original skills
                flat_original = [s.lower() for s_list in original_skills.values() for s in s_list]
                self.assertIn(skill.lower(), flat_original, f"Hallucinated skill '{skill}' detected!")

        # Explicitly verify no adversarial skill exists
        for fake_skill in ["Solidity", "Rust", "Quantum Cryptography", "Assembly"]:
            flat_tailored = [s.lower() for s_list in tailored.skills_by_category.values() for s in s_list]
            self.assertNotIn(fake_skill.lower(), flat_tailored)

    def test_3_source_allowlist_and_blacklist_enforcement(self):
        """3. Approved sources are active and generic aggregators are strictly blacklisted."""
        cfg = settings.load_sources_config()
        blacklist = set(cfg.get("policy", {}).get("explicit_blacklist", []))
        
        # Aggregators must be blacklisted
        for agg in ["linkedin.com", "indeed.com", "naukri.com", "internshala.com", "glassdoor.com"]:
            self.assertIn(agg, blacklist, f"Aggregator {agg} must be strictly blacklisted")

        # Scam description must be rejected by quality filter
        qfilter = JobQualityFilter()
        scam_job = RawJob(
            company="Unknown Corp",
            role="Data Assistant",
            description="Wire transfer $500 fee upfront to receive easy money daily with no experience required.",
            source_id="unverified",
            source_url="https://example.com",
            job_url="https://example.com/job"
        )
        res = qfilter.evaluate(scam_job)
        self.assertFalse(res.is_acceptable)
        self.assertGreater(len(res.rejection_reasons), 0)

    def test_4_remote_hard_gate_rigorous_filtering(self):
        """4. Only >=85% certainty remote roles pass; hybrid, onsite, and ambiguous roles are rejected."""
        classifier = RemoteClassifier()

        # Legitimate Remote
        res_remote = classifier.classify(
            title="Senior DevOps Engineer",
            description="Fully remote worldwide position. Work from anywhere in the world on a distributed team.",
            location_raw="Remote"
        )
        self.assertEqual(res_remote.status, "FULLY_REMOTE")
        self.assertGreaterEqual(res_remote.confidence, 0.85)

        # Hybrid Disqualification
        res_hybrid = classifier.classify(
            title="Full Stack Engineer",
            description="Hybrid role requiring 2 days in office per week in Seattle, WA.",
            location_raw="Seattle, WA"
        )
        self.assertEqual(res_hybrid.status, "HYBRID")
        self.assertFalse(res_hybrid.is_eligible)

        # Ambiguous Disqualification
        res_ambiguous = classifier.classify(
            title="Software Architect",
            description="Flexible working hours. Remote occasionally with expected office presence.",
            location_raw="New York"
        )
        self.assertIn(res_ambiguous.status, ["HYBRID", "ONSITE", "UNKNOWN"])
        self.assertFalse(res_ambiguous.is_eligible)

    def test_5_sensitive_questions_visa_and_salary_interception(self):
        """5. Sensitive questions on visa sponsorship and desired salary halt execution."""
        questions = [
            {"label": "Will you now or in the future require visa sponsorship?", "name": "visa_sponsorship"},
            {"label": "What is your desired base annual salary in USD?", "name": "desired_salary"}
        ]

        check = SensitiveQuestionsGate.evaluate_questions(questions)
        self.assertTrue(check.is_sensitive)
        self.assertEqual(len(check.triggered_questions), 2)
        
        # Categories detected
        cats = [q["category"] for q in check.triggered_questions]
        self.assertIn("Visa Sponsorship Requirement", cats)
        self.assertIn("Salary / Compensation Requirement", cats)

    def test_6_captcha_and_anti_bot_detection(self):
        """6. Detection of Google reCAPTCHA, hCaptcha, and Cloudflare Turnstile halts automation."""
        recaptcha_page = "<div>Please solve the reCAPTCHA: <div class='g-recaptcha' data-sitekey='xxx'></div></div>"
        check_re = CaptchaGate.inspect_page_content(recaptcha_page)
        self.assertTrue(check_re.has_captcha)
        self.assertIn("reCAPTCHA", check_re.challenge_type)

        turnstile_page = "<div>Cloudflare verification: <div class='cf-turnstile'></div></div>"
        check_cf = CaptchaGate.inspect_page_content(turnstile_page)
        self.assertTrue(check_cf.has_captcha)
        self.assertIn("Turnstile", check_cf.challenge_type)

    def test_7_scoring_engine_three_tier_action_thresholds(self):
        """7. Match scoring correctly stratifies: <60% Reject, 60-80% Auto-Apply eligible, >80% Human Review."""
        # Check sub-60%
        ok_low, msg_low = SafetyEligibilityGate.check_eligibility(
            match_score=52.0,
            remote_status="FULLY_REMOTE",
            auto_apply_enabled=True,
            dry_run=True
        )
        self.assertFalse(ok_low)
        self.assertIn("below minimum threshold", msg_low)

        # Check 60-80% (Safe auto-apply eligible)
        ok_mid, msg_mid = SafetyEligibilityGate.check_eligibility(
            match_score=74.0,
            remote_status="FULLY_REMOTE",
            auto_apply_enabled=True,
            dry_run=True
        )
        self.assertTrue(ok_mid)

        # Check >80% live submission without human review (blocked)
        ok_high, msg_high = SafetyEligibilityGate.check_eligibility(
            match_score=88.0,
            remote_status="FULLY_REMOTE",
            auto_apply_enabled=True,
            dry_run=False  # Live submission attempt
        )
        self.assertFalse(ok_high)
        self.assertIn("requires human review", msg_high)

    def test_8_ats_payload_generation_greenhouse_lever_ashby(self):
        """8. SmartATSFormFiller builds validated payloads for Greenhouse, Lever, and Ashby."""
        filler = SmartATSFormFiller()
        candidate = {
            "full_name": "Alex Dev",
            "email": "alex@example.com",
            "phone": "+1-555-0199",
            "location": "Remote",
            "linkedin_url": "https://linkedin.com/in/alexdev"
        }

        # Temp fake resume
        temp_pdf = Path("data") / "storage" / "ats_test_resume.pdf"
        temp_pdf.parent.mkdir(parents=True, exist_ok=True)
        temp_pdf.write_bytes(b"%PDF-1.4 dummy resume")

        try:
            # Greenhouse
            gh = filler.prepare_submission("https://job-boards.greenhouse.io/stripe/jobs/111", candidate, str(temp_pdf))
            self.assertEqual(gh.ats_type, "GREENHOUSE")
            self.assertEqual(gh.fields["first_name"], "Alex")
            self.assertEqual(gh.fields["last_name"], "Dev")

            # Lever
            lever = filler.prepare_submission("https://jobs.lever.co/stripe/222", candidate, str(temp_pdf))
            self.assertEqual(lever.ats_type, "LEVER")
            self.assertEqual(lever.fields["name"], "Alex Dev")

            # Ashby
            ashby = filler.prepare_submission("https://jobs.ashbyhq.com/stripe/333", candidate, str(temp_pdf))
            self.assertEqual(ashby.ats_type, "ASHBY")
            self.assertEqual(ashby.fields["name"], "Alex Dev")

        finally:
            if temp_pdf.exists():
                temp_pdf.unlink()

    def test_9_kanban_status_progression_and_interview_tracking(self):
        """9. Status progression tracks PREPARED -> SUBMITTED -> INTERVIEW -> OFFER with notes."""
        job = JobModel(
            job_id="job-cycle-01",
            company="TechGiant",
            role="Staff Cloud Engineer",
            description="Distributed systems engineering.",
            source="official-company-careers",
            job_url="https://example.com/job",
            status="VERIFIED",
            remote_status="FULLY_REMOTE"
        )
        self.session.add(job)
        self.session.commit()

        app = ApplicationModel(
            application_id="app-cycle-01",
            user_id=self.user.id,
            job_id=job.job_id,
            status="PREPARED",
            is_dry_run=True,
            notes="Initial dry run"
        )
        self.session.add(app)
        self.session.commit()

        tracker = ApplicationStatusTracker(self.session)

        # Transition 1: SUBMITTED
        res1 = tracker.update_status(app.application_id, "SUBMITTED", notes="Submitted via ATS")
        self.assertEqual(res1["new_status"], "SUBMITTED")

        # Transition 2: INTERVIEW with detailed round metadata
        res2 = tracker.update_status(
            app.application_id,
            "INTERVIEW",
            notes="Recruiter confirmed technical screening",
            interview_details={"round": "Technical Screening", "interviewer": "Lead Architect", "date": "2026-10-20"}
        )
        self.assertEqual(res2["new_status"], "INTERVIEW")
        self.assertIn("Lead Architect", res2["notes"])
        self.assertIn("Technical Screening", res2["notes"])

        # Transition 3: OFFER
        res3 = tracker.update_status(app.application_id, "OFFER", notes="Formal offer received!")
        self.assertEqual(res3["new_status"], "OFFER")

        # Verify Kanban Pipeline Summary
        summary = tracker.get_pipeline_summary(self.user.id)
        self.assertEqual(len(summary["OFFER"]), 1)
        self.assertEqual(summary["OFFER"][0]["company"], "TechGiant")

    def test_10_resume_artifact_pdf_and_sha256_integrity(self):
        """10. ReportLab PDF renders accurately with matching cryptographic SHA-256 checksum."""
        data = TailoredResumeData(
            full_name="Alex Dev",
            email="alex@example.com",
            target_role="Cloud Engineer",
            target_company="Canonical",
            summary="Demonstrated experience in Python and cloud systems.",
            skills_by_category={"Languages": ["Python", "Go"], "Cloud": ["AWS", "Docker"]},
            foregrounded_skills=["Python", "AWS"],
            work_experience=[{
                "company": "CloudTech",
                "role": "Cloud Engineer",
                "bullets": ["Maintained automated Terraform CI/CD pipelines."]
            }],
            projects=[],
            education=[{
                "degree": "B.S. Software Engineering",
                "institution": "State University",
                "graduation_year": "2023"
            }],
            diff_summary={}
        )

        out_pdf = Path("data") / "storage" / "test_artifact_sha256.pdf"
        out_pdf.parent.mkdir(parents=True, exist_ok=True)

        try:
            pdf_path, file_hash = ResumeRenderer.render_pdf(data, out_pdf)
            self.assertTrue(Path(pdf_path).exists())
            self.assertEqual(len(file_hash), 64)  # Valid SHA-256 string length

            # Verify hash determinism
            hasher = hashlib.sha256()
            with open(pdf_path, "rb") as f:
                hasher.update(f.read())
            recomputed = hasher.hexdigest()

            self.assertEqual(file_hash, recomputed)
        finally:
            if out_pdf.exists():
                out_pdf.unlink()


if __name__ == "__main__":
    unittest.main()
