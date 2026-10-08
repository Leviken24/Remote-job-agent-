"""Interactive First-Run Production Setup Wizard.

Walks user through account setup, resume ingestion into private storage,
preferences configuration, subsystem health check, and live discovery.
"""

from __future__ import annotations
import sys
from pathlib import Path

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from config.settings import settings
from database.connection import get_db, init_db
from database.models import User, UserProfile, UserPreferences, Job as JobModel, UserJobMatch
from backend.security import hash_password, create_access_token
from backend.storage import storage_manager
from resume_engine.parser import parse_and_store_resume
from resume_engine.extractor import extract_structured_resume_data
from job_analyzer.discovery import DiscoveryCoordinator
from job_analyzer.user_matcher import UserJobMatchingEngine


def run_wizard():
    print("=" * 70)
    print(" REMOTE JOB SEARCH & APPLICATION AGENT - PRODUCTION SETUP WIZARD")
    print("=" * 70)
    print("\n[INFO] Initializing persistent database...")
    init_db()

    # Step 1: Account setup
    print("\n--- STEP 1: User Account Registration ---")
    email = input("Enter your email [default: leviken24@gmail.com]: ").strip() or "leviken24@gmail.com"
    name = input("Enter your full name [default: LEVI KEN]: ").strip() or "LEVI KEN"
    password = input("Enter a secure password [default: SecurePass2026!]: ").strip() or "SecurePass2026!"

    with get_db() as session:
        user = session.query(User).filter_by(email=email.lower()).first()
        if not user:
            user = User(
                email=email.lower(),
                password_hash=hash_password(password),
                name=name,
                role="user",
                is_active=True,
                is_onboarded=False
            )
            session.add(user)
            session.flush()

            profile = UserProfile(
                user_id=user.id,
                full_name=name,
                email=email.lower(),
                education_json=[],
                skills_json={},
                work_experience_json=[],
                projects_json=[]
            )
            session.add(profile)

            pref = UserPreferences(
                user_id=user.id,
                remote_only=True,
                auto_apply_enabled=False,
                dry_run=True,
                min_match_score=60.0,
                high_priority_threshold=80.0
            )
            session.add(pref)
            session.commit()
            print(f"[OK] Created new account: {user.email} (ID: {user.id})")
        else:
            print(f"[OK] Existing account found: {user.email} (ID: {user.id})")

        user_id = user.id

    # Step 2: Resume Ingestion into Private Storage
    print("\n--- STEP 2: Private Resume Ingestion ---")
    default_resume = r"C:\Users\bios\Downloads\Levi_Ken_Resume.docx"
    resume_path_str = input(f"Enter path to your resume file [default: {default_resume}]: ").strip() or default_resume
    resume_path = Path(resume_path_str)

    if resume_path.exists():
        print(f"[*] Ingesting {resume_path.name} into private storage...")
        user_orig_dir = storage_manager.get_user_original_dir(user_id)
        parsed_doc = parse_and_store_resume(resume_path, user_orig_dir)
        extracted = extract_structured_resume_data(parsed_doc.raw_text)

        with get_db() as session:
            profile = session.query(UserProfile).filter_by(user_id=user_id).first()
            if profile:
                profile.full_name = extracted.get("full_name") or name
                profile.phone = extracted.get("phone")
                profile.summary = extracted.get("summary")
                profile.education_json = extracted.get("education", [])
                profile.skills_json = extracted.get("skills", {})
                profile.work_experience_json = extracted.get("work_experience", [])
                profile.projects_json = extracted.get("projects", [])
                session.commit()

        skills_count = sum(len(v) for v in extracted.get("skills", {}).values() if isinstance(v, list))
        print(f"[OK] Ingestion complete. Identified {skills_count} technical skills.")
    else:
        print(f"[!] Warning: File {resume_path} not found. Skipping document ingestion.")

    # Step 3: Safety Configuration
    print("\n--- STEP 3: Safety & Automation Rules ---")
    print("• Remote Hard-Gate: STRICT (remote_only = TRUE)")
    print("• Auto-Application: DISABLED (auto_apply_enabled = FALSE)")
    print("• Dry-Run Mode:     ACTIVE (dry_run = TRUE)")
    print("• Match Threshold:  60% minimum, 80% high priority notification")

    # Step 4: Run Live Job Discovery
    print("\n--- STEP 4: Live Approved Source Discovery ---")
    coordinator = DiscoveryCoordinator()
    print("[*] Running discovery across Y Combinator and direct company careers...")
    report = coordinator.run_discovery(limit_per_source=5)
    print(f"[OK] Total Discovered: {report['total_discovered']} | Newly Saved: {report['newly_saved']}")

    # Step 5: Run User Matching
    print("\n--- STEP 5: Personalized Job Matching ---")
    with get_db() as session:
        matcher = UserJobMatchingEngine(session)
        jobs = session.query(JobModel).filter_by(is_test_data=False).all()
        for j in jobs:
            matcher.evaluate_user_match(user_id=user_id, job=j)

        top_matches = session.query(UserJobMatch).filter(
            UserJobMatch.user_id == user_id,
            UserJobMatch.overall_match_score >= 60.0
        ).order_by(UserJobMatch.overall_match_score.desc()).limit(5).all()

        print(f"[OK] Matched opportunities qualifying for application (≥60%): {len(top_matches)}")
        for m in top_matches:
            job = m.job
            print(f"  • [{m.overall_match_score}%] {job.company} — {job.role} (Remote: {job.remote_status})")

    # Completion
    token = create_access_token(user_id=user_id, email=email)
    print("\n" + "=" * 70)
    print(" PRODUCTION SETUP WIZARD COMPLETE")
    print(f" API Server Ready: Run 'python -m backend.main'")
    print(f" User Auth Token:  Bearer {token[:20]}...")
    print("=" * 70)


if __name__ == "__main__":
    run_wizard()
