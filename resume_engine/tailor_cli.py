"""CLI runner for Phase 5: Resume Tailoring Engine.

Tailors candidate resume for a verified job in the database, generates ATS-compliant
Markdown and PDF documents, computes SHA-256 integrity hashes, and creates
versioned ResumeVersion records.
"""

from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

# Ensure project root in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from database.connection import get_db, init_db
from database.models import (
    User as UserModel,
    UserProfile,
    Job as JobModel,
    UserJobMatch,
    Resume as ResumeModel,
    ResumeVersion
)
from resume_engine.tailor import ResumeTailoringEngine
from resume_engine.renderer import ResumeRenderer


def main():
    parser = argparse.ArgumentParser(description="Tailor resume for a target job")
    parser.add_argument("--job-id", required=True, help="Target Job ID")
    parser.add_argument("--user-id", help="Target User ID (defaults to primary user)")
    parser.add_argument("--output-dir", help="Directory to save generated artifacts")
    args = parser.parse_args()

    init_db()

    with get_db() as session:
        # 1. Fetch user
        if args.user_id:
            user = session.query(UserModel).filter_by(id=args.user_id).first()
        else:
            user = session.query(UserModel).first()

        if not user:
            print("Error: No user found.")
            sys.exit(1)

        # 2. Fetch job
        job = session.query(JobModel).filter_by(job_id=args.job_id).first()
        if not job:
            print(f"Error: Job {args.job_id} not found.")
            sys.exit(1)

        # 3. Fetch user profile and existing matches
        profile = session.query(UserProfile).filter_by(user_id=user.id).first()
        if not profile:
            print(f"Error: User {user.name} has no profile. Ingest a resume first.")
            sys.exit(1)

        match = session.query(UserJobMatch).filter_by(user_id=user.id, job_id=job.job_id).first()
        matched_skills = match.matched_skills_json if match else None

        print(f"\n=== Tailoring Resume for {user.name} ===")
        print(f"Target Role:    {job.role}")
        print(f"Target Company: {job.company}")
        print(f"Job Status:     {job.status} (Remote: {job.remote_status})")

        # 4. Run tailoring engine
        tailor_engine = ResumeTailoringEngine()
        profile_dict = {
            "full_name": profile.full_name or user.name,
            "email": profile.email or user.email,
            "phone": profile.phone,
            "location": profile.location,
            "summary": profile.summary,
            "skills": profile.skills_json,
            "work_experience": profile.work_experience_json,
            "projects": profile.projects_json,
            "education": profile.education_json,
            "certifications": profile.certifications_json
        }

        tailored_data = tailor_engine.tailor_resume(
            original_profile=profile_dict,
            job_role=job.role,
            job_company=job.company,
            job_description=job.description,
            matched_skills=matched_skills
        )

        print("\n[*] Tailoring completed with Zero-Hallucination Guard verified!")
        print(f"[*] Foregrounded Skills ({len(tailored_data.foregrounded_skills)}): {', '.join(tailored_data.foregrounded_skills)}")

        # 5. Render Markdown and PDF
        out_dir = Path(args.output_dir) if args.output_dir else BASE_DIR / "data" / "storage" / "users" / user.id / "resumes"
        out_dir.mkdir(parents=True, exist_ok=True)

        md_content = ResumeRenderer.render_markdown(tailored_data)
        md_path = out_dir / f"tailored_{job.job_id[:8]}.md"
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(md_content)

        pdf_path = out_dir / f"tailored_{job.job_id[:8]}.pdf"
        _, file_hash = ResumeRenderer.render_pdf(tailored_data, pdf_path)

        print(f"[*] Rendered Markdown: {md_path}")
        print(f"[*] Rendered ATS PDF:  {pdf_path}")
        print(f"[*] SHA-256 Hash:      {file_hash}")

        # 6. Fetch primary source resume
        primary_resume = session.query(ResumeModel).filter_by(user_id=user.id, is_primary=True).first()

        # Count existing versions for tag
        version_count = session.query(ResumeVersion).filter_by(user_id=user.id).count()
        version_tag = f"RESUME-{user.id[:4].upper()}-{job.job_id[:4].upper()}-V{version_count + 1}"

        # 7. Persist ResumeVersion record
        resume_version = ResumeVersion(
            user_id=user.id,
            job_id=job.job_id,
            source_resume_id=primary_resume.id if primary_resume else None,
            version_tag=version_tag,
            file_path=str(pdf_path),
            file_format="pdf",
            file_hash=file_hash,
            tailored_markdown=md_content,
            tailored_content_json=tailored_data.model_dump(),
            changes_summary=json.dumps(tailored_data.diff_summary, indent=2)
        )
        session.add(resume_version)
        session.commit()

        print(f"[*] Persisted ResumeVersion record with tag: {version_tag}")
        print("\n=== Tailoring Diff Summary ===")
        print(json.dumps(tailored_data.diff_summary, indent=2))


if __name__ == "__main__":
    main()
