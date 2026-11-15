"""User-specific Job Matching API router."""

from __future__ import annotations
from typing import Optional, List
from pydantic import BaseModel
from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session

from database.connection import get_db
from database.models import User, UserJobMatch, Job as JobModel
from backend.auth_deps import get_current_user
from job_analyzer.user_matcher import UserJobMatchingEngine

router = APIRouter(prefix="/api/matches", tags=["User Job Matches"])


@router.get("/")
def list_user_matches(
    min_score: float = 0.0,
    current_user: User = Depends(get_current_user)
):
    """Retrieve personalized job matches for the authenticated user only."""
    with get_db() as session:
        matches = session.query(UserJobMatch).filter(
            UserJobMatch.user_id == current_user.id,
            UserJobMatch.overall_match_score >= min_score
        ).order_by(UserJobMatch.overall_match_score.desc()).all()

        results = []
        for m in matches:
            job = m.job
            results.append({
                "match_id": m.id,
                "job_id": m.job_id,
                "company": job.company if job else "Unknown",
                "role": job.role if job else "Unknown",
                "job_url": job.job_url if job else "",
                "remote_status": job.remote_status if job else "UNKNOWN",
                "overall_match_score": m.overall_match_score,
                "technical_match_score": m.technical_match_score,
                "experience_match_score": m.experience_match_score,
                "project_match_score": m.project_match_score,
                "domain_match_score": m.domain_match_score,
                "role_preference_score": m.role_preference_score,
                "education_match_score": m.education_match_score,
                "eligibility_status": m.eligibility_status,
                "matched_skills": m.matched_skills_json,
                "missing_skills": m.missing_skills_json,
                "reasoning": m.reasoning,
                "calculated_at": m.calculated_at.isoformat() if m.calculated_at else None
            })

        return results


@router.post("/evaluate-all")
def evaluate_all_jobs(current_user: User = Depends(get_current_user)):
    """Evaluate all global canonical jobs against the current user's profile."""
    with get_db() as session:
        engine = UserJobMatchingEngine(session)
        # Fetch non-test jobs
        jobs = session.query(JobModel).filter_by(is_test_data=False).all()
        matched_count = 0
        eligible_count = 0

        for j in jobs:
            match_res = engine.evaluate_user_match(user_id=current_user.id, job=j)
            matched_count += 1
            if match_res.overall_match_score >= 60.0:
                eligible_count += 1

        return {
            "total_evaluated": matched_count,
            "eligible_opportunities": eligible_count,
            "user_id": current_user.id
        }


@router.post("/{job_id}/tailor")
def tailor_resume_for_job(
    job_id: str,
    current_user: User = Depends(get_current_user)
):
    """Generate or retrieve a zero-hallucination tailored resume for a specific job."""
    from database.models import UserProfile, ResumeVersion
    from application_engine.submission_coordinator import ApplicationSubmissionCoordinator

    with get_db() as session:
        job = session.query(JobModel).filter_by(job_id=job_id).first()
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")

        profile = session.query(UserProfile).filter_by(user_id=current_user.id).first()
        if not profile:
            raise HTTPException(status_code=404, detail="Candidate profile not found")

        match = session.query(UserJobMatch).filter_by(user_id=current_user.id, job_id=job_id).first()
        matched_skills = match.matched_skills_json if match else []

        coordinator = ApplicationSubmissionCoordinator(session)
        resume_version = coordinator._get_or_create_tailored_resume(
            user=current_user,
            profile=profile,
            job=job,
            matched_skills=matched_skills
        )

        return {
            "version_tag": resume_version.version_tag,
            "file_path": resume_version.file_path,
            "file_hash": resume_version.file_hash,
            "tailored_markdown": resume_version.tailored_markdown,
            "changes_summary": resume_version.changes_summary,
            "company": job.company,
            "role": job.role
        }


@router.get("/{job_id}/resume")
def get_job_tailored_resume(
    job_id: str,
    current_user: User = Depends(get_current_user)
):
    """Retrieve existing tailored resume version for a job."""
    from database.models import ResumeVersion

    with get_db() as session:
        version = session.query(ResumeVersion).filter_by(
            user_id=current_user.id,
            job_id=job_id
        ).order_by(ResumeVersion.created_at.desc()).first()

        if not version:
            raise HTTPException(status_code=404, detail="No tailored resume found for this job")

        return {
            "version_tag": version.version_tag,
            "file_path": version.file_path,
            "file_hash": version.file_hash,
            "tailored_markdown": version.tailored_markdown,
            "changes_summary": version.changes_summary
        }


@router.get("/{job_id}/recommended-projects")
def get_recommended_projects_for_job(
    job_id: str,
    current_user: User = Depends(get_current_user)
):
    """Scan candidate portfolio projects and recommend top projects aligned with job requirements."""
    from job_analyzer.repo_recommender import ProjectRecommender, CandidateProject
    from database.models import UserProfile, Job as JobModel

    with get_db() as session:
        job = session.query(JobModel).filter_by(job_id=job_id).first()
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")

        user = session.query(User).filter_by(id=current_user.id).first()
        profile = user.profile if user else None

        raw_projects = profile.projects_json or [] if profile else []
        candidate_projects = []
        for p in raw_projects:
            candidate_projects.append(CandidateProject(
                title=p.get("title", "Project"),
                description=p.get("description", ""),
                technologies=p.get("technologies", []) if isinstance(p.get("technologies"), list) else [],
                repo_url=p.get("repo_url") or p.get("github_url"),
                live_url=p.get("live_url"),
                has_tests=p.get("has_tests", True),
                has_ci_cd=p.get("has_ci_cd", False)
            ))

        recommender = ProjectRecommender()
        res = recommender.recommend_top_projects(
            job_id=job.job_id,
            role=job.role,
            company=job.company,
            job_description=job.description,
            candidate_projects=candidate_projects
        )
        return res.to_dict()


class OutreachRequest(BaseModel):
    outreach_type: str = "HIRING_MANAGER_LETTER"  # HIRING_MANAGER_LETTER, RECRUITER_DM


@router.post("/{job_id}/outreach")
def generate_job_outreach(
    job_id: str,
    req: OutreachRequest,
    current_user: User = Depends(get_current_user)
):
    """Generate concise, zero-fluff cold outreach notes or hiring manager cover letters."""
    from resume_engine.outreach_generator import OutreachGenerator
    from database.models import Job as JobModel

    with get_db() as session:
        job = session.query(JobModel).filter_by(job_id=job_id).first()
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")

        user = session.query(User).filter_by(id=current_user.id).first()
        profile = user.profile if user else None

        candidate_name = profile.full_name if profile and profile.full_name else "Candidate"
        skills = []
        if profile and profile.skills_json:
            if isinstance(profile.skills_json, dict):
                for s in profile.skills_json.values():
                    if isinstance(s, list):
                        skills.extend(s)
            elif isinstance(profile.skills_json, list):
                skills.extend(profile.skills_json)

        projects = profile.projects_json if profile and profile.projects_json else []
        top_p = projects[0] if projects else {}

        gen = OutreachGenerator()
        if req.outreach_type == "RECRUITER_DM":
            res = gen.generate_recruiter_cold_message(
                candidate_name=candidate_name,
                target_company=job.company,
                target_role=job.role,
                verified_skills=skills
            )
        else:
            res = gen.generate_hiring_manager_letter(
                candidate_name=candidate_name,
                target_company=job.company,
                target_role=job.role,
                verified_skills=skills,
                top_project_title=top_p.get("title"),
                top_project_desc=top_p.get("description")
            )
        return res.to_dict()



