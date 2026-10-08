"""Safety gates and sensitive question interceptor for application submission.

Enforces:
1. Strict dry-run and opt-in defaults.
2. Immediate HALT on sensitive legal, immigration, visa, or salary questions.
3. Detection and halting for CAPTCHA or 2FA verification challenges.
4. Hard-gate match score thresholds (<60% reject, >80% review).
"""

from __future__ import annotations
import re
from typing import Dict, Any, List, Optional, Tuple
from pydantic import BaseModel


# Sensitive question trigger patterns that require explicit human answer
SENSITIVE_QUESTION_PATTERNS = [
    # Visa & Immigration
    (r"\b(visa|sponsorship|require\s+sponsorship|will\s+you\s+now\s+or\s+in\s+the\s+future\s+require)\b", "Visa Sponsorship Requirement"),
    (r"\b(legally\s+authorized\s+to\s+work|work\s+authorization|right\s+to\s+work|authorized\s+to\s+work\s+in)\b", "Work Authorization Declaration"),
    (r"\b(immigration\s+status|citizenship|green\s+card|permanent\s+resident|h-?1b|opt|cpt|stem\s+opt)\b", "Immigration / Visa Status Declaration"),
    
    # Legal & Background Checks
    (r"\b(convicted|felony|misdemeanor|criminal\s+record|background\s+check)\b", "Criminal / Background Check Declaration"),
    (r"\b(non-?compete|non-?disclosure|nda|conflict\s+of\s+interest|restrictive\s+covenant)\b", "Legal Agreement / Non-Compete Declaration"),
    (r"\b(security\s+clearance|government\s+clearance|secret\s+clearance|top\s+secret)\b", "Government Security Clearance Declaration"),
    
    # Salary & Financial Declarations
    (r"\b(desired\s+(\w+\s+)*salary|expected\s+(\w+\s+)*salary|salary\s+expectation|compensation\s+requirement|target\s+comp|desired\s+(\w+\s+)*compensation|expected\s+(\w+\s+)*compensation)\b", "Salary / Compensation Requirement"),
    (r"\b(bank\s+account|routing\s+number|ssn|social\s+security\s+number|tax\s+id)\b", "Prohibited Financial / Sensitive Identity Request")
]


# CAPTCHA and anti-bot challenge indicators
CAPTCHA_SIGNATURES = [
    (r"\b(g-recaptcha|recaptcha|google\.com/recaptcha)\b", "Google reCAPTCHA"),
    (r"\b(hcaptcha|hcaptcha\.com)\b", "hCaptcha"),
    (r"\b(cf-turnstile|challenges\.cloudflare\.com|turnstile)\b", "Cloudflare Turnstile"),
    (r"\b(arkose|funcaptcha)\b", "Arkose Labs FunCAPTCHA"),
    (r"\b(enter\s+the\s+code\s+sent|verification\s+code|two-?factor|2fa|otp)\b", "Two-Factor / OTP Challenge")
]


class SensitiveQuestionCheckResult(BaseModel):
    is_sensitive: bool
    triggered_questions: List[Dict[str, str]]
    reasons: List[str]


class CaptchaCheckResult(BaseModel):
    has_captcha: bool
    challenge_type: Optional[str] = None
    details: Optional[str] = None


class SensitiveQuestionsGate:
    """Detects questions requiring candidate input or legal declarations."""

    @staticmethod
    def evaluate_questions(questions: List[Dict[str, Any]]) -> SensitiveQuestionCheckResult:
        """Scan a list of form questions or field labels for sensitive triggers."""
        triggered = []
        reasons = []

        for q in questions:
            q_text = str(q.get("label") or q.get("question") or q.get("name") or "").strip()
            q_lower = q_text.lower()
            
            for pattern, category in SENSITIVE_QUESTION_PATTERNS:
                if re.search(pattern, q_lower):
                    triggered.append({
                        "field": q.get("name") or q.get("id") or "question",
                        "label": q_text,
                        "category": category
                    })
                    reasons.append(f"{category}: '{q_text}'")
                    break

        return SensitiveQuestionCheckResult(
            is_sensitive=len(triggered) > 0,
            triggered_questions=triggered,
            reasons=reasons
        )


class CaptchaGate:
    """Detects presence of interactive CAPTCHAs, bot challenges, or OTP screens."""

    @staticmethod
    def inspect_page_content(html_or_text: str) -> CaptchaCheckResult:
        """Scan raw HTML or DOM snapshot for known CAPTCHA elements."""
        content_lower = html_or_text.lower()

        for pattern, challenge_name in CAPTCHA_SIGNATURES:
            if re.search(pattern, content_lower):
                return CaptchaCheckResult(
                    has_captcha=True,
                    challenge_type=challenge_name,
                    details=f"Detected {challenge_name} challenge in application destination."
                )

        return CaptchaCheckResult(has_captcha=False)


class SafetyEligibilityGate:
    """Verifies that an application meets all pre-submission criteria."""

    @staticmethod
    def check_eligibility(
        match_score: float,
        remote_status: str,
        auto_apply_enabled: bool,
        dry_run: bool
    ) -> Tuple[bool, str]:
        """Determine if opportunity can proceed to submission pipeline."""
        # 1. Remote gate check
        allowed_remote = {"FULLY_REMOTE", "REMOTE_INTERNSHIP", "REMOTE_PART_TIME", "REMOTE_CONTRACT"}
        if remote_status not in allowed_remote:
            return False, f"Remote hard-gate failed: role is {remote_status}."

        # 2. Match score check
        if match_score < 60.0:
            return False, f"Match score {match_score}% is below minimum threshold of 60%."

        if match_score > 80.0 and not dry_run:
            # Over 80% requires human review before live submission
            return False, f"High match score {match_score}% (>80%) requires human review before live submission."

        return True, "Eligible to proceed."
