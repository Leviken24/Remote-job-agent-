"""Recruiter Inbound Email & Communication Intent Classifier.

Analyzes inbound messages from recruiters and ATS platforms, classifies intent
(Interview Invite, Coding Assessment, Rejection, Confirmation), and automates pipeline transitions.
"""

from __future__ import annotations
import re
from typing import Dict, Any, List, Optional
from pydantic import BaseModel


class ClassifiedResponse(BaseModel):
    classification: str  # INTERVIEW_INVITATION, CODING_ASSESSMENT, REJECTION, CONFIRMATION, UNKNOWN
    confidence: float    # 0.0 to 1.0
    detected_company: Optional[str] = None
    action_required: bool
    recommended_status: Optional[str] = None
    next_step_action: str
    key_phrases: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return self.model_dump()


class InboundResponseClassifier:
    """Classifies recruiter email responses into discrete pipeline actions."""

    PATTERNS = {
        "INTERVIEW_INVITATION": [
            re.compile(r"\b(schedule\s+(a\s+)?(call|chat|interview|time))\b", re.I),
            re.compile(r"\b(speak\s+with\s+(the\s+)?(team|hiring\s+manager|recruiter))\b", re.I),
            re.compile(r"\b(calendly\.com|goodtime\.io|chili-piper|google\.com/calendar)\b", re.I),
            re.compile(r"\b(next\s+steps?\s+in\s+our\s+interview\s+process)\b", re.I),
            re.compile(r"\b(phone\s+screen|technical\s+interview|virtual\s+onsite)\b", re.I)
        ],
        "CODING_ASSESSMENT": [
            re.compile(r"\b(hackerrank|codesignal|coderbyte|karat|codility)\b", re.I),
            re.compile(r"\b(take-home\s+(assignment|project|challenge|assessment))\b", re.I),
            re.compile(r"\b(technical\s+assessment|coding\s+challenge|online\s+assessment)\b", re.I),
            re.compile(r"\b(complete\s+within\s+\d+\s+(hours|days))\b", re.I)
        ],
        "REJECTION": [
            re.compile(r"\b(unfortunately|not\s+moving\s+forward|decided\s+to\s+pursue\s+other)\b", re.I),
            re.compile(r"\b(will\s+not\s+be\s+moving\s+forward|not\s+selected\s+for\s+an\s+interview)\b", re.I),
            re.compile(r"\b(impressive\s+background,\s+however|wish\s+you\s+the\s+best\s+in\s+your\s+job\s+search)\b", re.I),
            re.compile(r"\b(keep\s+your\s+resume\s+on\s+file)\b", re.I)
        ],
        "CONFIRMATION": [
            re.compile(r"\b(received\s+your\s+application|thank\s+you\s+for\s+applying)\b", re.I),
            re.compile(r"\b(application\s+has\s+been\s+submitted|we\s+have\s+received\s+your\s+resume)\b", re.I)
        ]
    }

    def classify_email(self, subject: str, body: str, sender: str = "") -> ClassifiedResponse:
        """Classify communication text and determine automated pipeline actions."""
        full_text = f"{subject}\n{body}"
        phrases_found: Dict[str, List[str]] = {}

        for intent, regexes in self.PATTERNS.items():
            matches = []
            for r in regexes:
                m = r.findall(full_text)
                if m:
                    matches.extend([match[0] if isinstance(match, tuple) else match for match in m])
            if matches:
                phrases_found[intent] = matches

        # Decision Hierarchy: Interview > Coding Assessment > Rejection > Confirmation
        if "INTERVIEW_INVITATION" in phrases_found:
            return ClassifiedResponse(
                classification="INTERVIEW_INVITATION",
                confidence=0.95,
                action_required=True,
                recommended_status="INTERVIEW",
                next_step_action="Candidate must select an available interview slot or reply to schedule screen.",
                key_phrases=phrases_found["INTERVIEW_INVITATION"][:3]
            )

        if "CODING_ASSESSMENT" in phrases_found:
            return ClassifiedResponse(
                classification="CODING_ASSESSMENT",
                confidence=0.90,
                action_required=True,
                recommended_status="INTERVIEW",
                next_step_action="Review coding assessment requirements and schedule dedicated completion block.",
                key_phrases=phrases_found["CODING_ASSESSMENT"][:3]
            )

        if "REJECTION" in phrases_found:
            return ClassifiedResponse(
                classification="REJECTION",
                confidence=0.95,
                action_required=False,
                recommended_status="REJECTED",
                next_step_action="Pipeline updated to REJECTED. Archive application record.",
                key_phrases=phrases_found["REJECTION"][:3]
            )

        if "CONFIRMATION" in phrases_found:
            return ClassifiedResponse(
                classification="CONFIRMATION",
                confidence=0.90,
                action_required=False,
                recommended_status="SUBMITTED",
                next_step_action="Application receipt verified by employer ATS.",
                key_phrases=phrases_found["CONFIRMATION"][:3]
            )

        return ClassifiedResponse(
            classification="UNKNOWN",
            confidence=0.20,
            action_required=False,
            recommended_status=None,
            next_step_action="Manual recruiter message review advised.",
            key_phrases=[]
        )
