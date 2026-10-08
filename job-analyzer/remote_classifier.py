"""Strict Remote Hard-Gate Classifier and Geographic Restriction Analyzer.

Enforces absolute separation between fully remote roles and ambiguous / hybrid / onsite roles.
Zero tolerance for 'flexible', 'remote-friendly', or 'remote occasionally'.
"""

from __future__ import annotations
import re
from typing import Dict, Any, List, Optional
from pydantic import BaseModel


# Disqualifying ambiguous or non-remote phrases
DISQUALIFYING_REMOTE_PHRASES = [
    r"\bhybrid\b",
    r"\bon-?site\b",
    r"\bin-?office\b",
    r"\bwork from home occasionally\b",
    r"\bremote occasionally\b",
    r"\bremote[- ]friendly\b",
    r"\bflexible location\b",
    r"\bflexible working\b",
    r"\bremote after probation\b",
    r"\b1-2 days in office\b",
    r"\b2-3 days in office\b",
    r"\b3 days in office\b",
    r"\bexpected in office\b",
    r"\bmust be willing to relocate\b",
    r"\brelocation required\b",
]

# Positive explicit remote indicators
POSITIVE_REMOTE_PATTERNS = [
    r"\bfully[- ]remote\b",
    r"\b100%[- ]remote\b",
    r"\bentirely remote\b",
    r"\bwork from anywhere\b",
    r"\bremote-first\b",
    r"\bpermanent remote\b",
    r"\ball-remote\b",
    r"\bdistributed team\b",
]

# Geographic restriction patterns
GEO_PATTERNS = [
    (r"\b(worldwide|anywhere in the world|globally|global remote)\b", "Worldwide"),
    (r"\b(us only|united states only|must be located in the us|us citizen|authorized to work in the us)\b", "US only"),
    (r"\b(eu only|europe only|european union|must be based in europe)\b", "Europe only"),
    (r"\b(india only|based in india|located in india)\b", "India only"),
    (r"\b(uk only|united kingdom only)\b", "UK only"),
    (r"\b(canada only)\b", "Canada only"),
    (r"\b(apac only|asia-pacific)\b", "APAC only"),
    (r"\b(latam only|latin america)\b", "LATAM only"),
    (r"\b(est time ?zone|pst time ?zone|cet time ?zone|gmt time ?zone|timezone overlap)\b", "Specific Timezone Preferred"),
]


class RemoteClassificationResult(BaseModel):
    is_eligible: bool
    status: str  # FULLY_REMOTE, REMOTE_INTERNSHIP, REMOTE_PART_TIME, REMOTE_CONTRACT, HYBRID, ONSITE, UNKNOWN
    confidence: float  # 0.0 to 1.0
    geographic_restriction: str  # Worldwide, US only, Europe only, India only, etc.
    disqualifying_reasons: List[str]
    evidence: Dict[str, Any]


class RemoteClassifier:
    """Evaluates job descriptions and titles to determine strict remote eligibility."""

    ELIGIBLE_STATUSES = {
        "FULLY_REMOTE",
        "REMOTE_INTERNSHIP",
        "REMOTE_PART_TIME",
        "REMOTE_CONTRACT",
    }

    def classify(
        self,
        title: str,
        description: str,
        location_raw: Optional[str] = None
    ) -> RemoteClassificationResult:
        full_text = f"{title} {location_raw or ''} {description}".lower()
        title_lower = title.lower()
        loc_lower = (location_raw or "").lower()
        
        disqualifying_reasons: List[str] = []
        evidence: Dict[str, Any] = {}

        # 1. Check for disqualifying hybrid / onsite / relocation terms
        for pat in DISQUALIFYING_REMOTE_PHRASES:
            match = re.search(pat, full_text)
            if match:
                disqualifying_reasons.append(f"Contains disqualifying non-remote phrase: '{match.group(0)}'")

        if disqualifying_reasons:
            is_hybrid = any("hybrid" in r for r in disqualifying_reasons)
            status = "HYBRID" if is_hybrid else "ONSITE"
            evidence["disqualified"] = True
            
            return RemoteClassificationResult(
                is_eligible=False,
                status=status,
                confidence=0.0,
                geographic_restriction="UNKNOWN",
                disqualifying_reasons=disqualifying_reasons,
                evidence=evidence
            )

        # 2. Check for explicit positive remote indicators
        positive_matches = []
        for pat in POSITIVE_REMOTE_PATTERNS:
            match = re.search(pat, full_text)
            if match:
                positive_matches.append(match.group(0))

        has_remote_in_location = "remote" in loc_lower
        has_remote_in_title = "remote" in title_lower

        # 3. Classify Employment Type variant
        is_internship = any(w in full_text for w in ["intern", "internship", "co-op"])
        is_part_time = any(w in full_text for w in ["part-time", "part time", "20 hours", "10 hours"])
        is_contract = any(w in full_text for w in ["contract", "contractor", "freelance", "c2c"])

        confidence = 0.0

        if positive_matches:
            confidence = 0.95
            evidence["positive_indicators"] = positive_matches
        elif has_remote_in_location or has_remote_in_title:
            confidence = 0.85
            evidence["remote_location_or_title"] = True
        elif "remote" in full_text:
            # Word remote appears in description body, but without strong explicit qualifier
            # Calculate occurrences
            remote_count = len(re.findall(r"\bremote\b", full_text))
            if remote_count >= 2:
                confidence = 0.70
                evidence["remote_frequency"] = remote_count
            else:
                confidence = 0.40

        # Determine classified status
        if confidence >= 0.75:
            if is_internship:
                status = "REMOTE_INTERNSHIP"
            elif is_part_time:
                status = "REMOTE_PART_TIME"
            elif is_contract:
                status = "REMOTE_CONTRACT"
            else:
                status = "FULLY_REMOTE"
            is_eligible = True
        else:
            status = "UNKNOWN"
            is_eligible = False
            disqualifying_reasons.append("Remote status could not be established with required confidence (>=0.75)")

        # 4. Extract Geographic Restriction
        detected_geo = "Worldwide"  # Default assumption for fully remote if no restriction stated
        for pat, region_name in GEO_PATTERNS:
            if re.search(pat, full_text):
                detected_geo = region_name
                evidence["geo_pattern_match"] = pat
                break

        evidence["final_confidence"] = confidence

        return RemoteClassificationResult(
            is_eligible=is_eligible,
            status=status,
            confidence=round(confidence, 2),
            geographic_restriction=detected_geo,
            disqualifying_reasons=disqualifying_reasons,
            evidence=evidence
        )
