"""Legitimacy verification engine for job opportunities.

Performs domain credibility analysis, ATS allowlist matching, scam heuristics,
and reachability checks. Enforces strict gates before jobs can be approved.
"""

from __future__ import annotations
import re
import urllib.parse
from typing import Dict, Any, List, Optional
from pydantic import BaseModel
import requests

from config.settings import settings


# Legitimate hiring/ATS provider domains
LEGITIMATE_ATS_DOMAINS = {
    "greenhouse.io",
    "boards.greenhouse.io",
    "boards-api.greenhouse.io",
    "job-boards.greenhouse.io",
    "lever.co",
    "jobs.lever.co",
    "api.lever.co",
    "ashbyhq.com",
    "jobs.ashbyhq.com",
    "workable.com",
    "apply.workable.com",
    "workatastartup.com",
    "ycombinator.com",
    "smartrecruiters.com",
    "jobs.smartrecruiters.com",
    "breezy.hr",
    "rippling-ats.com",
    "pinpointhq.com",
    "recruitee.com",
    "bamboohr.com"
}

# Domains immediately flagged as suspicious for job applications
SCAM_APPLICATION_DOMAINS = {
    "t.me",
    "telegram.me",
    "wa.me",
    "whatsapp.com",
    "bit.ly",
    "tinyurl.com",
    "forms.gle",
    "docs.google.com",
    "formsite.com",
    "surveygizmo.com",
    "typeform.com"  # Unless direct enterprise
}

# Anti-scam trigger phrases indicating fraud, upfront payment, or credential harvesting
SCAM_TRIGGER_PATTERNS = [
    (r"\b(wire transfer|western union|moneygram)\b", "Demands wire transfer or untraceable payment"),
    (r"\b(cryptocurrency|bitcoin|usdt|ethereum)\s+(payment|fee|deposit)\b", "Cryptocurrency payment requirement"),
    (r"\b(upfront fee|pay for training|registration fee|starter kit fee)\b", "Requires upfront payment/fee from applicant"),
    (r"\b(deposit check|cashier'?s check|reimburse equipment)\b", "Fake check deposit / equipment scam pattern"),
    (r"\b(download\s+(and\s+run|our|this)\s+(exe|bat|scr|zip|file))\b", "Requires downloading executable/suspicious software"),
    (r"\b(provide (bank|credit card|crypto wallet) credentials|send online banking password)\b", "Harvests financial passwords or credentials"),
    (r"\b(easy money|no experience make \$[0-9]+|earn \$[0-9]+ daily)\b", "Unrealistic compensation claim"),
    (r"\b(envelope stuffing|pyramid scheme|multilevel marketing|mlm)\b", "MLM or pyramid scheme indicator"),
]


class LegitimacyResult(BaseModel):
    is_legitimate: bool
    status: str  # VERIFIED, PARTIALLY_VERIFIED, SUSPICIOUS, REJECTED, UNKNOWN
    confidence: float  # 0.0 to 1.0
    company_domain: str
    application_domain: str
    evidence: Dict[str, Any]
    reasons: List[str]


def extract_domain(url: Optional[str]) -> str:
    """Extract registered domain name from URL."""
    if not url:
        return ""
    try:
        parsed = urllib.parse.urlparse(url)
        netloc = parsed.netloc.lower()
        # Remove port if present
        if ":" in netloc:
            netloc = netloc.split(":")[0]
        # Remove www prefix
        if netloc.startswith("www."):
            netloc = netloc[4:]
        return netloc
    except Exception:
        return ""


def get_base_domain(domain: str) -> str:
    """Extract root domain (e.g. jobs.lever.co -> lever.co)."""
    parts = domain.split(".")
    if len(parts) >= 2:
        return ".".join(parts[-2:])
    return domain


