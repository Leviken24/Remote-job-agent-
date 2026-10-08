"""Master Profile data model and management.

The Master Profile is the single source of truth for all job applications
and resume tailoring. No facts, metrics, or experiences may be hallucinated.
"""

from __future__ import annotations
import json
from pathlib import Path
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, EmailStr


class EducationItem(BaseModel):
    institution: str
    degree: str
    major: Optional[str] = None
    graduation_year: Optional[int] = None
    start_year: Optional[int] = None
    gpa: Optional[str] = None
    relevant_coursework: List[str] = Field(default_factory=list)


class WorkExperienceItem(BaseModel):
    company: str
    role: str
    location: Optional[str] = None
    is_remote: bool = False
    start_date: str
    end_date: Optional[str] = "Present"
    is_current: bool = False
    bullet_points: List[str] = Field(default_factory=list)
    technologies_used: List[str] = Field(default_factory=list)


class FreelanceItem(BaseModel):
    client_or_platform: str
    role: str
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    description: str = ""
    technologies_used: List[str] = Field(default_factory=list)
    deliverables: List[str] = Field(default_factory=list)


class ProjectItem(BaseModel):
    name: str
    description: str
    technologies: List[str] = Field(default_factory=list)
    github_url: Optional[str] = None
    live_url: Optional[str] = None
    highlights: List[str] = Field(default_factory=list)


class CertificationItem(BaseModel):
    name: str
    issuer: str
    issue_date: Optional[str] = None
    expiry_date: Optional[str] = None
    credential_id: Optional[str] = None
    url: Optional[str] = None


class AchievementItem(BaseModel):
    title: str
    organization: Optional[str] = None
    date: Optional[str] = None
    description: str


class SkillsCollection(BaseModel):
    programming_languages: List[str] = Field(default_factory=list)
    frameworks_and_libraries: List[str] = Field(default_factory=list)
    cloud_technologies: List[str] = Field(default_factory=list)
    devops_and_tools: List[str] = Field(default_factory=list)
    cybersecurity_knowledge: List[str] = Field(default_factory=list)
    ai_and_ml: List[str] = Field(default_factory=list)
    databases: List[str] = Field(default_factory=list)
    other_skills: List[str] = Field(default_factory=list)

    def all_skills(self) -> List[str]:
        """Aggregate all distinct skills into a flat list."""
        seen = set()
        out = []
        for cat in [
            self.programming_languages,
            self.frameworks_and_libraries,
            self.cloud_technologies,
            self.devops_and_tools,
            self.cybersecurity_knowledge,
            self.ai_and_ml,
            self.databases,
            self.other_skills,
        ]:
            for s in cat:
                norm = s.strip()
                if norm and norm.lower() not in seen:
                    seen.add(norm.lower())
                    out.append(norm)
        return out


class UserPreferences(BaseModel):
    preferred_job_categories: List[str] = Field(default_factory=lambda: [
        "Software Engineering",
        "AI/ML",
        "Cybersecurity",
        "Cloud",
        "DevOps",
        "DevSecOps",
        "Python/Backend",
        "Full-Stack",
        "AI Automation"
    ])
    preferred_employment_types: List[str] = Field(default_factory=lambda: [
        "Internship",
        "Part-Time",
        "Entry-Level",
        "Contract",
        "Freelance"
    ])
    remote_preference: str = "FULLY_REMOTE_ONLY"
    weekly_hours_available: Optional[int] = 40
    earliest_start_date: Optional[str] = "Immediately"
    authorized_countries: List[str] = Field(default_factory=list)
    security_clearance: Optional[str] = None


class MasterProfileData(BaseModel):
    full_name: str
    email: str
    phone: Optional[str] = None
    location: Optional[str] = None
    portfolio_url: Optional[str] = None
    github_url: Optional[str] = None
    linkedin_url: Optional[str] = None
    summary: Optional[str] = None
    education: List[EducationItem] = Field(default_factory=list)
    skills: SkillsCollection = Field(default_factory=SkillsCollection)
    certifications: List[CertificationItem] = Field(default_factory=list)
    work_experience: List[WorkExperienceItem] = Field(default_factory=list)
    freelance_experience: List[FreelanceItem] = Field(default_factory=list)
    projects: List[ProjectItem] = Field(default_factory=list)
    achievements: List[AchievementItem] = Field(default_factory=list)
    preferences: UserPreferences = Field(default_factory=UserPreferences)
    version: str = "1.0.0"

    def to_json_file(self, file_path: Path) -> None:
        file_path.parent.mkdir(parents=True, exist_ok=True)
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(self.model_dump(), f, indent=2)

    @classmethod
    def from_json_file(cls, file_path: Path) -> MasterProfileData:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return cls.model_validate(data)


class MasterProfileManager:
    """Manages the lifecycle, storage, and validation of the Master Profile."""

    def __init__(self, profile_path: Optional[Path] = None):
        self.profile_path = profile_path or (
            Path(__file__).resolve().parent.parent / "data" / "master_profile.json"
        )
        self.profile: Optional[MasterProfileData] = None
        if self.profile_path.exists():
            self.load()

    def load(self) -> MasterProfileData:
        self.profile = MasterProfileData.from_json_file(self.profile_path)
        return self.profile

    def save(self, profile: MasterProfileData) -> None:
        self.profile = profile
        self.profile.to_json_file(self.profile_path)

    def get_or_create_default(
        self,
        full_name: str = "Candidate",
        email: str = "candidate@example.com"
    ) -> MasterProfileData:
        if self.profile is not None:
            return self.profile

        if self.profile_path.exists():
            return self.load()

        default_data = MasterProfileData(
            full_name=full_name,
            email=email,
            summary="Driven software engineer specializing in backend systems, AI automation, and cloud infrastructure.",
            skills=SkillsCollection(
                programming_languages=["Python", "JavaScript", "TypeScript", "SQL"],
                frameworks_and_libraries=["FastAPI", "Flask", "React", "Node.js"],
                cloud_technologies=["AWS", "Docker"],
                devops_and_tools=["Git", "GitHub Actions", "Linux"],
                cybersecurity_knowledge=["OWASP Top 10", "OAuth2", "JWT", "Basic Network Security"],
                ai_and_ml=["LangChain", "Ollama", "Prompt Engineering", "RAG"],
                databases=["PostgreSQL", "SQLite", "MongoDB"]
            )
        )
        self.save(default_data)
        return default_data
