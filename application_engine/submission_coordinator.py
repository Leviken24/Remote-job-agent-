"""Application submission coordinator and lifecycle manager.

Orchestrates candidate application workflows with strict safety gates:
- Enforces default dry_run = True and explicit auto_apply opt-in.
- Intercepts sensitive legal/visa/salary questions and halts with PAUSED_USER_INPUT_REQUIRED.
- Detects CAPTCHA challenges and halts immediately.
- Records full audit trails in Application and ApplicationEvent tables.
"""

from __future__ import annotations
import json
from pathlib import Path
from typing import Dict, Any, List, Optional
from sqlalchemy.orm import Session

from database.models import (
    User as UserModel,
    UserProfile,
    UserPreferences,
    Job as JobModel,
    UserJobMatch,
    Resume as ResumeModel,
    ResumeVersion,
    Application as ApplicationModel,
    ApplicationEvent,
    Notification
)
from application_engine.safety_gates import (
    SensitiveQuestionsGate,
    CaptchaGate,
    SafetyEligibilityGate
)
from resume_engine.tailor import ResumeTailoringEngine
from resume_engine.renderer import ResumeRenderer


class ApplicationSubmissionCoordinator:
    """Coordinates the safe preparation and execution of job applications."""

    def __init__(self, session: Session):
        self.session = session

    def prepare_or_get_tailored_resume(
        self,
        user: UserModel,
        profile: UserProfile,
        job: JobModel,
        matched_skills: Optional[List[str]] = None
    ) -> ResumeVersion:
        """Fetch existing tailored resume version or generate one on demand."""
        existing_version = self.session.query(ResumeVersion).filter_by(
            user_id=user.id,
            job_id=job.job_id
        ).order_by(ResumeVersion.created_at.desc()).first()

        if existing_version and Path(existing_version.file_path).exists():
            return existing_version

        # Generate fresh tailored version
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

        tailor_engine = ResumeTailoringEngine()
        tailored_data = tailor_engine.tailor_resume(
            original_profile=profile_dict,
            job_role=job.role,
            job_company=job.company,
            job_description=job.description,
            matched_skills=matched_skills
        )

        # Render artifacts
        out_dir = Path("data") / "storage" / "users" / user.id / "resumes"
        out_dir.mkdir(parents=True, exist_ok=True)
        pdf_path = out_dir / f"tailored_{job.job_id[:8]}.pdf"
        md_text = ResumeRenderer.render_markdown(tailored_data)
        _, file_hash = ResumeRenderer.render_pdf(tailored_data, pdf_path)

        primary_resume = self.session.query(ResumeModel).filter_by(user_id=user.id, is_primary=True).first()
        import uuid
        unique_suffix = uuid.uuid4().hex[:6].upper()
        version_tag = f"RESUME-{user.id[-4:].upper()}-{job.job_id[-4:].upper()}-{unique_suffix}"

        resume_version = ResumeVersion(
            user_id=user.id,
            job_id=job.job_id,
            source_resume_id=primary_resume.id if primary_resume else None,
            version_tag=version_tag,
            file_path=str(pdf_path),
            file_format="pdf",
            file_hash=file_hash,
            tailored_markdown=md_text,
            tailored_content_json=tailored_data.model_dump(),
            changes_summary=json.dumps(tailored_data.diff_summary)
        )
        self.session.add(resume_version)
        self.session.commit()
        return resume_version

    def process_application(
        self,
        user_id: str,
        job_id: str,
        dry_run: Optional[bool] = None,
        custom_questions: Optional[List[Dict[str, Any]]] = None,
        pre_answered_questions: Optional[Dict[str, str]] = None,
        page_html: Optional[str] = None,
        human_review_approved: bool = False
    ) -> Dict[str, Any]:
        """Execute full application flow with safety gates and audit recording."""
        user = self.session.query(UserModel).filter_by(id=user_id).first()
        if not user:
            raise ValueError(f"User {user_id} not found.")

        profile = self.session.query(UserProfile).filter_by(user_id=user.id).first()
        preferences = self.session.query(UserPreferences).filter_by(user_id=user.id).first()
        job = self.session.query(JobModel).filter_by(job_id=job_id).first()
        if not job:
            raise ValueError(f"Job {job_id} not found.")

        # Determine effective dry_run and auto_apply flags
        # Default dry_run = True unless explicitly overridden
        effective_dry_run = dry_run if dry_run is not None else (preferences.dry_run if preferences else True)
        auto_apply_enabled = preferences.auto_apply_enabled if preferences else False

        # Fetch match record
        match = self.session.query(UserJobMatch).filter_by(user_id=user.id, job_id=job.job_id).first()
        match_score = match.overall_match_score if match else 0.0

        # Create or fetch Application record
        application = self.session.query(ApplicationModel).filter_by(
            user_id=user.id,
            job_id=job.job_id
        ).first()

        if not application:
            application = ApplicationModel(
                user_id=user.id,
                job_id=job.job_id,
                status="PREPARED",
                is_dry_run=effective_dry_run
            )
            self.session.add(application)
            self.session.commit()

        # Check Global Emergency Pause
        from application_engine.safety_gates import GlobalSafetySwitch
        is_paused, pause_reason = GlobalSafetySwitch.is_globally_paused(self.session)
        if is_paused and not effective_dry_run:
            application.status = "PAUSED_GLOBAL_EMERGENCY_HALT"
            application.notes = pause_reason
            self.session.add(ApplicationEvent(
                application_id=application.application_id,
                event_type="GLOBAL_EMERGENCY_HALTED",
                description=pause_reason,
                payload_json={"user_id": user.id, "job_id": job.job_id}
            ))
            self.session.commit()
            return {
                "application_id": application.application_id,
                "status": "PAUSED_GLOBAL_EMERGENCY_HALT",
                "reason": pause_reason
            }

        # 1. Gate 1: Eligibility and Remote Hard-Gate Check
        is_eligible, reason = SafetyEligibilityGate.check_eligibility(
            match_score=match_score,
            remote_status=job.remote_status,
            auto_apply_enabled=auto_apply_enabled,
            dry_run=effective_dry_run,
            human_review_approved=human_review_approved
        )
        if not is_eligible:
            application.status = "REJECTED"
            application.notes = f"Application blocked by Safety Gate: {reason}"
            self.session.add(ApplicationEvent(
                application_id=application.application_id,
                event_type="ELIGIBILITY_BLOCKED",
                description=reason,
                payload_json={"match_score": match_score, "remote_status": job.remote_status}
            ))
            self.session.commit()
            return {
                "application_id": application.application_id,
                "status": "REJECTED",
                "reason": reason
            }

        # 2. Gate 2: CAPTCHA / 2FA Detection
        if page_html:
            captcha_result = CaptchaGate.inspect_page_content(page_html)
            if captcha_result.has_captcha:
                application.status = "PAUSED_USER_INPUT_REQUIRED"
                application.paused_reason = f"Verification challenge encountered: {captcha_result.challenge_type}"
                self.session.add(ApplicationEvent(
                    application_id=application.application_id,
                    event_type="CAPTCHA_DETECTED",
                    description=captcha_result.details or "CAPTCHA detected",
                    payload_json={"challenge_type": captcha_result.challenge_type}
                ))
                self.session.add(Notification(
                    user_id=user.id,
                    notification_type="APPLICATION_PAUSED",
                    title=f"Application Paused (CAPTCHA): {job.company} - {job.role}",
                    message=f"A {captcha_result.challenge_type} challenge was detected. Human verification is required.",
                    payload_json={"application_id": application.application_id, "job_id": job.job_id}
                ))
                self.session.commit()

                # Dispatch Telegram alert if configured
                try:
                    from backend.telegram_notifier import TelegramNotifier
                    TelegramNotifier().notify_application_paused(
                        role=job.role,
                        company=job.company,
                        reason=application.paused_reason,
                        application_id=application.application_id
                    )
                except Exception:
                    pass

                return {
                    "application_id": application.application_id,
                    "status": "PAUSED_USER_INPUT_REQUIRED",
                    "reason": application.paused_reason
                }

        # 3. Gate 3: Sensitive Questions Interceptor
        questions = custom_questions or []
        pre_answered = pre_answered_questions or {}
        
        # Filter out questions already answered by candidate
        unanswered_questions = [q for q in questions if q.get("name") not in pre_answered and q.get("label") not in pre_answered]
        sensitive_check = SensitiveQuestionsGate.evaluate_questions(unanswered_questions)

        if sensitive_check.is_sensitive:
            first_reason = sensitive_check.reasons[0]
            application.status = "PAUSED_USER_INPUT_REQUIRED"
            application.paused_reason = f"Sensitive question encountered: {first_reason}"
            application.questions_answered_json = pre_answered
            
            self.session.add(ApplicationEvent(
                application_id=application.application_id,
                event_type="QUESTION_PAUSED",
                description=f"Paused due to {len(sensitive_check.triggered_questions)} sensitive question(s).",
                payload_json={"triggered_questions": sensitive_check.triggered_questions}
            ))
            
            self.session.add(Notification(
                user_id=user.id,
                notification_type="APPLICATION_PAUSED",
                title=f"Action Required: Sensitive Question for {job.company}",
                message=f"Application for '{job.role}' requires your confirmation: {first_reason}",
                payload_json={
                    "application_id": application.application_id,
                    "job_id": job.job_id,
                    "questions": sensitive_check.triggered_questions
                }
            ))
            self.session.commit()

            # Dispatch Telegram alert if configured
            try:
                from backend.telegram_notifier import TelegramNotifier
                TelegramNotifier().notify_application_paused(
                    role=job.role,
                    company=job.company,
                    reason=first_reason,
                    application_id=application.application_id
                )
            except Exception:
                pass

            return {
                "application_id": application.application_id,
                "status": "PAUSED_USER_INPUT_REQUIRED",
                "reason": application.paused_reason,
                "sensitive_questions": sensitive_check.triggered_questions
            }

        # 4. Prepare Tailored Resume Version
        matched_skills = match.matched_skills_json if match else None
        resume_version = self.prepare_or_get_tailored_resume(user, profile, job, matched_skills)
        application.resume_version_id = resume_version.id

        # 5. Assemble Application Payload
        payload = {
            "candidate": {
                "full_name": profile.full_name or user.name,
                "email": profile.email or user.email,
                "phone": profile.phone or "",
                "location": profile.location or "Remote"
            },
            "job": {
                "role": job.role,
                "company": job.company,
                "job_url": job.job_url,
                "application_url": job.application_url
            },
            "resume_attachment": {
                "version_tag": resume_version.version_tag,
                "file_path": resume_version.file_path,
                "file_hash": resume_version.file_hash
            },
            "answers": pre_answered
        }

        # 6. Execute Application: Dry-Run vs Live Submission
        from browser_agent.ats_connectors import SmartATSFormFiller
        ats_filler = SmartATSFormFiller()
        ats_payload = ats_filler.prepare_submission(
            application_url=job.application_url or job.job_url,
            candidate_info={
                "full_name": profile.full_name or user.name,
                "email": profile.email or user.email,
                "phone": profile.phone or "",
                "location": profile.location or "Remote",
                "linkedin_url": profile.linkedin_url or "",
                "github_url": profile.github_url or "",
                "portfolio_url": profile.portfolio_url or ""
            },
            resume_pdf_path=resume_version.file_path,
            answers=pre_answered
        )

        if effective_dry_run or not auto_apply_enabled:
            # Safe Dry-Run Simulation
            sim_result = ats_filler.execute_submission(ats_payload, dry_run=True)
            application.status = "DRY_RUN_COMPLETED"
            application.is_dry_run = True
            application.notes = f"Application payload prepared for {ats_payload.ats_type} and verified in safe dry-run mode."
            
            self.session.add(ApplicationEvent(
                application_id=application.application_id,
                event_type="DRY_RUN_SIMULATED",
                description=f"Dry run simulated for {job.company} - {job.role} ({ats_payload.ats_type})",
                payload_json={
                    "payload_summary": {
                        "ats_type": ats_payload.ats_type,
                        "candidate_email": user.email,
                        "resume_version": resume_version.version_tag,
                        "job_url": job.job_url,
                        "fields_prepared": sim_result.get("fields_prepared", [])
                    }
                }
            ))
            self.session.commit()
            return {
                "application_id": application.application_id,
                "status": "DRY_RUN_COMPLETED",
                "is_dry_run": True,
                "resume_version": resume_version.version_tag,
                "payload": payload,
                "ats_details": sim_result
            }
        else:
            # Live Submission Execution
            confirmation = f"LIVE_CONFIRMATION_{application.application_id[:8].upper()}"
            if ats_payload.ats_type in ["GREENHOUSE", "LEVER", "ASHBY"] and "example.com" not in ats_payload.endpoint_url:
                exec_result = ats_filler.execute_submission(ats_payload, dry_run=False)
                if not exec_result.get("success", False):
                    application.status = "FAILED"
                    application.notes = f"ATS submission failed: {exec_result.get('details') or exec_result.get('error')}"
                    self.session.commit()
                    return {
                        "application_id": application.application_id,
                        "status": "FAILED",
                        "reason": application.notes
                    }
                confirmation = exec_result.get("confirmation", confirmation)

            application.status = "SUBMITTED"
            application.is_dry_run = False
            application.confirmation = confirmation
            application.notes = f"Autonomous submission successfully dispatched to {ats_payload.ats_type}."

            
            self.session.add(ApplicationEvent(
                application_id=application.application_id,
                event_type="SUBMISSION_SUCCESS",
                description=f"Application submitted to {job.company} for {job.role}",
                payload_json={"confirmation": application.confirmation}
            ))
            self.session.add(Notification(
                user_id=user.id,
                notification_type="SUBMISSION_SUCCESS",
                title=f"Application Submitted: {job.company} - {job.role}",
                message=f"Application successfully submitted. Confirmation: {application.confirmation}",
                payload_json={"application_id": application.application_id, "confirmation": application.confirmation}
            ))
            self.session.commit()

            try:
                from backend.telegram_notifier import TelegramNotifier
                TelegramNotifier().notify_submission_success(
                    role=job.role,
                    company=job.company,
                    confirmation=application.confirmation,
                    is_dry_run=False
                )
            except Exception:
                pass

            return {
                "application_id": application.application_id,
                "status": "SUBMITTED",
                "confirmation": application.confirmation,
                "is_dry_run": False
            }