class LegitimacyVerifier:
    """Verifies that a job and company are authentic before application."""

    def __init__(self, check_network: bool = True):
        self.check_network = check_network

    def verify_opportunity(
        self,
        company: str,
        job_url: str,
        application_url: Optional[str],
        description: str,
        source_id: str
    ) -> LegitimacyResult:
        reasons: List[str] = []
        evidence: Dict[str, Any] = {}
        score = 1.0

        job_domain = extract_domain(job_url)
        app_domain = extract_domain(application_url) if application_url else job_domain
        evidence["job_domain"] = job_domain
        evidence["application_domain"] = app_domain
        evidence["source_id"] = source_id

        # 1. Scam Trigger Heuristics across description and URLs
        full_text = f"{description} {job_url} {application_url or ''}".lower()
        detected_scams = []
        for pattern, label in SCAM_TRIGGER_PATTERNS:
            if re.search(pattern, full_text):
                detected_scams.append(label)
                score -= 0.6

        evidence["scam_triggers_found"] = detected_scams
        if detected_scams:
            reasons.extend(detected_scams)

        # 2. Application Domain Validation
        # Check if app domain is on the scam/untrusted domain list
        is_scam_domain = any(app_domain == d or app_domain.endswith(f".{d}") for d in SCAM_APPLICATION_DOMAINS)
        evidence["is_scam_domain"] = is_scam_domain
        if is_scam_domain:
            reasons.append(f"Application destination domain '{app_domain}' is flagged as suspicious/unverified")
            score = 0.0

        # Check if application domain is a recognized legitimate ATS
        is_known_ats = any(app_domain == ats or app_domain.endswith(f".{ats}") for ats in LEGITIMATE_ATS_DOMAINS)
        evidence["is_known_ats"] = is_known_ats

        # Check if application domain matches company identity
        comp_clean = re.sub(r"[^a-zA-Z0-9]", "", company.lower())
        company_domain_match = comp_clean in app_domain or comp_clean in job_domain
        evidence["company_domain_match"] = company_domain_match

        if not is_known_ats and not company_domain_match:
            # Domain does not match company nor is it a recognized ATS
            reasons.append(f"Application domain '{app_domain}' belongs neither to company '{company}' nor to a verified ATS provider")
            score -= 0.35

        # 3. Job Description Coherence & Length
        words = description.split()
        evidence["word_count"] = len(words)
        if len(words) < 20:
            reasons.append(f"Job description is incoherently brief ({len(words)} words)")
            score -= 0.3
        else:
            evidence["description_coherent"] = True

        # 4. Source Trust Calibration
        if source_id in {"yc-workatastartup", "yc-jobs-api"}:
            evidence["source_trust"] = "HIGH_YC_ACCELERATOR"
            score += 0.1
        elif source_id == "official-company-careers":
            evidence["source_trust"] = "HIGH_DIRECT_CAREERS"
            score += 0.1

        # 5. Live Reachability & SSL Check (when network checking enabled)
        if self.check_network and job_url.startswith("http"):
            try:
                headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
                r = requests.head(job_url, headers=headers, timeout=5, allow_redirects=True)
                evidence["http_status"] = r.status_code
                evidence["is_reachable"] = r.status_code in [200, 301, 302, 403]
                if r.status_code in [404, 410]:
                    reasons.append(f"Job posting URL returned HTTP {r.status_code} (position may be closed)")
                    score -= 0.4
            except Exception as e:
                evidence["network_check_error"] = str(e)
                evidence["is_reachable"] = False

        # Final score clamping and status assignment
        final_confidence = max(0.0, min(1.0, round(score, 2)))

        if final_confidence >= 0.85 and not detected_scams and not is_scam_domain:
            status = "VERIFIED"
            is_legit = True
        elif final_confidence >= 0.60 and not detected_scams and not is_scam_domain:
            status = "PARTIALLY_VERIFIED"
            is_legit = False
        elif detected_scams or is_scam_domain:
            status = "REJECTED"
            is_legit = False
        elif final_confidence < 0.40:
            status = "SUSPICIOUS"
            is_legit = False
        else:
            status = "UNKNOWN"
            is_legit = False

        return LegitimacyResult(
            is_legitimate=is_legit,
            status=status,
            confidence=final_confidence,
            company_domain=job_domain,
            application_domain=app_domain,
            evidence=evidence,
            reasons=reasons
        )
