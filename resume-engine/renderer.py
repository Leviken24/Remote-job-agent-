"""ATS-friendly resume rendering engine for Markdown and PDF.

Renders machine-readable, ATS-compliant formats with zero styling artifacts
that could break automated Applicant Tracking Systems. Computes SHA-256
cryptographic hashes for auditability and version preservation.
"""

from __future__ import annotations
import hashlib
from pathlib import Path
from typing import Dict, Any, Tuple
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, HRFlowable, Table, TableStyle
from reportlab.lib.units import inch

from resume_engine.tailor import TailoredResumeData


class ResumeRenderer:
    """Renders tailored resumes into ATS-compliant Markdown and ReportLab PDF formats."""

    @staticmethod
    def render_markdown(data: TailoredResumeData) -> str:
        """Render clean, structured, ATS-friendly markdown text."""
        md_lines = []

        # 1. Header
        md_lines.append(f"# {data.full_name.upper()}")
        contact_parts = []
        if data.email:
            contact_parts.append(f"Email: {data.email}")
        if data.phone:
            contact_parts.append(f"Phone: {data.phone}")
        if data.location:
            contact_parts.append(f"Location: {data.location}")
        if data.portfolio_url:
            contact_parts.append(f"Portfolio: {data.portfolio_url}")
        if data.github_url:
            contact_parts.append(f"GitHub: {data.github_url}")
        if data.linkedin_url:
            contact_parts.append(f"LinkedIn: {data.linkedin_url}")

        if contact_parts:
            md_lines.append(" | ".join(contact_parts))
        md_lines.append("")

        # 2. Professional Summary
        md_lines.append("## PROFESSIONAL SUMMARY")
        md_lines.append(data.summary)
        md_lines.append("")

        # 3. Technical Skills
        md_lines.append("## TECHNICAL SKILLS")
        for cat, skills in data.skills_by_category.items():
            if skills:
                md_lines.append(f"- **{cat}**: {', '.join(skills)}")
        md_lines.append("")

        # 4. Work Experience
        if data.work_experience:
            md_lines.append("## WORK EXPERIENCE")
            for exp in data.work_experience:
                comp = exp.get("company", "Company")
                role = exp.get("role", "Software Engineer")
                duration = exp.get("duration", exp.get("duration_months", ""))
                dur_str = f" ({duration} mos)" if isinstance(duration, int) else (f" | {duration}" if duration else "")
                md_lines.append(f"### {role} — {comp}{dur_str}")
                
                bullets = exp.get("bullet_points") or exp.get("achievements") or []
                for b in bullets:
                    md_lines.append(f"- {b}")
                md_lines.append("")

        # 5. Technical Projects
        if data.projects:
            md_lines.append("## TECHNICAL PROJECTS")
            for proj in data.projects:
                title = proj.get("title", "Project")
                techs = proj.get("technologies") or []
                tech_str = f" [{', '.join(techs)}]" if techs else ""
                md_lines.append(f"### {title}{tech_str}")
                
                desc = proj.get("description")
                if desc:
                    md_lines.append(f"*{desc}*")
                
                bullets = proj.get("bullet_points") or []
                for b in bullets:
                    md_lines.append(f"- {b}")
                md_lines.append("")

        # 6. Education
        if data.education:
            md_lines.append("## EDUCATION")
            for edu in data.education:
                deg = edu.get("degree", "").upper()
                major = edu.get("major", "")
                inst = edu.get("institution", "")
                grad = edu.get("graduation_year", "")
                grad_str = f" | Class of {grad}" if grad else ""
                deg_str = f"{deg} in {major}" if major else deg
                md_lines.append(f"- **{deg_str}** — {inst}{grad_str}")
            md_lines.append("")

        return "\n".join(md_lines)

    @staticmethod
    def render_pdf(data: TailoredResumeData, output_path: str | Path) -> Tuple[str, str]:
        """Render ATS-compliant PDF using ReportLab and return (file_path, sha256_hash)."""
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        doc = SimpleDocTemplate(
            str(output_path),
            pagesize=letter,
            rightMargin=0.5 * inch,
            leftMargin=0.5 * inch,
            topMargin=0.5 * inch,
            bottomMargin=0.5 * inch
        )

        styles = getSampleStyleSheet()

        # Custom ATS-friendly styles (Clean Helvetica, standard points)
        title_style = ParagraphStyle(
            'ATSTitle',
            parent=styles['Heading1'],
            fontName='Helvetica-Bold',
            fontSize=18,
            leading=22,
            alignment=1, # Center
            textColor=colors.HexColor("#1A202C")
        )

        contact_style = ParagraphStyle(
            'ATSContact',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=8.5,
            leading=11,
            alignment=1, # Center
            textColor=colors.HexColor("#4A5568")
        )

        section_heading_style = ParagraphStyle(
            'ATSSectionHeading',
            parent=styles['Heading2'],
            fontName='Helvetica-Bold',
            fontSize=11,
            leading=14,
            textColor=colors.HexColor("#2B6CB0"),
            spaceBefore=6,
            spaceAfter=2
        )

        body_style = ParagraphStyle(
            'ATSBody',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=9,
            leading=12,
            textColor=colors.HexColor("#2D3748")
        )

        bullet_style = ParagraphStyle(
            'ATSBullet',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=8.5,
            leading=11.5,
            leftIndent=12,
            firstLineIndent=-8,
            textColor=colors.HexColor("#2D3748")
        )

        story = []

        # 1. Candidate Name Header
        story.append(Paragraph(data.full_name.upper(), title_style))
        story.append(Spacer(1, 3))

        # Contact info
        contacts = []
        if data.email:
            contacts.append(data.email)
        if data.phone:
            contacts.append(data.phone)
        if data.location:
            contacts.append(data.location)
        if data.portfolio_url:
            contacts.append(data.portfolio_url)
        if data.github_url:
            contacts.append(data.github_url)

        if contacts:
            story.append(Paragraph(" • ".join(contacts), contact_style))
        story.append(Spacer(1, 6))
        story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#CBD5E0"), spaceAfter=6))

        # 2. Professional Summary
        story.append(Paragraph("PROFESSIONAL SUMMARY", section_heading_style))
        story.append(Paragraph(data.summary, body_style))
        story.append(Spacer(1, 6))

        # 3. Technical Skills
        story.append(Paragraph("TECHNICAL SKILLS", section_heading_style))
        for cat, skills in data.skills_by_category.items():
            if skills:
                skill_line = f"<b>{cat}:</b> {', '.join(skills)}"
                story.append(Paragraph(skill_line, body_style))
        story.append(Spacer(1, 6))

        # 4. Work Experience
        if data.work_experience:
            story.append(Paragraph("WORK EXPERIENCE", section_heading_style))
            for exp in data.work_experience:
                comp = exp.get("company", "Company")
                role = exp.get("role", "Software Engineer")
                dur = exp.get("duration", exp.get("duration_months", ""))
                dur_str = f" ({dur} mos)" if isinstance(dur, int) else (f" | {dur}" if dur else "")
                header_text = f"<b>{role}</b> — {comp}{dur_str}"
                story.append(Paragraph(header_text, body_style))
                
                bullets = exp.get("bullet_points") or exp.get("achievements") or []
                for b in bullets:
                    story.append(Paragraph(f"• {b}", bullet_style))
                story.append(Spacer(1, 4))
            story.append(Spacer(1, 4))

        # 5. Technical Projects
        if data.projects:
            story.append(Paragraph("TECHNICAL PROJECTS", section_heading_style))
            for proj in data.projects:
                title = proj.get("title", "Project")
                techs = proj.get("technologies") or []
                tech_str = f" <i>({', '.join(techs)})</i>" if techs else ""
                story.append(Paragraph(f"<b>{title}</b>{tech_str}", body_style))
                
                bullets = proj.get("bullet_points") or []
                for b in bullets:
                    story.append(Paragraph(f"• {b}", bullet_style))
                story.append(Spacer(1, 4))
            story.append(Spacer(1, 4))

        # 6. Education
        if data.education:
            story.append(Paragraph("EDUCATION", section_heading_style))
            for edu in data.education:
                deg = edu.get("degree", "").upper()
                major = edu.get("major", "")
                inst = edu.get("institution", "")
                grad = edu.get("graduation_year", "")
                grad_str = f" | Class of {grad}" if grad else ""
                deg_str = f"<b>{deg} in {major}</b>" if major else f"<b>{deg}</b>"
                edu_line = f"{deg_str} — {inst}{grad_str}"
                story.append(Paragraph(edu_line, body_style))
            story.append(Spacer(1, 6))

        # Build document
        doc.build(story)

        # Compute SHA-256 integrity hash
        sha256 = hashlib.sha256()
        with open(output_path, "rb") as f:
            while chunk := f.read(8192):
                sha256.update(chunk)
        file_hash = sha256.hexdigest()

        return str(output_path), file_hash
