"""Quality filter and scam sanity check.

Rejects vague descriptions, upfront payment requests, MLM/network marketing,
unrealistic claims, and scam indicators before jobs reach the database.
"""

from __future__ import annotations
import re
from typing import List
from job_analyzer.models import RawJob, QualityCheckResult


# Scam and low-quality red flags
SCAM_TRIGGER_PHRASES = [
    "easy money",
    "wire transfer",
    "cryptocurrency investment",
    "pay for training",
    "upfront fee",
    "payment required",
    "multilevel marketing",
    "mlm",
    "pyramid scheme",
    "envelope stuffing",
    "no experience make $5000",
    "earn $1000 daily",
    "western union",
    "moneygram",
    "deposit check",
    "buy equipment from our vendor",
    "whatsapp interview",
]

SUSPICIOUS_DOMAINS = [
    "t.me",
    "bit.ly",
    "tinyurl.com",
    "whatsapp.com",
    "wa.me",
]


class JobQualityFilter:
    """Enforces strict quality criteria on discovered opportunities."""

    MIN_DESCRIPTION_LENGTH = 150  # Characters
    MIN_WORD_COUNT = 30           # Words

    def evaluate(self, job: RawJob) -> QualityCheckResult:
        rejection_reasons: List[str] = []
        flags: List[str] = []
        score = 1.0

        full_text = f"{job.role} {job.description}".lower()

        # 1. Red flag check (immediate rejection)
        for phrase in SCAM_TRIGGER_PHRASES:
            if phrase in full_text:
                rejection_reasons.append(f"Contains scam/suspicious trigger phrase: '{phrase}'")
                score = 0.0

        # 2. Suspicious destination check
        target_urls = [job.job_url, job.application_url or ""]
        for u in target_urls:
            u_lower = u.lower()
            for dom in SUSPICIOUS_DOMAINS:
                if dom in u_lower:
                    rejection_reasons.append(f"Suspicious destination domain: '{dom}'")
                    score = 0.0

        # 3. Description completeness check
        word_count = len(job.description.split())
        if len(job.description.strip()) < self.MIN_DESCRIPTION_LENGTH or word_count < self.MIN_WORD_COUNT:
            rejection_reasons.append(
                f"Description too vague or short ({word_count} words; minimum is {self.MIN_WORD_COUNT})"
            )
            score = 0.1

        # 4. Role title validity
        if len(job.role.strip()) < 3:
            rejection_reasons.append("Role title is empty or too short")
            score = 0.0

        # 5. Commission-only detection
        if "commission only" in full_text or "100% commission" in full_text:
            flags.append("Commission-only compensation")
            score -= 0.3

        # 6. Technical domain relevance filter
        non_tech_roles = [
            "accountant", "accounts payable", "accounts receivable", "payroll",
            "recruiter", "talent acquisition", "sales representative", "account executive",
            "executive assistant", "office manager", "receptionist", "legal counsel",
            "cook", "driver", "cashier", "store manager"
        ]
        role_lower = job.role.lower()
        for ntr in non_tech_roles:
            if ntr in role_lower:
                rejection_reasons.append(f"Non-technical role outside target categories: '{ntr}'")
                score = 0.0
                break

        is_acceptable = len(rejection_reasons) == 0 and score >= 0.5

        return QualityCheckResult(
            is_acceptable=is_acceptable,
            quality_score=max(0.0, min(1.0, score)),
            rejection_reasons=rejection_reasons,
            flags=flags
        )
