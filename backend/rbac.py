"""Multi-Tenant Role-Based Access Control (RBAC) & Team Permissions.

Defines roles, dependency enforcers, and multi-tenant scoping rules for:
- Candidates (job seekers)
- Coaches (career advisors / team leads)
- Admins (tenant / system administrators)
"""

from __future__ import annotations
from typing import List, Set, Optional
from fastapi import HTTPException, status, Depends
from sqlalchemy.orm import Session

from database.connection import get_db
from database.models import User, CoachAssignment, Organization
from backend.auth_deps import get_current_user

# ==============================================================================
# ROLES & PERMISSION CONSTANTS
# ==============================================================================

ROLE_USER = "user"
ROLE_CANDIDATE = "user"  # Synonym
ROLE_COACH = "coach"
ROLE_ADMIN = "admin"

ALL_ROLES: Set[str] = {ROLE_USER, ROLE_COACH, ROLE_ADMIN}


# ==============================================================================
# FASTAPI ROLE DEPENDENCY FACTORIES
# ==============================================================================

def require_roles(*allowed_roles: str):
    """FastAPI dependency to restrict endpoints to specific user roles.
    
    Usage:
        @router.get("/admin/metrics", dependencies=[Depends(require_roles("admin"))])
        def get_metrics(...):
    """
    def _role_checker(current_user: User = Depends(get_current_user)) -> User:
        user_role = getattr(current_user, "role", ROLE_USER) or ROLE_USER
        if user_role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access forbidden: requires one of {list(allowed_roles)}, current role is '{user_role}'"
            )
        return current_user

    return _role_checker


require_admin = require_roles(ROLE_ADMIN)
require_coach_or_admin = require_roles(ROLE_COACH, ROLE_ADMIN)


# ==============================================================================
# MULTI-TENANT & CANDIDATE ACCESS CHECKERS
# ==============================================================================

def can_access_candidate(actor: User, candidate_id: str, session: Session) -> bool:
    """Check if the given actor is authorized to inspect or manage candidate data.
    
    Rules:
    1. Candidate accessing their own data -> ALLOWED
    2. Tenant/System Admin -> ALLOWED
    3. Coach accessing candidate:
       - ALLOWED if assigned via CoachAssignment
       - ALLOWED if both belong to the same Organization (actor.org_id == candidate.org_id != None)
    4. Otherwise -> DENIED
    """
    if actor.id == candidate_id:
        return True

    if actor.role == ROLE_ADMIN:
        return True

    if actor.role == ROLE_COACH:
        # Check direct coach assignment
        assignment = session.query(CoachAssignment).filter_by(
            coach_id=actor.id,
            candidate_id=candidate_id
        ).first()
        if assignment:
            return True

        # Check organization tenancy match
        if actor.org_id:
            candidate = session.query(User).filter_by(id=candidate_id).first()
            if candidate and candidate.org_id and candidate.org_id == actor.org_id:
                return True

    return False


def assert_candidate_access(actor: User, candidate_id: str, session: Session) -> None:
    """Raise HTTP 403 if actor is unauthorized to access candidate data."""
    if not can_access_candidate(actor, candidate_id, session):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: You do not have permission to access or manage this candidate's profile and applications."
        )
