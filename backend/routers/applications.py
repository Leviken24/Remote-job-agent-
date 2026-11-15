"""Applications and Dry-Run Automation API router."""

from __future__ import annotations
from typing import Optional, List, Dict, Any
from pydantic import BaseModel
from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session

from database.connection import get_db
from database.models import (
    User,
    Application,
    ApplicationEvent,
    Job as JobModel,
    ResumeVersion,
    UserJobMatch,
    SystemEvent
)
from backend.auth_deps import get_current_user
from application_engine.submission_coordinator import ApplicationSubmissionCoordinator

router = APIRouter(prefix="/api/applications", tags=["Applications"])


class DryRunApplyRequest(BaseModel):
    job_id: str


@router.get("/")
def list_applications(current_user: User = Depends(get_current_user)):
    """Retrieve all applications belonging exclusively to the authenticated user."""
    with get_db() as session:
        apps = session.query(Application).filter_by(user_id=current_user.id).order_by(
            Application.application_date.desc()
        ).all()

        results = []
        for a in apps:
            job = a.job
            results.append({
                "application_id": a.application_id,
                "job_id": a.job_id,
                "company": job.company if job else "Unknown",
                "role": job.role if job else "Unknown",
                "application_url": job.application_url if job else "",
                "status": a.status,
                "is_dry_run": a.is_dry_run,
                "confirmation": a.confirmation,
                "paused_reason": a.paused_reason,
                "application_date": a.application_date.isoformat() if a.application_date else None,
                "events_count": len(a.events)
            })

        return results


@router.post("/dry-run")
def dry_run_apply(
    req: DryRunApplyRequest,
    current_user: User = Depends(get_current_user)
):
    """Execute dry-run application preparation without external submission.
    
    Generates a 'WOULD APPLY' result containing complete verification evidence.
    """
    with get_db() as session:
        job = session.query(JobModel).filter_by(job_id=req.job_id).first()
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")

        # Fetch match record
        match = session.query(UserJobMatch).filter_by(
            user_id=current_user.id,
            job_id=req.job_id
        ).first()

        match_score = match.overall_match_score if match else 75.0

        coordinator = ApplicationSubmissionCoordinator(session)
        result = coordinator.process_application(
            user_id=current_user.id,
            job_id=req.job_id,
            dry_run=True
        )

        return {
            "mode": "DRY_RUN",
            "action": "WOULD APPLY" if result["status"] == "DRY_RUN_COMPLETED" else result["status"],
            "status": result["status"],
            "company": job.company,
            "role": job.role,
            "match_score": match_score,
            "remote_status": job.remote_status,
            "verification_status": job.legitimacy_status,
            "application_url": job.application_url or job.job_url,
            "resume_version": result.get("resume_version"),
            "auto_apply_submitted": False,
            "reason": result.get("reason"),
            "note": "DRY_RUN is enabled. No application was submitted to the live employer."
        }


class LiveSubmitRequest(BaseModel):
    job_id: str
    confirm_live_submission: bool = False
    human_review_approved: bool = False
    pre_answered_questions: Optional[Dict[str, str]] = None


@router.post("/submit")
def live_submit_application(
    req: LiveSubmitRequest,
    current_user: User = Depends(get_current_user)
):
    """Execute live application submission for explicitly authorized candidate.
    
    Safety constraints:
    1. Candidate must provide explicit live confirmation (confirm_live_submission=True).
    2. Over 80% match scores require human_review_approved=True.
    3. Global emergency pause must NOT be active.
    4. Sensitive legal/salary questions must be pre-answered.
    """
    if not req.confirm_live_submission:
        raise HTTPException(
            status_code=400,
            detail="Explicit authorization required: confirm_live_submission must be set to True for live submission."
        )

    with get_db() as session:
        job = session.query(JobModel).filter_by(job_id=req.job_id).first()
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")

        coordinator = ApplicationSubmissionCoordinator(session)
        result = coordinator.process_application(
            user_id=current_user.id,
            job_id=req.job_id,
            dry_run=False,
            pre_answered_questions=req.pre_answered_questions,
            human_review_approved=req.human_review_approved
        )

        return {
            "mode": "LIVE_SUBMISSION",
            "status": result["status"],
            "application_id": result.get("application_id"),
            "confirmation": result.get("confirmation"),
            "is_dry_run": result.get("is_dry_run", False),
            "reason": result.get("reason"),
            "sensitive_questions": result.get("sensitive_questions")
        }


