"""Company Culture, Burnout Risk & Financial Stability Radar.

Analyzes job postings and employer signals to evaluate workplace culture,
burnout risk indicators, asynchronous remote maturity, and company financial stability.
"""

from __future__ import annotations
import re
from typing import Dict, Any, List, Optional
from pydantic import BaseModel


class CompanyRadarReport(BaseModel):
    company: str
    culture_health_score: float  # 0 to 100 (higher is healthier)
    burnout_risk_score: float    # 0 to 100 (lower is healthier)
    financial_stability_score: float  # 0 to 100
    remote_maturity_rating: str  # ASYNC_FIRST, FLEXIBLE_REMOTE, SYNC_HEAVY, UNKNOWN
    red_flag_triggers: List[str]
    green_flag_triggers: List[str]
    radar_recommendation: str    # HIGHLY_RECOMMENDED, HEALTHY_ENVIRONMENT, CAUTION_ADVISED, HIGH_BURNOUT_RISK
    advisory_notes: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return self.model_dump()


class CompanyRadarAnalyzer:
    """Analyzes text heuristics for employee burnout risks and organizational health."""

    BURNOUT_RED_FLAGS = {
        "crunch_time": re.compile(r"\b(crunch\s+time|weekend\s+work|late\s+nights|on-call\s+24/7|after\s+hours)\b", re.I),
        "wear_many_hats": re.compile(r"\b(wear\s+many\s+hats|do\s+whatever\s+it\s+takes|hustle\s+mentality|grind)\b", re.I),
        "toxic_culture": re.compile(r"\b(work\s+hard\s+play\s+hard|rockstar|ninja|guru|superhero)\b", re.I),
        "fast_paced_pressure": re.compile(r"\b(high-pressure|relentless\s+pace|unrealistic\s+deadlines)\b", re.I)
    }

    CULTURE_GREEN_FLAGS = {
        "async_first": re.compile(r"\b(async|asynchronous|documentation-first|written\s+communication|no-meeting\s+days)\b", re.I),
        "work_life_balance": re.compile(r"\b(work-life\s+balance|flexible\s+hours|flexible\s+schedule|core\s+hours|mental\s+health)\b", re.I),
        "benefits_and_stipend": re.compile(r"\b(home\s+office\s+stipend|equipment\s+stipend|learning\s+budget|education\s+stipend|parental\s+leave)\b", re.I),
        "transparency": re.compile(r"\b(transparent\s+compensation|transparent\s+pay|flat\s+hierarchy|open\s+source|psychological\s+safety)\b", re.I)
    }

    def analyze_company_signals(
        self,
        company: str,
        job_description: str,
        source_trust_level: str = "HIGH"
    ) -> CompanyRadarReport:
        """Evaluate organizational indicators and compute the composite health radar."""
        text = job_description

        # 1. Identify Red Flags
        red_flags: List[str] = []
        for tag, pattern in self.BURNOUT_RED_FLAGS.items():
            matches = pattern.findall(text)
            if matches:
                red_flags.append(f"Flagged '{matches[0]}': potential indicator of {tag.replace('_', ' ')}")

        # 2. Identify Green Flags
        green_flags: List[str] = []
        for tag, pattern in self.CULTURE_GREEN_FLAGS.items():
            matches = pattern.findall(text)
            if matches:
                green_flags.append(f"Observed '{matches[0]}': positive indicator of {tag.replace('_', ' ')}")

        # 3. Calculate Scores
        # Burnout risk: base 20, +20 per red flag category, capped at 100
        burnout_risk = min(100.0, 20.0 + (len(red_flags) * 25.0))
        burnout_risk = round(max(5.0, burnout_risk - (len(green_flags) * 10.0)), 1)

        # Culture health: base 60, +12 per green flag, -15 per red flag
        culture_health = min(100.0, 60.0 + (len(green_flags) * 12.0) - (len(red_flags) * 18.0))
        culture_health = round(max(10.0, culture_health), 1)

        # Financial stability: baseline from source trust level
        if source_trust_level == "HIGH":
            financial_score = 85.0
        elif source_trust_level == "MEDIUM":
            financial_score = 65.0
        else:
            financial_score = 50.0

        if any(w in text.lower() for w in ["series a", "series b", "series c", "profitable", "publicly traded", "yc "]):
            financial_score = min(100.0, financial_score + 10.0)

        # Remote maturity
        if self.CULTURE_GREEN_FLAGS["async_first"].search(text):
            remote_maturity = "ASYNC_FIRST"
        elif self.CULTURE_GREEN_FLAGS["work_life_balance"].search(text):
            remote_maturity = "FLEXIBLE_REMOTE"
        elif len(red_flags) >= 2:
            remote_maturity = "SYNC_HEAVY"
        else:
            remote_maturity = "FLEXIBLE_REMOTE"

        # Overall recommendation
        if culture_health >= 75.0 and burnout_risk <= 30.0:
            recommendation = "HIGHLY_RECOMMENDED"
        elif culture_health >= 55.0 and burnout_risk <= 50.0:
            recommendation = "HEALTHY_ENVIRONMENT"
        elif burnout_risk >= 65.0:
            recommendation = "HIGH_BURNOUT_RISK"
        else:
            recommendation = "CAUTION_ADVISED"

        advisory: List[str] = []
        if red_flags:
            advisory.append("Inquire during interviews regarding on-call rotation schedules and average weekly working hours.")
        if remote_maturity == "ASYNC_FIRST":
            advisory.append("Strong async culture: prepare to showcase written engineering design docs and autonomous execution.")
        else:
            advisory.append("Verify timezone overlap requirements during the initial hiring manager screen.")

        return CompanyRadarReport(
            company=company,
            culture_health_score=culture_health,
            burnout_risk_score=burnout_risk,
            financial_stability_score=financial_score,
            remote_maturity_rating=remote_maturity,
            red_flag_triggers=red_flags,
            green_flag_triggers=green_flags,
            radar_recommendation=recommendation,
            advisory_notes=advisory
        )
