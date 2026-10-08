"""Data models for job discovery, quality evaluation, and deduplication."""

from __future__ import annotations
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field


class RawJob(BaseModel):
    """Raw opportunity discovered from an approved job source."""
    company: str
    role: str
    description: str
    source_id: str
    source_url: str
    job_url: str
    application_url: Optional[str] = None
    location_raw: Optional[str] = None
    remote_status_hint: Optional[str] = None
    date_posted: Optional[str] = None
    categories: List[str] = Field(default_factory=list)
    raw_metadata: Dict[str, Any] = Field(default_factory=dict)


class DeduplicationResult(BaseModel):
    """Result of multi-factor deduplication check."""
    is_duplicate: bool
    duplicate_type: Optional[str] = None  # EXACT_JOB_URL, EXACT_APP_URL, COMPANY_ROLE_SIMILAR, REPOST
    existing_job_id: Optional[str] = None
    confidence: float = 0.0
    details: str = ""


class QualityCheckResult(BaseModel):
    """Result of the initial job quality and sanity filter."""
    is_acceptable: bool
    quality_score: float = 1.0  # 0.0 to 1.0
    rejection_reasons: List[str] = Field(default_factory=list)
    flags: List[str] = Field(default_factory=list)
