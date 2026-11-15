"""Production Multi-User Relational Database Schema.

Supports SQLite (local dev) and PostgreSQL / Supabase (production).
Enforces user isolation, shared canonical global jobs, audit logging,
and source health monitoring.
"""

from __future__ import annotations
import uuid
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List
from sqlalchemy import (
    Column,
    String,
    Text,
    Float,
    Boolean,
    DateTime,
    ForeignKey,
    JSON,
    Integer,
    Index,
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


def generate_uuid() -> str:
    return str(uuid.uuid4())


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


# ==============================================================================
# 1. USERS & ACCESS CONTROL
# ==============================================================================

class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    name = Column(String(255), nullable=False)
    role = Column(String(50), default="user", index=True)  # "user", "coach", "admin"
    org_id = Column(String(50), nullable=True, index=True)  # Organization / tenant ID
    telegram_chat_id = Column(String(100), nullable=True, unique=True, index=True)  # Authorized Telegram Chat ID
    plan_id = Column(String(50), default="free", index=True)  # "free", "pro", "premium"
    is_active = Column(Boolean, default=True, index=True)
    is_onboarded = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    # Relationships
    profile = relationship("UserProfile", back_populates="user", uselist=False, cascade="all, delete-orphan")
    preferences = relationship("UserPreferences", back_populates="user", uselist=False, cascade="all, delete-orphan")
    resumes = relationship("Resume", back_populates="user", cascade="all, delete-orphan")
    resume_versions = relationship("ResumeVersion", back_populates="user", cascade="all, delete-orphan")
    job_matches = relationship("UserJobMatch", back_populates="user", cascade="all, delete-orphan")
    applications = relationship("Application", back_populates="user", cascade="all, delete-orphan")
    notifications = relationship("Notification", back_populates="user", cascade="all, delete-orphan")
    audit_logs = relationship("SystemEvent", back_populates="user")


class Organization(Base):
    __tablename__ = "organizations"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    name = Column(String(255), nullable=False)
    slug = Column(String(100), unique=True, nullable=False, index=True)
    tier = Column(String(50), default="enterprise")  # "starter", "team", "enterprise"
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utc_now)


class CoachAssignment(Base):
    __tablename__ = "coach_assignments"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    coach_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    candidate_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    assigned_at = Column(DateTime, default=utc_now)
    notes = Column(Text, nullable=True)


class UserProfile(Base):
    __tablename__ = "user_profiles"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False, unique=True, index=True)
    full_name = Column(String(255), nullable=False)
    email = Column(String(255), nullable=False)
    phone = Column(String(50), nullable=True)
    location = Column(String(255), nullable=True)
    linkedin_url = Column(String(512), nullable=True)
    github_url = Column(String(512), nullable=True)
    portfolio_url = Column(String(512), nullable=True)
    summary = Column(Text, nullable=True)
    
    # Structured resume profile sections
    education_json = Column(JSON, default=list)
    skills_json = Column(JSON, default=dict)
    work_experience_json = Column(JSON, default=list)
    freelance_experience_json = Column(JSON, default=list)
    projects_json = Column(JSON, default=list)
    certifications_json = Column(JSON, default=list)
    achievements_json = Column(JSON, default=list)
    
    version = Column(String(50), default="1.0.0")
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    user = relationship("User", back_populates="profile")


class UserPreferences(Base):
    __tablename__ = "user_preferences"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False, unique=True, index=True)
    
    # Remote Hard-Gate & Automation Preferences
    remote_only = Column(Boolean, default=True, index=True)  # Mandatory default
    auto_apply_enabled = Column(Boolean, default=False, index=True)  # Mandatory default
    dry_run = Column(Boolean, default=True, index=True)  # Mandatory default
    
    min_match_score = Column(Float, default=60.0)
    high_priority_threshold = Column(Float, default=80.0)
    
    preferred_categories_json = Column(JSON, default=lambda: [
        "Software Engineering", "AI/ML", "Cybersecurity", "Cloud",
        "DevOps", "DevSecOps", "Python/Backend", "Full-Stack", "AI Automation"
    ])
    preferred_employment_types_json = Column(JSON, default=lambda: [
        "Internship", "Part-Time", "Entry-Level", "Contract"
    ])
    authorized_countries_json = Column(JSON, default=list)
    timezone_preference = Column(String(100), default="Flexible")
    
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    user = relationship("User", back_populates="preferences")


