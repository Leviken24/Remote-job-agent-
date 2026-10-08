"""GitHub Repository & Portfolio Deep-Scan Project Recommender.

Scans candidate projects/repositories, scores technological and architectural relevance
against target job specifications, and recommends the highest-impact projects to highlight.
"""

from __future__ import annotations
import re
from typing import Dict, Any, List, Optional
from pydantic import BaseModel


class CandidateProject(BaseModel):
    title: str
    description: str
    technologies: List[str]
    repo_url: Optional[str] = None
    live_url: Optional[str] = None
    has_tests: bool = True
    has_ci_cd: bool = False


class ProjectRecommendation(BaseModel):
    project: CandidateProject
    relevance_score: float  # 0 to 100
    matched_skills: List[str]
    why_recommended: str
    application_talking_point: str


class ProjectRecommenderResult(BaseModel):
    job_id: str
    role: str
    company: str
    top_recommendations: List[ProjectRecommendation]
    total_evaluated_projects: int

    def to_dict(self) -> Dict[str, Any]:
        return self.model_dump()


class ProjectRecommender:
    """Matches and ranks candidate portfolio repositories against job descriptions."""

    def score_project_relevance(
        self,
        project: CandidateProject,
        job_description: str,
        job_skills: List[str]
    ) -> ProjectRecommendation:
        """Score an individual candidate project against job description demands."""
        desc_lower = job_description.lower()
        proj_text = f"{project.title} {project.description} {' '.join(project.technologies)}".lower()

        # 1. Matched skills
        matched: List[str] = []
        for tech in project.technologies:
            if tech.lower() in desc_lower or any(tech.lower() == js.lower() for js in job_skills):
                matched.append(tech)

        # 2. Score calculation
        # Skill coverage
        skill_score = min(70.0, len(matched) * 17.5)

        # Quality boosts
        quality_score = 0.0
        if project.has_tests:
            quality_score += 15.0
        if project.has_ci_cd:
            quality_score += 10.0
        if project.live_url:
            quality_score += 5.0

        total_score = round(min(100.0, skill_score + quality_score), 1)

        why = f"Demonstrates proven proficiency with {', '.join(matched[:3])} in production." if matched else "Demonstrates sound software architecture and engineering discipline."
        talking_pt = (
            f"In '{project.title}', I utilized {', '.join(project.technologies[:3])} to solve similar challenges "
            f"in high-reliability software environments, featuring automated testing and resilient architectures."
        )

        return ProjectRecommendation(
            project=project,
            relevance_score=total_score,
            matched_skills=matched,
            why_recommended=why,
            application_talking_point=talking_pt
        )

    def recommend_top_projects(
        self,
        job_id: str,
        role: str,
        company: str,
        job_description: str,
        candidate_projects: List[CandidateProject],
        job_skills: Optional[List[str]] = None,
        top_n: int = 2
    ) -> ProjectRecommenderResult:
        """Rank all candidate projects and return the top N most relevant recommendations."""
        skills = job_skills or []
        scored: List[ProjectRecommendation] = []

        for p in candidate_projects:
            rec = self.score_project_relevance(p, job_description, skills)
            scored.append(rec)

        # Sort descending by relevance score
        scored.sort(key=lambda r: r.relevance_score, reverse=True)
        top = scored[:top_n]

        return ProjectRecommenderResult(
            job_id=job_id,
            role=role,
            company=company,
            top_recommendations=top,
            total_evaluated_projects=len(candidate_projects)
        )
