"""Application lifecycle and interview stage tracker.

Manages application state transitions:
PREPARED -> DRY_RUN_COMPLETED -> SUBMITTED -> UNDER_REVIEW -> INTERVIEW -> OFFER / REJECTED / WITHDRAWN

Tracks interview rounds, notes, dates, and logs immutable audit trails into ApplicationEvent.
"""

from __future__ import annotations
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional
from sqlalchemy.orm import Session

from database.models import (
    Application as ApplicationModel,
    ApplicationEvent,
    Notification
)
from backend.telegram_notifier import TelegramNotifier


VALID_STATUS_TRANSITIONS = {
    "PREPARED": ["DRY_RUN_COMPLETED", "SUBMITTED", "REJECTED"],
    "DRY_RUN_COMPLETED": ["SUBMITTED", "WITHDRAWN"],
    "SUBMITTED": ["UNDER_REVIEW", "INTERVIEW", "REJECTED", "WITHDRAWN"],
    "UNDER_REVIEW": ["INTERVIEW", "REJECTED", "WITHDRAWN"],
    "INTERVIEW": ["INTERVIEW", "OFFER", "REJECTED", "WITHDRAWN"],
    "OFFER": ["WITHDRAWN", "HIRED"],
    "REJECTED": [],
    "WITHDRAWN": []
}


class ApplicationStatusTracker:
    """Manages application status updates, interview schedules, and outcome logs."""

    def __init__(self, session: Session):
        self.session = session
        self.telegram = TelegramNotifier()

    def update_status(
        self,
        application_id: str,
        new_status: str,
        notes: Optional[str] = None,
        interview_details: Optional[Dict[str, Any]] = None,
        user_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Transition application to a new state and record audit trail with user ownership validation."""
        query = self.session.query(ApplicationModel).filter_by(application_id=application_id)
        if user_id:
            query = query.filter_by(user_id=user_id)
        app = query.first()
        if not app:
            raise ValueError(f"Application {application_id} not found or access denied.")

        old_status = app.status
        normalized_status = new_status.upper().strip()

        # Validate transition rules
        allowed_next = VALID_STATUS_TRANSITIONS.get(old_status, [])
        if normalized_status not in allowed_next and normalized_status != old_status:
            # Allow manual override but flag in notes
            override_note = f"Status transition override: {old_status} -> {normalized_status}."
            notes = f"{notes} | {override_note}" if notes else override_note

        if interview_details:
            interviewer = interview_details.get("interviewer")
            round_name = interview_details.get("round", "General")
            date_str = interview_details.get("date", "")
            iv_summary = f"Interview Scheduled: Round '{round_name}'" + (f" with {interviewer}" if interviewer else "") + (f" on {date_str}" if date_str else "")
            notes = f"{notes} | {iv_summary}" if notes else iv_summary

        app.status = normalized_status
        time_now = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')
        if notes:
            app.notes = f"{app.notes or ''}\n[{time_now}] {notes}".strip()

        # Handle Interview details
        event_payload: Dict[str, Any] = {"old_status": old_status, "new_status": normalized_status}
        if interview_details:
            event_payload["interview"] = interview_details
            desc = f"Interview stage updated: Round '{interview_details.get('round', 'General')}' scheduled."
        else:
            desc = f"Application status changed from {old_status} to {normalized_status}."

        # Insert ApplicationEvent record
        event = ApplicationEvent(
            application_id=app.application_id,
            event_type=f"STATUS_CHANGED_TO_{normalized_status}",
            description=desc,
            payload_json=event_payload
        )
        self.session.add(event)

        # High-priority alerts for Interview or Offer
        job = app.job
        company = job.company if job else "Company"
        role = job.role if job else "Role"

        if normalized_status == "INTERVIEW":
            notif = Notification(
                user_id=app.user_id,
                notification_type="INTERVIEW_SCHEDULED",
                title=f"🎉 Interview Stage: {company} - {role}",
                message=f"Application has progressed to INTERVIEW! Details: {notes or 'Interview scheduled'}.",
                payload_json={"application_id": app.application_id, "interview": interview_details}
            )
            self.session.add(notif)
            try:
                self.telegram.send_message(
                    f"🎉 *INTERVIEW SCHEDULED!*\n\n"
                    f"🏢 *Company:* {company}\n"
                    f"💼 *Role:* {role}\n"
                    f"📝 *Details:* {notes or 'Interview stage active.'}"
                )
            except Exception:
                pass

        elif normalized_status == "OFFER":
            notif = Notification(
                user_id=app.user_id,
                notification_type="OFFER_RECEIVED",
                title=f"🏆 JOB OFFER RECEIVED: {company} - {role}",
                message=f"Congratulations! Job offer received from {company} for {role}.",
                payload_json={"application_id": app.application_id}
            )
            self.session.add(notif)
            try:
                self.telegram.send_message(
                    f"🏆 *JOB OFFER RECEIVED!*\n\n"
                    f"🏢 *Company:* {company}\n"
                    f"💼 *Role:* {role}\n\n"
                    f"Outstanding achievement! Check your candidate dashboard for details."
                )
            except Exception:
                pass

        self.session.commit()

        return {
            "application_id": app.application_id,
            "old_status": old_status,
            "new_status": app.status,
            "notes": app.notes,
            "updated_at": app.updated_at.isoformat() if app.updated_at else None
        }

    def get_pipeline_summary(self, user_id: str) -> Dict[str, List[Dict[str, Any]]]:
        """Retrieve applications grouped by pipeline stages for Kanban views."""
        apps = self.session.query(ApplicationModel).filter_by(user_id=user_id).all()
        pipeline = {
            "PREPARED": [],
            "DRY_RUN_COMPLETED": [],
            "SUBMITTED": [],
            "UNDER_REVIEW": [],
            "INTERVIEW": [],
            "OFFER": [],
            "REJECTED": []
        }

        for a in apps:
            stage = a.status if a.status in pipeline else "PREPARED"
            job = a.job
            pipeline[stage].append({
                "application_id": a.application_id,
                "job_id": a.job_id,
                "company": job.company if job else "Unknown",
                "role": job.role if job else "Unknown",
                "application_date": a.application_date.isoformat() if a.application_date else None,
                "notes": a.notes,
                "confirmation": a.confirmation
            })

        return pipeline