# ==============================================================================
# 2. RESUMES & VERSIONED TAILORING
# ==============================================================================

class Resume(Base):
    __tablename__ = "resumes"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    file_path = Column(String(1024), nullable=False)
    original_filename = Column(String(255), nullable=False)
    file_format = Column(String(10), nullable=False)  # pdf, doc, docx
    file_hash = Column(String(64), nullable=False, index=True)  # sha256 checksum
    parsed_data_json = Column(JSON, nullable=True)
    is_primary = Column(Boolean, default=True)
    is_private = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utc_now)

    user = relationship("User", back_populates="resumes")
    resume_versions = relationship("ResumeVersion", back_populates="source_resume")


class ResumeVersion(Base):
    __tablename__ = "resume_versions"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    job_id = Column(String(36), ForeignKey("jobs.job_id"), nullable=True, index=True)
    source_resume_id = Column(String(36), ForeignKey("resumes.id"), nullable=True, index=True)
    
    version_tag = Column(String(50), unique=True, nullable=False, index=True)  # RESUME-2026-001
    file_path = Column(String(1024), nullable=False)
    file_format = Column(String(10), default="pdf")
    file_hash = Column(String(64), nullable=True)  # sha256 checksum of generated artifact
    tailored_markdown = Column(Text, nullable=True)
    tailored_content_json = Column(JSON, nullable=False)
    changes_summary = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    user = relationship("User", back_populates="resume_versions")
    job = relationship("Job", back_populates="resume_versions")
    source_resume = relationship("Resume", back_populates="resume_versions")
    applications = relationship("Application", back_populates="resume_version")


# ==============================================================================
# 3. GLOBAL SHARED JOBS & SOURCES
# ==============================================================================

class JobSource(Base):
    __tablename__ = "job_sources"

    id = Column(String(100), primary_key=True)  # e.g., yc-workatastartup
    name = Column(String(255), nullable=False)
    base_url = Column(String(1024), nullable=False)
    source_type = Column(String(100), nullable=False)
    trust_level = Column(String(50), default="HIGH")  # HIGH, MEDIUM, UNVERIFIED
    enabled = Column(Boolean, default=True, index=True)
    remote_support = Column(Boolean, default=True)
    discovery_method = Column(String(50), default="SCRAPE")  # API, RSS, SCRAPE
    verification_method = Column(String(50), default="AUTOMATED")
    allowed_categories_json = Column(JSON, default=list)
    created_at = Column(DateTime, default=utc_now)

    @property
    def url(self) -> str:
        return self.base_url

    references = relationship("JobSourceReference", back_populates="source")
    health = relationship("SourceHealth", back_populates="source", uselist=False)


class Job(Base):
    __tablename__ = "jobs"

    job_id = Column(String(36), primary_key=True, default=generate_uuid)
    company = Column(String(255), nullable=False, index=True)
    role = Column(String(255), nullable=False, index=True)
    normalized_title = Column(String(255), nullable=True, index=True)
    description = Column(Text, nullable=False)
    
    # Primary canonical links
    source = Column(String(100), nullable=False, index=True)
    source_url = Column(String(1024), nullable=True)
    job_url = Column(String(1024), nullable=False, unique=True, index=True)
    application_url = Column(String(1024), nullable=True, index=True)

    # Remote Hard-Gate Fields
    # Values: FULLY_REMOTE, REMOTE_INTERNSHIP, REMOTE_PART_TIME, REMOTE_CONTRACT, HYBRID, ONSITE, UNKNOWN
    remote_status = Column(String(50), default="UNKNOWN", index=True)
    remote_confidence = Column(Float, default=0.0)
    geographic_restriction = Column(String(255), default="UNKNOWN")

    # Legitimacy Verification Fields
    # Values: VERIFIED, PARTIALLY_VERIFIED, SUSPICIOUS, REJECTED, UNKNOWN
    legitimacy_status = Column(String(50), default="UNKNOWN", index=True)
    legitimacy_confidence = Column(Float, default=0.0)

    # Backward-compatible baseline match score
    match_score = Column(Float, default=0.0)

    date_found = Column(DateTime, default=utc_now, index=True)
    date_posted = Column(String(100), nullable=True)
    status = Column(String(50), default="DISCOVERED", index=True)
    is_test_data = Column(Boolean, default=False, index=True)  # Clear separation of test fixtures

    # Relationships
    source_references = relationship("JobSourceReference", back_populates="job", cascade="all, delete-orphan")
    analysis = relationship("JobAnalysis", back_populates="job", uselist=False, cascade="all, delete-orphan")
    verification_records = relationship("VerificationRecord", back_populates="job", cascade="all, delete-orphan")
    user_matches = relationship("UserJobMatch", back_populates="job", cascade="all, delete-orphan")
    resume_versions = relationship("ResumeVersion", back_populates="job")
    applications = relationship("Application", back_populates="job")


