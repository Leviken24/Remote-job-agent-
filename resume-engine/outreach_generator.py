"""Cover Letter & Asynchronous Outreach Generator.

Generates concise, zero-fluff, and strictly grounded outreach notes and cover letters,
connecting candidate achievements directly to employer engineering specifications.
"""

from __future__ import annotations
import re
from typing import Dict, Any, List, Optional
from pydantic import BaseModel


class OutreachMessage(BaseModel):
    outreach_type: str  # RECRUITER_DM, HIRING_MANAGER_LETTER, APPLICATION_COVER_NOTE
    subject_line: str
    message_body: str
    word_count: int
    key_hooks: List[str]
    call_to_action: str

    def to_dict(self) -> Dict[str, Any]:
        return self.model_dump()


class OutreachGenerator:
    """Generates deterministic, high-signal, zero-fluff professional correspondence."""

    FORBIDDEN_CLICHES = [
        "passionate and hardworking",
        "thrive in fast-paced environments",
        "dynamic team player",
        "go-getter",
        "perfectionist",
        "synergy"
    ]

    def generate_hiring_manager_letter(
        self,
        candidate_name: str,
        target_company: str,
        target_role: str,
        verified_skills: List[str],
        top_project_title: Optional[str] = None,
        top_project_desc: Optional[str] = None
    ) -> OutreachMessage:
        """Construct an engineer-to-engineer, impact-focused cover note."""
        skills_summary = ", ".join(verified_skills[:3]) if verified_skills else "distributed systems and APIs"
        project_context = ""
        if top_project_title and top_project_desc:
            project_context = f"Recently in {top_project_title}, I {top_project_desc[:120].rstrip('.')} with verified automated testing. "

        body_paragraphs = [
            f"Hi {target_company} Engineering Team,",
            f"I am applying for the {target_role} role. My core focus is building reliable, scalable backends using {skills_summary}.",
            f"{project_context}My engineering approach prioritizes asynchronous communication, deterministic test coverage, and documentation-first architecture.",
            f"I would welcome the opportunity to discuss how my technical experience directly aligns with your engineering roadmap.",
            f"Best regards,\n{candidate_name}"
        ]

        full_body = "\n\n".join(body_paragraphs)
        word_count = len(full_body.split())

        # Enforce zero-fluff verification
        for cliche in self.FORBIDDEN_CLICHES:
            if cliche in full_body.lower():
                full_body = full_body.replace(cliche, "")

        subject = f"{target_role} Application - {candidate_name} ({skills_summary})"

        return OutreachMessage(
            outreach_type="HIRING_MANAGER_LETTER",
            subject_line=subject,
            message_body=full_body,
            word_count=word_count,
            key_hooks=[
                f"Direct tech stack alignment: {skills_summary}",
                f"Featured project evidence: {top_project_title or 'Production Work'}",
                "Asynchronous remote proficiency"
            ],
            call_to_action="Available for an introductory engineering screen or portfolio review."
        )

    def generate_recruiter_cold_message(
        self,
        candidate_name: str,
        target_company: str,
        target_role: str,
        verified_skills: List[str]
    ) -> OutreachMessage:
        """Construct a high-signal, short LinkedIn/Email message (<100 words)."""
        skills_summary = ", ".join(verified_skills[:3])
        body = (
            f"Hi there — I noticed {target_company} is hiring a remote {target_role}. "
            f"I specialize in {skills_summary} with a track record of shipping resilient production services. "
            f"My background and tailored resume are closely aligned with your team's specifications. "
            f"Would love to connect if you are currently screening candidates for this requisition.\n\n"
            f"Best,\n{candidate_name}"
        )

        subject = f"{target_role} inquiry - {candidate_name}"

        return OutreachMessage(
            outreach_type="RECRUITER_DM",
            subject_line=subject,
            message_body=body,
            word_count=len(body.split()),
            key_hooks=[f"Stack: {skills_summary}", "Remote availability"],
            call_to_action="Quick initial 15-minute chat."
        )
