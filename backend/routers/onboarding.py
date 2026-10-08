"""Onboarding API router: Resume upload, profile editing, and preference configuration."""

from __future__ import annotations
import shutil
import tempfile
from pathlib import Path
from typing import Optional, Dict, Any, List
from fastapi import APIRouter, HTTPException, status, Depends, UploadFile, File
from pydantic import BaseModel

from database.connection import get_db
from database.models import User, UserProfile, UserPreferences, Resume as ResumeModel, SystemEvent
from backend.auth_deps import get_current_user
from backend.storage import storage_manager
from resume_engine.parser import parse_and_store_resume
from resume_engine.extractor import extract_structured_resume_data

router = APIRouter(prefix="/api/onboarding", tags=["Onboarding"])


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    linkedin_url: Optional[str] = None
    github_url: Optional[str] = None
    portfolio_url: Optional[str] = None
    summary: Optional[str] = None
    education: Optional[List[Dict[str, Any]]] = None
    skills: Optional[Dict[str, Any]] = None
    work_experience: Optional[List[Dict[str, Any]]] = None
    projects: Optional[List[Dict[str, Any]]] = None


class PreferencesUpdateRequest(BaseModel):
    remote_only: Optional[bool] = None
    auto_apply_enabled: Optional[bool] = None
    dry_run: Optional[bool] = None
    min_match_score: Optional[float] = None
    high_priority_threshold: Optional[float] = None
    preferred_categories: Optional[List[str]] = None
    preferred_employment_types: Optional[List[str]] = None
    authorized_countries: Optional[List[str]] = None


@router.post("/resume/upload")
def upload_resume(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user)
):
    """Upload original resume (PDF, DOC, DOCX), save to private storage, and parse."""
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in [".pdf", ".doc", ".docx"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported format '{suffix}'. Only .pdf, .doc, and .docx are accepted."
        )

    # Save to a temporary file first
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = Path(tmp.name)

    try:
        user_orig_dir = storage_manager.get_user_original_dir(current_user.id)
        parsed_doc = parse_and_store_resume(file_path=tmp_path, storage_dir=user_orig_dir)
        extracted = extract_structured_resume_data(parsed_doc.raw_text)

        with get_db() as session:
            # Record resume in DB
            resume_rec = ResumeModel(
                user_id=current_user.id,
                file_path=parsed_doc.stored_path,
                original_filename=file.filename or "resume",
                file_format=parsed_doc.file_format,
                file_hash=parsed_doc.file_hash,
                parsed_data_json=extracted,
                is_primary=True,
                is_private=True
            )
            session.add(resume_rec)

            # Update UserProfile
            profile = session.query(UserProfile).filter_by(user_id=current_user.id).first()
            if profile:
                profile.full_name = extracted.get("full_name") or current_user.name
                profile.phone = extracted.get("phone")
                profile.github_url = extracted.get("github_url")
                profile.linkedin_url = extracted.get("linkedin_url")
                profile.portfolio_url = extracted.get("portfolio_url")
                profile.summary = extracted.get("summary")
                profile.education_json = extracted.get("education", [])
                profile.skills_json = extracted.get("skills", {})
                profile.work_experience_json = extracted.get("work_experience", [])
                profile.projects_json = extracted.get("projects", [])

            # Audit event
            event = SystemEvent(
                user_id=current_user.id,
                event_type="UPLOAD_RESUME",
                description=f"User uploaded resume: {file.filename} (hash: {parsed_doc.file_hash[:8]}...)"
            )
            session.add(event)
            session.commit()

        return {
            "message": "Resume uploaded and parsed successfully",
            "extracted_data": extracted,
            "filename": file.filename
        }
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


@router.get("/profile")
def get_user_profile(current_user: User = Depends(get_current_user)):
    """Retrieve user's structured profile."""
    with get_db() as session:
        profile = session.query(UserProfile).filter_by(user_id=current_user.id).first()
        if not profile:
            raise HTTPException(status_code=404, detail="Profile not found")
        return {
            "full_name": profile.full_name,
            "email": profile.email,
            "phone": profile.phone,
            "location": profile.location,
            "linkedin_url": profile.linkedin_url,
            "github_url": profile.github_url,
            "portfolio_url": profile.portfolio_url,
            "summary": profile.summary,
            "education": profile.education_json,
            "skills": profile.skills_json,
            "work_experience": profile.work_experience_json,
            "projects": profile.projects_json,
            "certifications": profile.certifications_json,
            "achievements": profile.achievements_json,
            "version": profile.version
        }