class JobSourceReference(Base):
    __tablename__ = "job_source_references"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    job_id = Column(String(36), ForeignKey("jobs.job_id"), nullable=False, index=True)
    source_id = Column(String(100), ForeignKey("job_sources.id"), nullable=False, index=True)
    external_job_id = Column(String(255), nullable=True, index=True)
    source_url = Column(String(1024), nullable=True)
    job_url = Column(String(1024), nullable=False)
    application_url = Column(String(1024), nullable=True)
    raw_payload_json = Column(JSON, default=dict)
    discovered_at = Column(DateTime, default=utc_now)

    job = relationship("Job", back_populates="source_references")
    source = relationship("JobSource", back_populates="references")


class JobAnalysis(Base):
    __tablename__ = "job_analysis"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    job_id = Column(String(36), ForeignKey("jobs.job_id"), nullable=False, unique=True, index=True)
    technical_domains_json = Column(JSON, default=list)
    required_skills_json = Column(JSON, default=list)
    preferred_skills_json = Column(JSON, default=list)
    seniority_level = Column(String(50), default="Entry-Level")
    summary = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    job = relationship("Job", back_populates="analysis")


# ==============================================================================
# 4. USER-SPECIFIC JOB MATCHING & APPLICATIONS
# ==============================================================================

class UserJobMatch(Base):
    __tablename__ = "user_job_matches"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    job_id = Column(String(36), ForeignKey("jobs.job_id"), nullable=False, index=True)
    
    overall_match_score = Column(Float, nullable=False, index=True)
    technical_match_score = Column(Float, nullable=False)
    experience_match_score = Column(Float, nullable=False)
    education_match_score = Column(Float, nullable=False)
    project_match_score = Column(Float, nullable=False)
    domain_match_score = Column(Float, default=0.0)
    role_preference_score = Column(Float, default=0.0)
    
    eligibility_status = Column(String(50), nullable=False)  # ELIGIBLE, INELIGIBLE, REQUIRES_REVIEW
    matched_skills_json = Column(JSON, default=list)
    missing_skills_json = Column(JSON, default=list)
    strong_matches_json = Column(JSON, default=list)
    weak_matches_json = Column(JSON, default=list)
    reasoning = Column(Text, nullable=True)
    calculated_at = Column(DateTime, default=utc_now)

    user = relationship("User", back_populates="job_matches")
    job = relationship("Job", back_populates="user_matches")


class Application(Base):
    __tablename__ = "applications"

    application_id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    job_id = Column(String(36), ForeignKey("jobs.job_id"), nullable=False, index=True)
    resume_version_id = Column(String(36), ForeignKey("resume_versions.id"), nullable=True, index=True)
    
    application_date = Column(DateTime, default=utc_now)
    # Statuses: PREPARED, SUBMITTED, INTERVIEW, REJECTED, WITHDRAWN, OFFER, PAUSED_USER_INPUT_REQUIRED, FAILED
    status = Column(String(50), default="PREPARED", index=True)
    is_dry_run = Column(Boolean, default=True, index=True)
    confirmation = Column(Text, nullable=True)
    questions_answered_json = Column(JSON, default=list)
    paused_reason = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    user = relationship("User", back_populates="applications")
    job = relationship("Job", back_populates="applications")
    resume_version = relationship("ResumeVersion", back_populates="applications")
    events = relationship("ApplicationEvent", back_populates="application", cascade="all, delete-orphan")


