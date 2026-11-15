"""ATS Resume Parsing & Scoring Simulator.

Emulates commercial Applicant Tracking System (Greenhouse, Lever, Workday) text extraction,
evaluating section parseability, contact info extraction, keyword density, and formatting risks.
"""

from __future__ import annotations
import re
from typing import Dict, Any, List, Optional
from pydantic import BaseModel


class ATSAuditWarning(BaseModel):
    category: str  # CONTACT_INFO, SECTION_HEADERS, KEYWORD_DENSITY, FORMATTING
    severity: str  # LOW, MEDIUM, HIGH
    message: str


class ATSSimulationReport(BaseModel):
    parseability_score: float  # 0 to 100
    ats_readiness: str         # ATS_OPTIMIZED, MINOR_ISSUES, POOR_PARSEABILITY
    identified_sections: List[str]
    missing_standard_sections: List[str]
    extracted_contact_info: Dict[str, Optional[str]]
    keyword_match_ratio: float
    warnings: List[ATSAuditWarning]
    optimization_recommendations: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return self.model_dump()


class ATSSimulator:
    """Emulates commercial ATS parsing heuristics on resume text and markdown."""

    STANDARD_SECTIONS = {
        "summary": re.compile(r"^\s*#{0,3}\s*(summary|professional\s+summary|profile|about\s+me)\b", re.I | re.M),
        "experience": re.compile(r"^\s*#{0,3}\s*(experience|work\s+experience|professional\s+experience|employment\s+history)\b", re.I | re.M),
        "skills": re.compile(r"^\s*#{0,3}\s*(skills|technical\s+skills|core\s+competencies|technologies)\b", re.I | re.M),
        "education": re.compile(r"^\s*#{0,3}\s*(education|academic\s+background|degrees)\b", re.I | re.M),
        "projects": re.compile(r"^\s*#{0,3}\s*(projects|technical\s+projects|selected\s+work)\b", re.I | re.M)
    }

    EMAIL_REGEX = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
    PHONE_REGEX = re.compile(r"(\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}")
    LINKEDIN_REGEX = re.compile(r"linkedin\.com/in/[a-zA-Z0-9_-]+", re.I)

    def simulate_parse(
        self,
        resume_text: str,
        target_job_keywords: Optional[List[str]] = None
    ) -> ATSSimulationReport:
        """Simulate ATS tokenization, section segmentation, and keyword extraction."""
        text = resume_text.strip()
        warnings: List[ATSAuditWarning] = []
        recommendations: List[str] = []

        # 1. Contact Information Extraction
        email_match = self.EMAIL_REGEX.search(text)
        phone_match = self.PHONE_REGEX.search(text)
        linkedin_match = self.LINKEDIN_REGEX.search(text)

        extracted_contact = {
            "email": email_match.group(0) if email_match else None,
            "phone": phone_match.group(0) if phone_match else None,
            "linkedin": linkedin_match.group(0) if linkedin_match else None
        }

        contact_score = 100.0
        if not extracted_contact["email"]:
            contact_score -= 50.0
            warnings.append(ATSAuditWarning(
                category="CONTACT_INFO",
                severity="HIGH",
                message="No valid email address could be extracted by the ATS parser."
            ))
        if not extracted_contact["phone"]:
            contact_score -= 20.0
            warnings.append(ATSAuditWarning(
                category="CONTACT_INFO",
                severity="MEDIUM",
                message="No standardized telephone number found."
            ))

        # 2. Section Header Recognition
        identified_sections: List[str] = []
        missing_sections: List[str] = []

        for sec_name, pattern in self.STANDARD_SECTIONS.items():
            if pattern.search(text):
                identified_sections.append(sec_name)
            else:
                missing_sections.append(sec_name)

        if "experience" in missing_sections:
            warnings.append(ATSAuditWarning(
                category="SECTION_HEADERS",
                severity="HIGH",
                message="Standard 'Experience' section heading missing. ATS may fail to parse work history chronology."
            ))
        if "skills" in missing_sections:
            warnings.append(ATSAuditWarning(
                category="SECTION_HEADERS",
                severity="HIGH",
                message="Standard 'Skills' section heading missing. Hard skills taxonomy extraction impeded."
            ))

        section_score = max(20.0, (len(identified_sections) / len(self.STANDARD_SECTIONS)) * 100.0)

        # 3. Formatting & Special Characters Check
        formatting_score = 100.0
        # Check for table tags or excessive pipes indicating complex columns
        if text.count("|") > 25:
            formatting_score -= 20.0
            warnings.append(ATSAuditWarning(
                category="FORMATTING",
                severity="MEDIUM",
                message="High frequency of table delimiters detected. Multi-column text flow can corrupt ATS parsing order."
            ))

        # 4. Keyword Match Ratio
        keyword_score = 100.0
        match_ratio = 1.0
        if target_job_keywords:
            matched_kw = [kw for kw in target_job_keywords if kw.lower() in text.lower()]
            match_ratio = round(len(matched_kw) / len(target_job_keywords), 2) if target_job_keywords else 1.0
            keyword_score = match_ratio * 100.0
            if match_ratio < 0.5:
                warnings.append(ATSAuditWarning(
                    category="KEYWORD_DENSITY",
                    severity="MEDIUM",
                    message=f"Only {len(matched_kw)} of {len(target_job_keywords)} required keywords appear in resume text."
                ))

        # Overall composite score
        total_score = round(
            (0.25 * contact_score) +
            (0.35 * section_score) +
            (0.20 * formatting_score) +
            (0.20 * keyword_score),
            1
        )

        if total_score >= 85.0:
            readiness = "ATS_OPTIMIZED"
            recommendations.append("Resume layout and keywords are exceptionally optimized for commercial ATS parsers.")
        elif total_score >= 65.0:
            readiness = "MINOR_ISSUES"
            recommendations.append("Ensure section headings are on dedicated lines and include missing contact information.")
        else:
            readiness = "POOR_PARSEABILITY"
            recommendations.append("Restructure resume using standard single-column sections (Summary, Skills, Experience, Education).")

        return ATSSimulationReport(
            parseability_score=total_score,
            ats_readiness=readiness,
            identified_sections=identified_sections,
            missing_standard_sections=missing_sections,
            extracted_contact_info=extracted_contact,
            keyword_match_ratio=match_ratio,
            warnings=warnings,
            optimization_recommendations=recommendations
        )