class AnswerQuestionsRequest(BaseModel):
    answers: Dict[str, str]


@router.post("/{application_id}/answer")
def answer_application_questions(
    application_id: str,
    req: AnswerQuestionsRequest,
    current_user: User = Depends(get_current_user)
):
    """Provide authorized answers to sensitive questions for a paused application."""
    with get_db() as session:
        app = session.query(Application).filter_by(
            application_id=application_id,
            user_id=current_user.id
        ).first()

        if not app:
            raise HTTPException(status_code=404, detail="Application record not found")

        # Update stored answers
        existing_answers = app.questions_answered_json or {}
        existing_answers.update(req.answers)
        app.questions_answered_json = existing_answers

        # Transition state back to PREPARED
        app.status = "PREPARED"
        app.paused_reason = None
        notes_append = ", ".join(f"{k}: {v}" for k, v in req.answers.items())
        app.notes = f"{app.notes or ''}\nUser answers provided: {notes_append}".strip()

        # Log event
        session.add(ApplicationEvent(
            application_id=app.application_id,
            event_type="QUESTIONS_ANSWERED",
            description=f"Candidate supplied answers for {len(req.answers)} question(s).",
            payload_json={"answers": req.answers}
        ))
        session.commit()

        return {
            "application_id": app.application_id,
            "status": app.status,
            "questions_answered": app.questions_answered_json,
            "message": "Questions answered successfully. Application transitioned to PREPARED."
        }



class UpdateStatusRequest(BaseModel):
    status: str
    notes: Optional[str] = None
    interview_details: Optional[Dict[str, Any]] = None


@router.put("/{application_id}/status")
def update_application_status(
    application_id: str,
    req: UpdateStatusRequest,
    current_user: User = Depends(get_current_user)
):
    """Update application stage, record interview round, or add recruiter notes."""
    from application_engine.status_tracker import ApplicationStatusTracker
    with get_db() as session:
        tracker = ApplicationStatusTracker(session)
        try:
            return tracker.update_status(
                application_id=application_id,
                new_status=req.status,
                notes=req.notes,
                interview_details=req.interview_details,
                user_id=current_user.id
            )
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e))


@router.get("/pipeline")
def get_application_pipeline(current_user: User = Depends(get_current_user)):
    """Get all applications grouped by pipeline stages for Kanban boards."""
    from application_engine.status_tracker import ApplicationStatusTracker
    with get_db() as session:
        tracker = ApplicationStatusTracker(session)
        return tracker.get_pipeline_summary(current_user.id)


@router.post("/{application_id}/browser-fill")
def execute_browser_form_fill(
    application_id: str,
    current_user: User = Depends(get_current_user)
):
    """Execute headless browser form inspection, candidate field mapping, and safe dry-run verification."""
    from browser_agent.playwright_executor import PlaywrightFormExecutor

    with get_db() as session:
        app_rec = session.query(Application).filter_by(
            application_id=application_id,
            user_id=current_user.id
        ).first()

        if not app_rec:
            raise HTTPException(status_code=404, detail="Application record not found")

        job = app_rec.job
        app_url = job.application_url or job.job_url

        # Build candidate demographics
        profile = current_user.profile
        name_parts = (profile.full_name or "").split(" ") if profile else ["Candidate"]
        first_name = name_parts[0]
        last_name = " ".join(name_parts[1:]) if len(name_parts) > 1 else ""

        resume_path = None
        if app_rec.resume_version:
            resume_path = app_rec.resume_version.pdf_path
        elif profile and profile.resume:
            resume_path = profile.resume.file_path

        candidate_data = {
            "first_name": first_name,
            "last_name": last_name,
            "full_name": profile.full_name if profile else "Candidate",
            "email": current_user.email,
            "phone": profile.phone if profile else "",
            "linkedin_url": profile.linkedin_url if profile else "",
            "github_url": profile.github_url if profile else "",
            "portfolio_url": profile.portfolio_url if profile else "",
            "resume_pdf_path": resume_path
        }

        executor = PlaywrightFormExecutor()
        res = executor.execute_form_flow(
            application_url=app_url,
            candidate_data=candidate_data,
            is_dry_run=True,
            auto_apply_enabled=False
        )

        # Update application state
        app_rec.status = res.status
        app_rec.is_dry_run = res.is_dry_run
        app_rec.confirmation = res.confirmation_text
        app_rec.paused_reason = res.paused_reason

        # Record audit event
        ev = ApplicationEvent(
            application_id=app_rec.application_id,
            event_type="BROWSER_FORM_PROCESSED",
            description=f"Browser form processed: {res.status}. Fields mapped: {len(res.mapped_fields)}",
            payload_json=res.to_dict()
        )
        session.add(ev)
        session.commit()

        return res.to_dict()


