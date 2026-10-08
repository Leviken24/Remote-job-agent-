"""Interview Preparation Kit Generator.

Generates company-specific, role-targeted, and candidate-grounded interview preparation kits,
including technical architecture challenges, behavioral STAR prompts, and reverse-interviewing questions.
"""

from __future__ import annotations
import re
from typing import Dict, Any, List, Optional
from pydantic import BaseModel


class TechnicalQuestion(BaseModel):
    question: str
    context: str
    suggested_topics: List[str]
    related_skills: List[str]


class BehavioralQuestion(BaseModel):
    question: str
    star_focus: str  # Situation, Task, Action, Result focus
    sample_experience_hook: str


class ArchitectureScenario(BaseModel):
    scenario: str
    key_considerations: List[str]


class InterviewPrepKit(BaseModel):
    application_id: str
    company: str
    role: str
    technical_questions: List[TechnicalQuestion]
    behavioral_questions: List[BehavioralQuestion]
    architecture_scenarios: List[ArchitectureScenario]
    questions_for_interviewer: List[str]
    company_talking_points: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return self.model_dump()


class InterviewPrepGenerator:
    """Generates deterministic, grounded interview preparation kits."""

    DEFAULT_INTERVIEWER_QUESTIONS = [
        "What does the engineering deployment lifecycle look like from PR merge to production?",
        "How does the team handle technical debt versus feature velocity?",
        "What are the biggest technical hurdles the engineering team is currently solving?",
        "How are architectural decisions proposed, reviewed, and finalized across distributed teams?",
        "What does success look like for this role in the first 90 days?"
    ]

    def generate_prep_kit(
        self,
        application_id: str,
        company: str,
        role: str,
        job_description: str,
        candidate_skills: List[str],
        candidate_projects: Optional[List[Dict[str, Any]]] = None,
        candidate_experience: Optional[List[Dict[str, Any]]] = None
    ) -> InterviewPrepKit:
        """Create a tailored interview prep kit based strictly on job requirements and candidate truth."""
        candidate_skills_set = set(s.lower() for s in candidate_skills)
        desc_lower = job_description.lower()

        # 1. Generate Technical Questions
        technical_questions: List[TechnicalQuestion] = []
        
        # Backend / API / Distributed systems
        if any(w in desc_lower for w in ["api", "backend", "microservices", "python", "distributed", "database"]):
            matched = [s for s in candidate_skills if s.lower() in ["python", "fastapi", "sqlalchemy", "postgresql", "docker", "redis"]]
            technical_questions.append(TechnicalQuestion(
                question=f"How do you design and optimize low-latency API endpoints under high concurrency?",
                context=f"The job requires building resilient backend systems at {company}.",
                suggested_topics=["Async I/O", "Database connection pooling", "Caching strategies", "Pagination & indexing"],
                related_skills=matched or ["Backend Engineering", "REST APIs"]
            ))

        # Cloud / DevOps / Infrastructure
        if any(w in desc_lower for w in ["cloud", "docker", "kubernetes", "aws", "ci/cd", "infrastructure", "devops"]):
            matched = [s for s in candidate_skills if s.lower() in ["docker", "kubernetes", "aws", "git", "ci/cd", "linux"]]
            technical_questions.append(TechnicalQuestion(
                question="Walk us through your strategy for automated containerized deployments and zero-downtime rollouts.",
                context=f"{company} relies on reliable infrastructure and containerized workflows.",
                suggested_topics=["Multi-stage Docker builds", "Healthcheck probes", "Canary releases", "Secrets management"],
                related_skills=matched or ["Docker", "Cloud Architecture"]
            ))

        # Security / Auth / Data Protection
        if any(w in desc_lower for w in ["security", "auth", "jwt", "oauth", "privacy", "cybersecurity"]):
            matched = [s for s in candidate_skills if s.lower() in ["jwt", "oauth", "cryptography", "owasp", "security"]]
            technical_questions.append(TechnicalQuestion(
                question="How do you secure stateless JWT authentication against token theft and implement revocation?",
                context="Data protection and privacy are critical priorities for this position.",
                suggested_topics=["Token rotation", "Blacklist caching with Redis", "HTTPS/TLS flags", "CSRF/XSS defense"],
                related_skills=matched or ["Security", "Authentication"]
            ))

        # Fallback technical question if specific domains were sparse
        if len(technical_questions) < 2:
            top_skills = candidate_skills[:3]
            technical_questions.append(TechnicalQuestion(
                question=f"Can you explain a complex bug or performance bottleneck you solved involving {', '.join(top_skills)}?",
                context=f"Demonstrates engineering depth and troubleshooting methodologies relevant to {role}.",
                suggested_topics=["Root cause analysis", "Profiling & tracing", "Unit and regression testing"],
                related_skills=top_skills
            ))

        # 2. Generate Behavioral Questions (STAR Method)
        behavioral_questions: List[BehavioralQuestion] = []
        
        proj_name = candidate_projects[0].get("title", "your key project") if candidate_projects else "your primary project"
        exp_comp = candidate_experience[0].get("company", "your previous team") if candidate_experience else "previous organization"

        behavioral_questions.append(BehavioralQuestion(
            question="Tell me about a time you had to deliver a critical technical feature under tight deadlines or ambiguous requirements.",
            star_focus="Task & Action: Focus on requirement decomposition, prioritization, and proactive stakeholder communication.",
            sample_experience_hook=f"Reference your work on '{proj_name}' and how you scoped milestones."
        ))

        behavioral_questions.append(BehavioralQuestion(
            question="Describe a situation where you identified a technical or architectural risk before it impacted production.",
            star_focus="Situation & Result: Emphasize proactive mitigation, testing strategies, and measurable impact on reliability.",
            sample_experience_hook=f"Highlight lessons learned from engineering workflows at {exp_comp}."
        ))

        behavioral_questions.append(BehavioralQuestion(
            question=f"Why are you interested in joining {company} specifically in this {role} position?",
            star_focus="Alignment & Motivation: Connect company domain with your long-term engineering interests.",
            sample_experience_hook=f"Anchor your answer to skills in {', '.join(candidate_skills[:2])} and interest in remote engineering."
        ))

        # 3. Architecture Scenario
        scenarios: List[ArchitectureScenario] = [
            ArchitectureScenario(
                scenario=f"Architect a resilient, rate-limited webhook ingestion engine that guarantees at-least-once processing for {company}.",
                key_considerations=[
                    "Idempotency keys to prevent duplicate processing",
                    "Dead letter queue (DLQ) for failed payload retry",
                    "Asynchronous worker pool processing",
                    "Audit logging and metrics observability"
                ]
            )
        ]

        # 4. Company Talking Points
        talking_points = [
            f"Company: {company} | Target Role: {role}",
            f"Key technical stack alignment: {', '.join(candidate_skills[:5])}",
            f"Demonstrates clear remote work proficiency: asynchronous communication, documentation-first engineering.",
            f"Emphasizes zero-hallucination ground truth: speak directly from demonstrated experiences."
        ]

        return InterviewPrepKit(
            application_id=application_id,
            company=company,
            role=role,
            technical_questions=technical_questions,
            behavioral_questions=behavioral_questions,
            architecture_scenarios=scenarios,
            questions_for_interviewer=self.DEFAULT_INTERVIEWER_QUESTIONS,
            company_talking_points=talking_points
        )
