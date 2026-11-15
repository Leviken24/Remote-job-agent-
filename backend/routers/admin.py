"""Admin API router: Source health, platform telemetry, and audit logs."""

from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from database.connection import get_db
from database.models import User, Job as JobModel, Application, SourceHealth, SystemEvent
from backend.auth_deps import get_current_admin, get_admin_or_system_caller
from config.settings import settings

router = APIRouter(prefix="/api/admin", tags=["Admin Operations"])


@router.get("/sources")
def get_sources_health(admin: User = Depends(get_current_admin)):
    """Retrieve detailed health metrics for all job sources."""
    with get_db() as session:
        records = session.query(SourceHealth).all()
        return [
            {
                "source_id": h.source_id,
                "is_healthy": h.is_healthy,
                "jobs_discovered": h.jobs_discovered,
                "jobs_rejected": h.jobs_rejected,
                "http_errors": h.http_errors,
                "avg_response_time_ms": h.avg_response_time_ms,
                "last_successful_run": h.last_successful_run.isoformat() if h.last_successful_run else None,
                "last_failure": h.last_failure.isoformat() if h.last_failure else None,
                "error_message": h.error_message
            }
            for h in records
        ]


@router.get("/stats")
def get_platform_stats(admin: User = Depends(get_current_admin)):
    """Retrieve macro platform statistics."""
    with get_db() as session:
        total_users = session.query(User).count()
        total_jobs = session.query(JobModel).filter_by(is_test_data=False).count()
        remote_jobs = session.query(JobModel).filter(
            JobModel.is_test_data == False,
            JobModel.remote_status.in_(["FULLY_REMOTE", "REMOTE_INTERNSHIP", "REMOTE_PART_TIME", "REMOTE_CONTRACT"])
        ).count()
        total_apps = session.query(Application).count()

        return {
            "total_registered_users": total_users,
            "total_canonical_jobs": total_jobs,
            "verified_remote_jobs": remote_jobs,
            "total_applications_recorded": total_apps
        }


@router.get("/audit-logs")
def get_audit_logs(
    limit: int = 50,
    admin: User = Depends(get_current_admin)
):
    """Retrieve system event logs."""
    with get_db() as session:
        logs = session.query(SystemEvent).order_by(SystemEvent.timestamp.desc()).limit(limit).all()
        return [
            {
                "event_id": l.id,
                "user_id": l.user_id,
                "event_type": l.event_type,
                "description": l.description,
                "timestamp": l.timestamp.isoformat() if l.timestamp else None
            }
            for l in logs
        ]


# ==============================================================================
# SCHEDULER DAEMON CONTROLS
# ==============================================================================

from pydantic import BaseModel
from typing import Optional
from agent.scheduler import scheduler_daemon
from backend.auth_deps import get_current_user


class SchedulerConfigUpdate(BaseModel):
    interval_seconds: Optional[int] = None
    discovery_limit: Optional[int] = None


@router.get("/scheduler")
def get_scheduler_status(current_user: User = Depends(get_current_user)):
    """Retrieve live status, next run timestamp, and metrics of the Autonomous Scheduler Daemon."""
    return scheduler_daemon.get_status()


@router.post("/scheduler/start")
def start_scheduler(current_user: User = Depends(get_current_user)):
    """Start the background autonomous scheduler daemon."""
    started = scheduler_daemon.start(user_id=current_user.id)
    return {
        "success": started,
        "message": "Scheduler daemon started" if started else "Scheduler is already active",
        "status": scheduler_daemon.get_status()
    }


@router.post("/scheduler/stop")
def stop_scheduler(current_user: User = Depends(get_current_user)):
    """Gracefully stop the background autonomous scheduler daemon."""
    stopped = scheduler_daemon.stop()
    return {
        "success": stopped,
        "message": "Scheduler daemon stopped" if stopped else "Scheduler was not running",
        "status": scheduler_daemon.get_status()
    }


@router.post("/scheduler/trigger")
def trigger_immediate_cycle(current_user: User = Depends(get_current_user)):
    """Trigger an immediate ad-hoc autonomous cycle in the worker pool."""
    res = scheduler_daemon.execute_ad_hoc_cycle(user_id=current_user.id)
    return {
        "success": res.get("status") == "COMPLETED",
        "result": res,
        "status": scheduler_daemon.get_status()
    }


@router.put("/scheduler/config")
def update_scheduler_config(
    cfg: SchedulerConfigUpdate,
    current_user: User = Depends(get_current_user)
):
    """Update scheduler cycle interval or limits."""
    if cfg.interval_seconds is not None:
        scheduler_daemon.interval_seconds = max(60, cfg.interval_seconds)
    if cfg.discovery_limit is not None:
        scheduler_daemon.discovery_limit = max(1, cfg.discovery_limit)

    return {
        "message": "Scheduler configuration updated",
        "status": scheduler_daemon.get_status()
    }


