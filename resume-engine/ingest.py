"""Resume ingestion pipeline.

Orchestrates document parsing, non-destructive original storage,
structured information extraction, database synchronization,
and Master Profile updates.
"""

from __future__ import annotations
import argparse
import sys
from pathlib import Path
from typing import Optional

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from config.settings import settings
from database.connection import get_db, init_db
from database.models import User, Resume as ResumeModel, MasterProfile as MasterProfileModel
from resume_engine.parser import parse_and_store_resume, ParsedResumeDocument
from resume_engine.extractor import extract_structured_resume_data
from resume_engine.master_profile import (
    MasterProfileManager,
    MasterProfileData,
    SkillsCollection,
    EducationItem,
    WorkExperienceItem,
    ProjectItem,
)


def ingest_resume(
    file_path: Path,
    override_email: Optional[str] = None
) -> MasterProfileData:
    """Ingest a resume file (PDF, DOC, DOCX) and synchronize with Master Profile."""
    init_db()
    
    # 1. Parse and store original resume safely
    parsed_doc: ParsedResumeDocument = parse_and_store_resume(
        file_path=file_path,
        storage_dir=settings.original_resumes_dir
    )

    # 2. Extract structured fields
    extracted = extract_structured_resume_data(parsed_doc.raw_text)
    
    candidate_email = override_email or extracted.get("email") or "user@remotejobagent.local"
    candidate_name = extracted.get("full_name") or "Candidate"

    # 3. Synchronize with Database
    with get_db() as session:
        # Check or create user
        user = session.query(User).filter_by(email=candidate_email).first()
        if not user:
            from backend.security import hash_password
            user = User(
                email=candidate_email,
                password_hash=hash_password("TemporaryOnboardingPass123!"),
                name=candidate_name,
                role="user"
            )
            session.add(user)
            session.flush()

        # Check if this exact file hash was already ingested
        existing_resume = session.query(ResumeModel).filter_by(file_hash=parsed_doc.file_hash).first()
        if not existing_resume:
            resume_record = ResumeModel(
                user_id=user.id,
                file_path=parsed_doc.stored_path,
                original_filename=parsed_doc.filename,
                file_format=parsed_doc.file_format,
                file_hash=parsed_doc.file_hash,
                parsed_data_json=extracted
            )
            session.add(resume_record)
        else:
            existing_resume.parsed_data_json = extracted

        # Update UserProfile in DB
        profile_rec = session.query(MasterProfileModel).filter_by(user_id=user.id).first()
        if not profile_rec:
            profile_rec = MasterProfileModel(
                user_id=user.id,
                full_name=candidate_name,
                email=candidate_email,
                phone=extracted.get("phone"),
                summary=extracted.get("summary"),
                education_json=extracted.get("education", []),
                skills_json=extracted.get("skills", {}),
                work_experience_json=extracted.get("work_experience", []),
                projects_json=extracted.get("projects", []),
                version="1.0.0"
            )
            session.add(profile_rec)
        else:
            profile_rec.full_name = candidate_name
            profile_rec.phone = extracted.get("phone")
            profile_rec.education_json = extracted.get("education", [])
            profile_rec.skills_json = extracted.get("skills", {})
            profile_rec.work_experience_json = extracted.get("work_experience", [])
            profile_rec.projects_json = extracted.get("projects", [])

        session.commit()

    # 4. Update file-based Master Profile
    manager = MasterProfileManager(profile_path=settings.data_dir / "master_profile.json")
    
    # Build typed MasterProfileData
    skills_data = extracted.get("skills", {})
    education_data = extracted.get("education", [])
    work_data = extracted.get("work_experience", [])
    project_data = extracted.get("projects", [])

    profile_obj = MasterProfileData(
        full_name=candidate_name,
        email=candidate_email,
        phone=extracted.get("phone"),
        portfolio_url=extracted.get("portfolio_url"),
        github_url=extracted.get("github_url"),
        linkedin_url=extracted.get("linkedin_url"),
        summary=extracted.get("summary"),
        education=[EducationItem(**ed) for ed in education_data],
        skills=SkillsCollection(**skills_data),
        work_experience=[WorkExperienceItem(**w) for w in work_data],
        projects=[ProjectItem(**p) for p in project_data],
        version="1.0.0"
    )

    manager.save(profile_obj)
    return profile_obj


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest resume file (PDF, DOC, DOCX) into Master Profile")
    parser.add_argument("--file", "-f", required=True, help="Path to resume file")
    parser.add_argument("--email", "-e", required=False, help="Optional user email override")
    args = parser.parse_args()

    resume_path = Path(args.file)
    if not resume_path.exists():
        print(f"Error: File not found at {resume_path}")
        sys.exit(1)

    print(f"Ingesting resume: {resume_path} ...")
    profile = ingest_resume(resume_path, override_email=args.email)
    print("Ingestion complete!")
    print(f"Candidate: {profile.full_name} ({profile.email})")
    print(f"Total skills identified: {len(profile.skills.all_skills())}")
    print(f"Saved to: {settings.data_dir / 'master_profile.json'}")


if __name__ == "__main__":
    main()