class ApplicationEvent(Base):
    __tablename__ = "application_events"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    application_id = Column(String(36), ForeignKey("applications.application_id"), nullable=False, index=True)
    event_type = Column(String(100), nullable=False)  # FORM_OPENED, QUESTION_PAUSED, RESUME_UPLOADED, SUBMITTED, etc.
    description = Column(Text, nullable=False)
    payload_json = Column(JSON, default=dict)
    timestamp = Column(DateTime, default=utc_now)

    application = relationship("Application", back_populates="events")


class VerificationRecord(Base):
    __tablename__ = "verification_records"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    job_id = Column(String(36), ForeignKey("jobs.job_id"), nullable=False, index=True)
    source_url = Column(String(1024), nullable=True)
    company_url = Column(String(1024), nullable=True)
    job_url = Column(String(1024), nullable=False)
    application_url = Column(String(1024), nullable=True)
    source_type = Column(String(100), nullable=True)
    company_domain = Column(String(255), nullable=True)
    application_domain = Column(String(255), nullable=True)
    
    # Values: VERIFIED, PARTIALLY_VERIFIED, SUSPICIOUS, REJECTED, UNKNOWN
    verification_status = Column(String(50), default="UNKNOWN")
    verification_confidence = Column(Float, default=0.0)
    evidence_json = Column(JSON, default=dict)
    verification_evidence_json = Column(JSON, default=dict)
    verified_at = Column(DateTime, default=utc_now)

    job = relationship("Job", back_populates="verification_records")


# ==============================================================================
# 5. PLATFORM OPERATIONS: NOTIFICATIONS, HEALTH, AUDIT, AI USAGE
# ==============================================================================

class Notification(Base):
    __tablename__ = "notifications"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    notification_type = Column(String(50), nullable=False)  # HIGH_MATCH, APPLICATION_PAUSED, SUBMISSION_SUCCESS, ERROR
    title = Column(String(255), nullable=False)
    message = Column(Text, nullable=False)
    payload_json = Column(JSON, default=dict)
    is_read = Column(Boolean, default=False, index=True)
    created_at = Column(DateTime, default=utc_now)

    user = relationship("User", back_populates="notifications")


class SystemEvent(Base):
    __tablename__ = "system_events"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    event_type = Column(String(100), nullable=False, index=True)  # LOGIN, UPLOAD_RESUME, JOB_DISCOVERED, PAUSED_QUESTION
    description = Column(Text, nullable=False)
    ip_address = Column(String(45), nullable=True)
    user_agent = Column(String(255), nullable=True)
    payload_json = Column(JSON, default=dict)
    timestamp = Column(DateTime, default=utc_now, index=True)

    user = relationship("User", back_populates="audit_logs")


class SourceHealth(Base):
    __tablename__ = "source_health"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    source_id = Column(String(100), ForeignKey("job_sources.id"), nullable=False, unique=True, index=True)
    last_successful_run = Column(DateTime, nullable=True)
    last_failure = Column(DateTime, nullable=True)
    jobs_discovered = Column(Integer, default=0)
    jobs_rejected = Column(Integer, default=0)
    http_errors = Column(Integer, default=0)
    avg_response_time_ms = Column(Float, default=0.0)
    is_healthy = Column(Boolean, default=True, index=True)
    error_message = Column(Text, nullable=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    source = relationship("JobSource", back_populates="health")


class AIUsage(Base):
    __tablename__ = "ai_usage"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    operation_type = Column(String(50), nullable=False)  # PARSE_RESUME, ANALYZE_JOB, MATCH_JOB, TAILOR_RESUME
    provider = Column(String(50), default="ollama")
    model = Column(String(100), default="llama3.2:latest")
    prompt_tokens = Column(Integer, default=0)
    completion_tokens = Column(Integer, default=0)
    latency_ms = Column(Integer, default=0)
    cached = Column(Boolean, default=False)
    timestamp = Column(DateTime, default=utc_now, index=True)


# Backward compatibility aliases
MasterProfile = UserProfile
