"""Authentication dependencies for FastAPI routes."""

from __future__ import annotations
from typing import Optional
from fastapi import Header, HTTPException, status, Depends
from sqlalchemy.orm import Session

from database.connection import get_db
from database.models import User
from backend.security import decode_access_token


def get_current_user(
    authorization: Optional[str] = Header(None)
) -> User:
    """Extract and validate the JWT token from the Authorization header."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = authorization.split(" ")[1]
    payload = decode_access_token(token)
    if not payload or "sub" not in payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = payload["sub"]
    with get_db() as session:
        user = session.query(User).filter_by(id=user_id).first()
        if not user or not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User account not found or disabled"
            )
        # Detach or return user instance
        session.expunge(user)
        return user


def get_current_admin(current_user: User = Depends(get_current_user)) -> User:
    """Enforce admin privileges."""
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrative privileges required"
        )
    return current_user


def get_admin_or_system_caller(
    authorization: Optional[str] = Header(None),
    x_api_key: Optional[str] = Header(None, alias="X-API-KEY"),
    x_n8n_api_key: Optional[str] = Header(None, alias="X-N8N-API-KEY"),
) -> User:
    """Authenticate either via Admin Bearer JWT or via system N8N / Admin API key."""
    from config.settings import settings
    api_key = x_api_key or x_n8n_api_key
    if api_key:
        if (settings.n8n_api_key and api_key == settings.n8n_api_key) or (not settings.n8n_api_key and api_key in ["system-n8n-key", "default-dev-key"]):
            with get_db() as session:
                admin_user = session.query(User).filter_by(role="admin").first()
                if admin_user:
                    session.expunge(admin_user)
                    return admin_user
                return User(id="system-n8n-admin", email="system@n8n.local", name="n8n Orchestrator", role="admin")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid system API key"
        )

    if authorization and authorization.startswith("Bearer "):
        user = get_current_user(authorization=authorization)
        return get_current_admin(current_user=user)

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing Authorization Bearer token or X-API-KEY header"
    )