@router.put("/profile")
def update_user_profile(
    req: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user)
):
    """Allow user to review and correct their extracted profile."""
    with get_db() as session:
        profile = session.query(UserProfile).filter_by(user_id=current_user.id).first()
        if not profile:
            raise HTTPException(status_code=404, detail="Profile not found")

        if req.full_name is not None:
            profile.full_name = req.full_name
        if req.phone is not None:
            profile.phone = req.phone
        if req.location is not None:
            profile.location = req.location
        if req.linkedin_url is not None:
            profile.linkedin_url = req.linkedin_url
        if req.github_url is not None:
            profile.github_url = req.github_url
        if req.portfolio_url is not None:
            profile.portfolio_url = req.portfolio_url
        if req.summary is not None:
            profile.summary = req.summary
        if req.education is not None:
            profile.education_json = req.education
        if req.skills is not None:
            profile.skills_json = req.skills
        if req.work_experience is not None:
            profile.work_experience_json = req.work_experience
        if req.projects is not None:
            profile.projects_json = req.projects

        session.commit()
        return {"message": "Profile updated successfully"}


@router.get("/preferences")
def get_user_preferences(current_user: User = Depends(get_current_user)):
    """Retrieve user preferences."""
    with get_db() as session:
        pref = session.query(UserPreferences).filter_by(user_id=current_user.id).first()
        if not pref:
            raise HTTPException(status_code=404, detail="Preferences not found")
        return {
            "remote_only": pref.remote_only,
            "auto_apply_enabled": pref.auto_apply_enabled,
            "dry_run": pref.dry_run,
            "min_match_score": pref.min_match_score,
            "high_priority_threshold": pref.high_priority_threshold,
            "preferred_categories": pref.preferred_categories_json,
            "preferred_employment_types": pref.preferred_employment_types_json,
            "authorized_countries": pref.authorized_countries_json,
            "timezone_preference": pref.timezone_preference
        }


@router.put("/preferences")
def update_user_preferences(
    req: PreferencesUpdateRequest,
    current_user: User = Depends(get_current_user)
):
    """Update job and remote preferences."""
    with get_db() as session:
        pref = session.query(UserPreferences).filter_by(user_id=current_user.id).first()
        if not pref:
            raise HTTPException(status_code=404, detail="Preferences not found")

        if req.remote_only is not None:
            pref.remote_only = req.remote_only
        if req.auto_apply_enabled is not None:
            pref.auto_apply_enabled = req.auto_apply_enabled
        if req.dry_run is not None:
            pref.dry_run = req.dry_run
        if req.min_match_score is not None:
            pref.min_match_score = req.min_match_score
        if req.high_priority_threshold is not None:
            pref.high_priority_threshold = req.high_priority_threshold
        if req.preferred_categories is not None:
            pref.preferred_categories_json = req.preferred_categories
        if req.preferred_employment_types is not None:
            pref.preferred_employment_types_json = req.preferred_employment_types
        if req.authorized_countries is not None:
            pref.authorized_countries_json = req.authorized_countries

        session.commit()
        return {"message": "Preferences updated successfully"}


@router.post("/complete")
def complete_onboarding(current_user: User = Depends(get_current_user)):
    """Finalize user onboarding."""
    with get_db() as session:
        user = session.query(User).filter_by(id=current_user.id).first()
        if user:
            user.is_onboarded = True
            session.commit()
    return {"message": "Onboarding completed successfully"}


class ATSSimulateRequest(BaseModel):
    resume_text: Optional[str] = None
    target_keywords: Optional[List[str]] = None


@router.post("/resume/simulate-ats")
def simulate_ats_parsing(
    req: ATSSimulateRequest,
    current_user: User = Depends(get_current_user)
):
    """Simulate commercial ATS text extraction, section scoring, and formatting audits."""
    from resume_engine.ats_simulator import ATSSimulator
    from database.models import Resume

    text = req.resume_text
    if not text:
        with get_db() as session:
            resume = session.query(Resume).filter_by(user_id=current_user.id, is_primary=True).first()
            if resume and resume.parsed_data_json:
                # Reconstruct text from parsed data
                raw = resume.parsed_data_json.get("raw_text")
                if raw:
                    text = raw

    if not text:
        text = "Candidate Name\nEmail: candidate@example.com\nPhone: (555) 123-4567\n\nSummary\nExperienced software engineer.\n\nSkills\nPython, Docker, SQL\n\nExperience\nSoftware Engineer at Tech Corp\n- Built APIs.\n\nEducation\nB.S. Computer Science\n"

    simulator = ATSSimulator()
    report = simulator.simulate_parse(
        resume_text=text,
        target_job_keywords=req.target_keywords
    )
    return report.to_dict()

