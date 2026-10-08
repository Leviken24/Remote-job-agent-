"""Mock Interview Coach and Candidate Response Evaluator.

Provides deterministic scoring and constructive feedback on candidate interview answers,
evaluating technical depth, relevance, STAR structure compliance, and truth grounding.
"""

from __future__ import annotations
import re
from typing import Dict, Any, List, Optional
from pydantic import BaseModel


class ResponseEvaluationResult(BaseModel):
    question: str
    overall_score: float
    relevance_score: float
    technical_depth_score: float
    star_structure_score: float
    grounding_score: float
    strengths: List[str]
    improvement_areas: List[str]
    coaching_tip: str

    def to_dict(self) -> Dict[str, Any]:
        return self.model_dump()


class InterviewCoach:
    """Evaluates candidate interview responses with deterministic rubric scoring."""

    STAR_MARKERS = {
        "situation": re.compile(r"\b(when|situation|at\s+my|context|project|problem|challenge)\b", re.I),
        "task": re.compile(r"\b(task|goal|objective|responsibility|needed\s+to|had\s+to)\b", re.I),
        "action": re.compile(r"\b(i\s+designed|i\s+built|i\s+implemented|i\s+created|we\s+decided|migrated|refactored|optimized)\b", re.I),
        "result": re.compile(r"\b(result|outcome|improved|reduced|increased|achieved|faster|measurable|percent|%)\b", re.I)
    }

    TECHNICAL_INDICATORS = re.compile(
        r"\b(latency|concurrency|docker|database|postgres|async|cache|redis|api|rest|test|unit\s+test|ci/cd|pipeline|schema|index|scalab|throughput|resilien|security|jwt)\b",
        re.I
    )

    def evaluate_response(
        self,
        question: str,
        question_type: str,  # technical, behavioral, architecture
        candidate_answer: str,
        candidate_skills: List[str],
        job_skills: Optional[List[str]] = None
    ) -> ResponseEvaluationResult:
        """Evaluate a candidate's written or transcribed interview answer."""
        ans = candidate_answer.strip()
        word_count = len(ans.split())

        strengths: List[str] = []
        improvements: List[str] = []

        # 1. Relevance Score
        relevance = 50.0
        if word_count < 20:
            relevance = 30.0
            improvements.append("Answer is too brief to adequately convey your technical problem-solving approach.")
        elif word_count >= 50:
            relevance = 80.0
            strengths.append("Answer provides comprehensive detail and appropriate depth.")
        if any(term.lower() in ans.lower() for term in question.lower().split() if len(term) > 4):
            relevance = min(100.0, relevance + 15.0)

        # 2. Technical Depth Score
        tech_matches = len(self.TECHNICAL_INDICATORS.findall(ans))
        if tech_matches >= 3:
            tech_score = min(100.0, 70.0 + tech_matches * 5.0)
            strengths.append("Strong technical vocabulary highlighting concrete architectural and systems concepts.")
        elif tech_matches >= 1:
            tech_score = 65.0
        else:
            tech_score = 45.0
            improvements.append("Incorporate more technical specifics, engineering trade-offs, and architecture decisions.")

        # 3. STAR Structure Score (Behavioral & Situational)
        star_found = sum(1 for marker in self.STAR_MARKERS.values() if marker.search(ans))
        star_score = round((star_found / 4.0) * 100.0, 1)
        if star_found >= 3:
            strengths.append("Follows clear STAR structure: outlines situation, proactive action, and tangible outcome.")
        else:
            improvements.append("Strengthen STAR flow: explicitly state the quantifiable result (e.g., latency dropped by X%, deployment time halved).")

        # 4. Grounding Score (Candidate profile alignment)
        grounded_skills = [s for s in candidate_skills if s.lower() in ans.lower()]
        if grounded_skills:
            grounding_score = min(100.0, 70.0 + len(grounded_skills) * 10.0)
            strengths.append(f"Firmly grounded in verified profile skills: {', '.join(grounded_skills[:3])}.")
        else:
            grounding_score = 60.0
            improvements.append("Anchor your explanation to projects or technologies explicitly listed in your resume.")

        # Composite overall score
        if question_type == "behavioral":
            overall = (0.25 * relevance) + (0.15 * tech_score) + (0.40 * star_score) + (0.20 * grounding_score)
        else:  # technical or architecture
            overall = (0.30 * relevance) + (0.40 * tech_score) + (0.10 * star_score) + (0.20 * grounding_score)
        overall = round(overall, 1)

        # Coaching tip
        if overall >= 80:
            coaching_tip = "Excellent response! Practice speaking this answer conversationally within 90 to 120 seconds."
        elif overall >= 60:
            coaching_tip = "Solid baseline answer. Add one specific metric or measurable business impact to make it unforgettable."
        else:
            coaching_tip = "Restructure using the STAR method: 1 sentence Situation, 1 sentence Task, 3 sentences on what YOU personally built/fixed, and 1 sentence on the final result."

        return ResponseEvaluationResult(
            question=question,
            overall_score=overall,
            relevance_score=relevance,
            technical_depth_score=tech_score,
            star_structure_score=star_score,
            grounding_score=grounding_score,
            strengths=strengths,
            improvement_areas=improvements,
            coaching_tip=coaching_tip
        )