class InboundWebhookPayload(BaseModel):
    sender: str
    subject: str
    body_text: str
    application_id: Optional[str] = None


@router.post("/inbound-webhook")
def process_inbound_recruiter_webhook(
    payload: InboundWebhookPayload,
    current_user: User = Depends(get_current_user)
):
    """Process inbound email from recruiters or ATS and update pipeline lifecycle state."""
    from application_engine.email_classifier import InboundResponseClassifier

    classifier = InboundResponseClassifier()
    res = classifier.classify_email(
        subject=payload.subject,
        body=payload.body_text,
        sender=payload.sender
    )

    with get_db() as session:
        app_rec = None
        if payload.application_id:
            app_rec = session.query(Application).filter_by(
                application_id=payload.application_id,
                user_id=current_user.id
            ).first()
        else:
            # Match recent active applications
            app_rec = session.query(Application).filter_by(user_id=current_user.id).order_by(
                Application.application_date.desc()
            ).first()

        if app_rec and res.recommended_status:
            app_rec.status = res.recommended_status
            ev = ApplicationEvent(
                application_id=app_rec.application_id,
                event_type=f"INBOUND_{res.classification}",
                description=f"Recruiter inbound message classified as {res.classification}. Status transitioned to {res.recommended_status}.",
                payload_json=res.to_dict()
            )
            session.add(ev)
            session.commit()

    return res.to_dict()


class AnalyzeOfferRequest(BaseModel):
    base_salary_usd: float
    signing_bonus_usd: float = 0.0
    equity_type: str = "RSU"
    equity_total_value_usd: float = 0.0
    vesting_years: int = 4
    has_one_year_cliff: bool = True
    remote_stipend_annual_usd: float = 0.0
    contract_text: Optional[str] = None


@router.post("/{application_id}/analyze-offer")
def analyze_application_offer(
    application_id: str,
    req: AnalyzeOfferRequest,
    current_user: User = Depends(get_current_user)
):
    """Analyze employment offer compensation terms, equity vesting, and contractual clauses."""
    from job_analyzer.offer_analyzer import OfferTermAnalyzer, OfferTerms

    with get_db() as session:
        app_rec = session.query(Application).filter_by(
            application_id=application_id,
            user_id=current_user.id
        ).first()

        if not app_rec:
            raise HTTPException(status_code=404, detail="Application not found")

        company = app_rec.job.company if app_rec.job else "Employer"

        terms = OfferTerms(
            company=company,
            base_salary_usd=req.base_salary_usd,
            signing_bonus_usd=req.signing_bonus_usd,
            equity_type=req.equity_type,
            equity_total_value_usd=req.equity_total_value_usd,
            vesting_years=req.vesting_years,
            has_one_year_cliff=req.has_one_year_cliff,
            remote_stipend_annual_usd=req.remote_stipend_annual_usd
        )

        analyzer = OfferTermAnalyzer()
        res = analyzer.analyze_offer(terms, contract_text=req.contract_text)

        # Log event
        ev = ApplicationEvent(
            application_id=app_rec.application_id,
            event_type="OFFER_TERMS_ANALYZED",
            description=f"Offer analyzed: First year cash ${res.first_year_cash_usd:,.0f}, Annualized ${res.annualized_total_comp_usd:,.0f}.",
            payload_json=res.to_dict()
        )
        session.add(ev)
        session.commit()

        return res.to_dict()