# ==============================================================================
# MULTI-TENANT RBAC & TEAM PERMISSIONS (PHASE 23)
# ==============================================================================

from backend.rbac import (
    ROLE_USER,
    ROLE_COACH,
    ROLE_ADMIN,
    ALL_ROLES,
    require_admin,
    require_coach_or_admin,
    assert_candidate_access,
)
from database.models import Organization, CoachAssignment, UserProfile, UserJobMatch


class RoleUpdateRequest(BaseModel):
    role: str


class OrganizationCreateRequest(BaseModel):
    name: str
    slug: str
    tier: Optional[str] = "enterprise"


class CoachAssignmentRequest(BaseModel):
    coach_id: str
    candidate_id: str
    notes: Optional[str] = None


@router.get("/users")
def list_users(
    role: Optional[str] = None,
    current_actor: User = Depends(require_coach_or_admin)
):
    """List users based on actor's RBAC scope (Admin views all, Coach views assigned/tenant users)."""
    with get_db() as session:
        query = session.query(User)

        if current_actor.role == ROLE_COACH:
            # Scoped to coach's org or assigned candidates
            assigned_ids = [
                a.candidate_id for a in session.query(CoachAssignment).filter_by(coach_id=current_actor.id).all()
            ]
            if current_actor.org_id:
                query = query.filter(
                    (User.org_id == current_actor.org_id) | (User.id.in_(assigned_ids))
                )
            else:
                query = query.filter(User.id.in_(assigned_ids))

        if role:
            query = query.filter(User.role == role)

        users = query.all()
        return [
            {
                "id": u.id,
                "email": u.email,
                "name": u.name,
                "role": u.role,
                "org_id": u.org_id,
                "plan_id": u.plan_id,
                "is_active": u.is_active,
                "created_at": u.created_at.isoformat() if u.created_at else None
            }
            for u in users
        ]


@router.put("/users/{user_id}/role")
def update_user_role(
    user_id: str,
    payload: RoleUpdateRequest,
    admin: User = Depends(require_admin)
):
    """Elevate or modify a user's role (Admin only)."""
    if payload.role not in ALL_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid role '{payload.role}'. Must be one of: {sorted(list(ALL_ROLES))}"
        )

    with get_db() as session:
        target = session.query(User).filter_by(id=user_id).first()
        if not target:
            raise HTTPException(status_code=404, detail="User not found")

        target.role = payload.role
        session.commit()

        return {
            "success": True,
            "user_id": target.id,
            "new_role": target.role,
            "message": f"User role successfully updated to {target.role}"
        }


@router.post("/organizations")
def create_organization(
    payload: OrganizationCreateRequest,
    admin: User = Depends(require_admin)
):
    """Create a new multi-tenant organization (Admin only)."""
    with get_db() as session:
        existing = session.query(Organization).filter_by(slug=payload.slug).first()
        if existing:
            raise HTTPException(status_code=400, detail=f"Organization with slug '{payload.slug}' already exists")

        org = Organization(
            name=payload.name,
            slug=payload.slug,
            tier=payload.tier or "enterprise"
        )
        session.add(org)
        session.commit()
        session.refresh(org)

        return {
            "id": org.id,
            "name": org.name,
            "slug": org.slug,
            "tier": org.tier,
            "is_active": org.is_active,
            "created_at": org.created_at.isoformat() if org.created_at else None
        }


@router.post("/coach-assignments")
def assign_coach(
    payload: CoachAssignmentRequest,
    actor: User = Depends(require_coach_or_admin)
):
    """Assign a coach to a candidate (Admin or Coach)."""
    with get_db() as session:
        coach = session.query(User).filter_by(id=payload.coach_id).first()
        candidate = session.query(User).filter_by(id=payload.candidate_id).first()
        if not coach or not candidate:
            raise HTTPException(status_code=404, detail="Coach or candidate not found")

        assignment = CoachAssignment(
            coach_id=coach.id,
            candidate_id=candidate.id,
            notes=payload.notes
        )
        session.add(assignment)
        session.commit()
        session.refresh(assignment)

        return {
            "assignment_id": assignment.id,
            "coach_id": assignment.coach_id,
            "candidate_id": assignment.candidate_id,
            "notes": assignment.notes,
            "assigned_at": assignment.assigned_at.isoformat() if assignment.assigned_at else None
        }


