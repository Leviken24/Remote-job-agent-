"""Authentication API router: Register, Login, Current User."""

from __future__ import annotations
from typing import Optional
import re
from pydantic import BaseModel, field_validator
from fastapi import APIRouter, HTTPException, status, Depends
from sqlalchemy.orm import Session

from database.connection import get_db
from database.models import User, UserProfile, UserPreferences, SystemEvent
from backend.security import hash_password, verify_password, create_access_token
from backend.auth_deps import get_current_user

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


class RegisterRequest(BaseModel):
    email: str
    password: str
    name: str

    @field_validator("email")
    @classmethod
    def validate_email_format(cls, v: str) -> str:
        v = v.strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", v):
            raise ValueError("Invalid email format")
        return v


class LoginRequest(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def validate_email_format(cls, v: str) -> str:
        v = v.strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", v):
            raise ValueError("Invalid email format")
        return v


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    email: str
    name: str
    role: str
    is_onboarded: bool


@router.post("/register", response_model=AuthResponse)
def register_user(req: RegisterRequest):
    """Register a new user account with isolated profile and default preferences."""
    if len(req.password) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 8 characters long"
        )

    with get_db() as session:
        existing = session.query(User).filter_by(email=req.email.lower()).first()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="An account with this email already exists"
            )

        hashed = hash_password(req.password)
        new_user = User(
            email=req.email.lower(),
            password_hash=hashed,
            name=req.name,
            role="user",
            is_active=True,
            is_onboarded=False
        )
        session.add(new_user)
        session.flush()

        # Initialize UserProfile
        profile = UserProfile(
            user_id=new_user.id,
            full_name=req.name,
            email=req.email.lower(),
            education_json=[],
            skills_json={},
            work_experience_json=[],
            projects_json=[],
            certifications_json=[],
            achievements_json=[]
        )
        session.add(profile)

        # Initialize UserPreferences with safe defaults
        preferences = UserPreferences(
            user_id=new_user.id,
            remote_only=True,
            auto_apply_enabled=False,
            dry_run=True,
            min_match_score=60.0,
            high_priority_threshold=80.0
        )
        session.add(preferences)

        # Audit event
        event = SystemEvent(
            user_id=new_user.id,
            event_type="REGISTER",
            description=f"User {req.email} registered"
        )
        session.add(event)
        session.commit()

        token = create_access_token(user_id=new_user.id, email=new_user.email, role=new_user.role)

        return AuthResponse(
            access_token=token,
            user_id=new_user.id,
            email=new_user.email,
            name=new_user.name,
            role=new_user.role,
            is_onboarded=new_user.is_onboarded
        )


@router.post("/login", response_model=AuthResponse)
def login_user(req: LoginRequest):
    """Authenticate user with email and password."""
    with get_db() as session:
        user = session.query(User).filter_by(email=req.email.lower()).first()
        if not user or not verify_password(req.password, user.password_hash):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password"
            )

        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Account is deactivated"
            )

        # Audit event
        event = SystemEvent(
            user_id=user.id,
            event_type="LOGIN",
            description=f"User {user.email} logged in"
        )
        session.add(event)
        session.commit()

        token = create_access_token(user_id=user.id, email=user.email, role=user.role)

        return AuthResponse(
            access_token=token,
            user_id=user.id,
            email=user.email,
            name=user.name,
            role=user.role,
            is_onboarded=user.is_onboarded
        )


@router.get("/me")
def get_me(current_user: User = Depends(get_current_user)):
    """Retrieve currently authenticated user profile."""
    return {
        "user_id": current_user.id,
        "email": current_user.email,
        "name": current_user.name,
        "role": current_user.role,
        "plan_id": current_user.plan_id,
        "is_onboarded": current_user.is_onboarded
    }


@router.get("/dev-token", response_model=AuthResponse)
def get_dev_token():
    """Retrieve or generate access token for local dashboard development/demo session."""
    with get_db() as session:
        user = session.query(User).first()
        if not user:
            raise HTTPException(status_code=404, detail="No user found in database")
        token = create_access_token(user_id=user.id, email=user.email, role=user.role)
        return AuthResponse(
            access_token=token,
            user_id=user.id,
            email=user.email,
            name=user.name,
            role=user.role,
            is_onboarded=user.is_onboarded
        )

