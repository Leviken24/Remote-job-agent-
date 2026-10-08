"""Take-Home Technical Assessment & Code Challenge Analyzer.

Deconstructs engineering assignments, outlines required architectural deliverables,
scaffolds test plans, and aligns design choices with candidate core competencies.
"""

from __future__ import annotations
import re
from typing import Dict, Any, List, Optional
from pydantic import BaseModel


class TakeHomeScaffolding(BaseModel):
    directory_structure: List[str]
    suggested_endpoints: List[str]
    suggested_models: List[str]
    testing_strategy: List[str]


class TakeHomeAnalysisReport(BaseModel):
    assignment_title: str
    estimated_effort_hours: int
    core_requirements: List[str]
    bonus_expectations: List[str]
    recommended_tech_stack: List[str]
    scaffolding: TakeHomeScaffolding
    senior_reviewer_rubric: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return self.model_dump()


class AssessmentAnalyzer:
    """Deconstructs assignment prompts into structured engineering implementation plans."""

    REQUIREMENT_PATTERNS = [
        re.compile(r"[-*]\s*(must\s+have|implement|build|create|design|support)\s+([^\n.]+)", re.I),
        re.compile(r"\b(endpoint|route|api|functionality)\b:\s*([^\n.]+)", re.I)
    ]

    BONUS_PATTERNS = [
        re.compile(r"\b(bonus|nice\s+to\s+have|optional|extra\s+credit)\b[:\-]?\s*([^\n.]+)", re.I)
    ]

    def analyze_prompt(
        self,
        prompt_text: str,
        candidate_skills: List[str]
    ) -> TakeHomeAnalysisReport:
        """Analyze assignment prompt and output blueprint and architectural breakdown."""
        text = prompt_text.strip()
        lines = text.splitlines()

        # 1. Identify Core Requirements
        core_reqs: List[str] = []
        for line in lines:
            if any(p.search(line) for p in self.REQUIREMENT_PATTERNS):
                clean_line = line.strip(" -*#\t")
                if len(clean_line) > 10 and not any(b.search(clean_line) for b in self.BONUS_PATTERNS):
                    core_reqs.append(clean_line)

        if not core_reqs:
            core_reqs = [
                "Build functional REST API fulfilling problem statement",
                "Implement database schema with primary key relations",
                "Ensure robust input validation and error responses",
                "Include unit and integration test suite"
            ]

        # 2. Identify Bonus / Extra Credit
        bonus_reqs: List[str] = []
        for line in lines:
            if any(b.search(line) for b in self.BONUS_PATTERNS):
                clean_line = line.strip(" -*#\t")
                if len(clean_line) > 10:
                    bonus_reqs.append(clean_line)

        if not bonus_reqs:
            bonus_reqs = [
                "Containerize application using multi-stage Dockerfile and docker-compose",
                "Add automated GitHub Actions CI workflow running linters and tests",
                "Implement distributed caching for read-heavy operations"
            ]

        # 3. Stack selection grounded in candidate skills
        recommended_stack: List[str] = []
        for s in ["Python", "FastAPI", "PostgreSQL", "SQLAlchemy", "Docker", "Pytest", "Redis"]:
            if any(s.lower() == cs.lower() for cs in candidate_skills):
                recommended_stack.append(s)
            elif s in ["Pytest", "Docker"]:
                recommended_stack.append(s)

        # 4. Scaffolding Blueprint
        scaffolding = TakeHomeScaffolding(
            directory_structure=[
                "app/main.py",
                "app/models.py",
                "app/schemas.py",
                "app/routes/",
                "tests/test_api.py",
                "Dockerfile",
                "docker-compose.yml",
                "README.md"
            ],
            suggested_endpoints=[
                "GET /api/v1/health",
                "POST /api/v1/resources",
                "GET /api/v1/resources/{id}",
                "PUT /api/v1/resources/{id}"
            ],
            suggested_models=["ResourceModel", "AuditLogModel"],
            testing_strategy=[
                "100% route coverage using FastAPI TestClient and isolated SQLite in-memory DB",
                "Adversarial tests for malformed payload handling and missing parameters",
                "Deterministic mock fixtures for external services"
            ]
        )

        rubric = [
            "Correctness: Every requirement executed accurately with zero uncaught 500 errors",
            "Code Quality: Modular structure, type annotations, and clean separation of concerns",
            "Testing: Automated tests demonstrating deterministic verification",
            "Documentation: Clear README with 1-command startup instructions (`docker compose up`)"
        ]

        title = lines[0].strip(" #*") if lines else "Engineering Take-Home Challenge"

        return TakeHomeAnalysisReport(
            assignment_title=title[:80],
            estimated_effort_hours=4,
            core_requirements=core_reqs[:6],
            bonus_expectations=bonus_reqs[:4],
            recommended_tech_stack=recommended_stack,
            scaffolding=scaffolding,
            senior_reviewer_rubric=rubric
        )