@router.get("/candidates/{candidate_id}/overview")
def get_candidate_overview(
    candidate_id: str,
    actor: User = Depends(require_coach_or_admin)
):
    """Get high-level candidate metrics and progress (Scoped to Admin or Authorized Coach)."""
    with get_db() as session:
        assert_candidate_access(actor, candidate_id, session)

        candidate = session.query(User).filter_by(id=candidate_id).first()
        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate not found")

        match_count = session.query(UserJobMatch).filter_by(user_id=candidate.id).count()
        app_count = session.query(Application).filter_by(user_id=candidate.id).count()
        profile = session.query(UserProfile).filter_by(user_id=candidate.id).first()

        return {
            "candidate_id": candidate.id,
            "name": candidate.name,
            "email": candidate.email,
            "org_id": candidate.org_id,
            "is_onboarded": candidate.is_onboarded,
            "matched_jobs_count": match_count,
            "applications_count": app_count,
            "has_profile": profile is not None
        }


# ==============================================================================
# ENTERPRISE MULTI-REGION FAILOVER (PHASE 24)
# ==============================================================================

from agent.failover_manager import failover_manager


class FailoverTestRequest(BaseModel):
    target_region: str = "us-west-2"


@router.get("/failover-status")
def get_failover_status(admin: User = Depends(require_admin)):
    """Retrieve HA cluster status, database probe latency, and DR backups."""
    return failover_manager.get_cluster_status()


@router.post("/failover-test")
def trigger_failover_simulation(
    payload: FailoverTestRequest,
    admin: User = Depends(require_admin)
):
    """Simulate regional failover switch (Admin only)."""
    return failover_manager.trigger_failover_test(target_region=payload.target_region)


class DiscoveryTriggerRequest(BaseModel):
    limit_per_source: int = 15


@router.post("/discover")
def trigger_source_discovery(
    payload: Optional[DiscoveryTriggerRequest] = None,
    caller: User = Depends(get_admin_or_system_caller)
):
    """Trigger job discovery across approved sources (YC, Direct Careers, ATS).
    Idempotent: deduplicates jobs and skips duplicates safely.
    """
    from job_analyzer.discovery import DiscoveryCoordinator
    limit = payload.limit_per_source if payload else 15
    coordinator = DiscoveryCoordinator()
    result = coordinator.run_discovery(limit_per_source=limit)
    return {
        "status": "SUCCESS",
        "total_discovered": result.get("total_discovered", 0),
        "newly_saved": result.get("newly_saved", 0),
        "duplicates_skipped": result.get("duplicates_skipped", 0),
        "quality_rejected": result.get("quality_rejected", 0),
        "saved_jobs": result.get("saved_jobs", [])
    }


class EmergencyPauseRequest(BaseModel):
    reason: str = "Operator triggered emergency pause"


@router.post("/emergency-pause")
def trigger_emergency_pause(
    req: Optional[EmergencyPauseRequest] = None,
    caller: User = Depends(get_admin_or_system_caller)
):
    """Platform-wide emergency pause switch. Immediately halts all autonomous application submissions."""
    from application_engine.safety_gates import GlobalSafetySwitch
    reason = req.reason if req else "Operator triggered emergency pause"
    with get_db() as session:
        GlobalSafetySwitch.trigger_emergency_pause(
            session=session,
            reason=reason,
            triggered_by=caller.email or caller.name or "ADMIN"
        )
    return {
        "status": "EMERGENCY_PAUSED",
        "message": f"Platform-wide submission halted: {reason}",
        "triggered_by": caller.email or caller.name
    }


@router.post("/emergency-resume")
def release_emergency_pause(
    req: Optional[EmergencyPauseRequest] = None,
    caller: User = Depends(get_admin_or_system_caller)
):
    """Release the emergency pause switch, restoring autonomous application submission."""
    from application_engine.safety_gates import GlobalSafetySwitch
    reason = req.reason if req else "Operator released emergency pause"
    with get_db() as session:
        GlobalSafetySwitch.release_emergency_pause(
            session=session,
            reason=reason,
            released_by=caller.email or caller.name or "ADMIN"
        )
    return {
        "status": "RESUMED",
        "message": f"Platform-wide submission restored: {reason}",
        "released_by": caller.email or caller.name
    }


@router.get("/safety-status")
def get_global_safety_status(caller: User = Depends(get_admin_or_system_caller)):
    """Retrieve current platform-wide emergency pause and safety gate status."""
    from application_engine.safety_gates import GlobalSafetySwitch
    with get_db() as session:
        is_paused, reason = GlobalSafetySwitch.is_globally_paused(session)
    return {
        "is_emergency_paused": is_paused,
        "status_detail": reason,
        "global_dry_run_default": settings.dry_run,
        "global_auto_apply_default": settings.auto_apply_enabled
    }



