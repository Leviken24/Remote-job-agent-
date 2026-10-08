"""Interview Preparation and Mock Coaching API Router."""

from __future__ import annotations
from typing import Optional, List, Dict, Any
from pydantic import BaseModel
from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session

from database.connection import get_db
from database.models import User, Application, Job, UserProfile
from backend.auth_deps import get_current_user
from job_analyzer.interview_prep import InterviewPrepGenerator, InterviewPrepKit
from agent.interview_coach import InterviewCoach, ResponseEvaluationResult

router = APIRouter(prefix="/api/interviews", tags=["Interviews"])


class EvaluateAnswerRequest(BaseModel):
    question: str
    question_type: str = "technical"  # technical, behavioral, architecture
    candidate_answer: str


@router.get("/{application_id}/prep-kit")
def get_interview_prep_kit(
    application_id: str,
    current_user: User = Depends(get_current_user)
):
    """Generate a targeted, candidate-grounded interview preparation kit for an application."""
    with get_db() as session:
        app_rec = session.query(Application).filter_by(
            application_id=application_id,
            user_id=current_user.id
        ).first()

        if not app_rec:
            raise HTTPException(status_code=404, detail="Application not found")

        job = app_rec.job
        user = session.query(User).filter_by(id=current_user.id).first()
        profile = user.profile if user else None

        skills: List[str] = []
        projects: List[Dict[str, Any]] = []
        experience: List[Dict[str, Any]] = []

        if profile:
            skills_dict = profile.skills_json or {}
            if isinstance(skills_dict, dict):
                for cat_skills in skills_dict.values():
                    if isinstance(cat_skills, list):
                        skills.extend(cat_skills)
            elif isinstance(skills_dict, list):
                skills.extend(skills_dict)

            projects = profile.projects_json or []
            experience = profile.work_experience_json or []

        generator = InterviewPrepGenerator()
        kit = generator.generate_prep_kit(
            application_id=application_id,
            company=job.company,
            role=job.role,
            job_description=job.description,
            candidate_skills=skills,
            candidate_projects=projects,
            candidate_experience=experience
        )

        return kit.to_dict()


@router.post("/{application_id}/evaluate-response")
def evaluate_interview_response(
    application_id: str,
    req: EvaluateAnswerRequest,
    current_user: User = Depends(get_current_user)
):
    """Evaluate a candidate's answer to an interview question with constructive scoring and tips."""
    with get_db() as session:
        app_rec = session.query(Application).filter_by(
            application_id=application_id,
            user_id=current_user.id
        ).first()

        if not app_rec:
            raise HTTPException(status_code=404, detail="Application not found")

        user = session.query(User).filter_by(id=current_user.id).first()
        profile = user.profile if user else None
        skills: List[str] = []
        if profile and profile.skills_json:
            if isinstance(profile.skills_json, dict):
                for s_list in profile.skills_json.values():
                    if isinstance(s_list, list):
                        skills.extend(s_list)
            elif isinstance(profile.skills_json, list):
                skills.extend(profile.skills_json)

        coach = InterviewCoach()
        result = coach.evaluate_response(
            question=req.question,
            question_type=req.question_type,
            candidate_answer=req.candidate_answer,
            candidate_skills=skills
        )

        return result.to_dict()


class AnalyzeAssessmentRequest(BaseModel):
    prompt_text: str


@router.post("/analyze-assessment")
def analyze_take_home_challenge(
    req: AnalyzeAssessmentRequest,
    current_user: User = Depends(get_current_user)
):
    """Deconstruct coding assignment prompt and generate architecture blueprint & test strategy."""
    from job_analyzer.assessment_analyzer import AssessmentAnalyzer

    with get_db() as session:
        user = session.query(User).filter_by(id=current_user.id).first()
        profile = user.profile if user else None
        skills = []
        if profile and profile.skills_json:
            if isinstance(profile.skills_json, dict):
                for s in profile.skills_json.values():
                    if isinstance(s, list):
                        skills.extend(s)
            elif isinstance(profile.skills_json, list):
                skills.extend(profile.skills_json)

        analyzer = AssessmentAnalyzer()
        res = analyzer.analyze_prompt(
            prompt_text=req.prompt_text,
            candidate_skills=skills
        )
        return res.to_dict()

