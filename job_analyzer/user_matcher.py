"""User-specific multi-dimensional job matching engine.

Evaluates global canonical jobs against individual user profiles and preferences.
Enforces the Remote Hard-Gate before computing match scores, applies the 5-factor
weighted scoring formula, updates JobAnalysis, routes by action thresholds
(<60%, 60-80%, >80%), and dispatches high-priority notifications.
"""

from __future__ import annotations
import re
from typing import Dict, Any, List, Optional, Set, Tuple
from sqlalchemy.orm import Session

from database.models import (
    User as UserModel,
    UserProfile,
    UserPreferences,
    Job as JobModel,
    JobAnalysis,
    UserJobMatch,
    Notification
)
from job_analyzer.geo_eligibility import GeographicEligibilityGate

# Standard taxonomy of technical skills for precision matching
TECH_SKILL_TAXONOMY = {
    # Programming Languages
    "python": "Python",
    "javascript": "JavaScript",
    "typescript": "TypeScript",
    "golang": "Go",
    "go": "Go",
    "rust": "Rust",
    "c++": "C++",
    "c": "C",
    "java": "Java",
    "sql": "SQL",
    "bash": "Bash",
    "shell": "Shell",
    "ruby": "Ruby",
    "php": "PHP",
    
    # Frameworks & Libraries
    "fastapi": "FastAPI",
    "flask": "Flask",
    "django": "Django",
    "react": "React",
    "next.js": "Next.js",
    "vue": "Vue",
    "node.js": "Node.js",
    "nodejs": "Node.js",
    "express": "Express",
    "pytorch": "PyTorch",
    "tensorflow": "TensorFlow",
    
    # Cloud & DevOps
    "aws": "AWS",
    "gcp": "GCP",
    "azure": "Azure",
    "docker": "Docker",
    "kubernetes": "Kubernetes",
    "terraform": "Terraform",
    "linux": "Linux",
    "git": "Git",
    "github actions": "GitHub Actions",
    "ci/cd": "CI/CD",
    "ansible": "Ansible",
    
    # Cybersecurity & AppSec
    "cybersecurity": "Cybersecurity",
    "jwt": "JWT",
    "oauth": "OAuth",
    "oauth2": "OAuth2",
    "owasp": "OWASP",
    "burp suite": "Burp Suite",
    "wireshark": "Wireshark",
    "penetration testing": "Penetration Testing",
    "devsecops": "DevSecOps",
    
    # Databases & Storage
    "postgresql": "PostgreSQL",
    "postgres": "PostgreSQL",
    "mysql": "MySQL",
    "mongodb": "MongoDB",
    "redis": "Redis",
    "sqlite": "SQLite",
    "raft": "Raft",
    
    # AI & Automation
    "machine learning": "Machine Learning",
    "artificial intelligence": "AI",
    "ai": "AI",
    "llm": "LLM",
    "nlp": "NLP",
    "n8n": "n8n"
}

# Domains mapping keywords
DOMAIN_MAPPINGS = {
    "software_engineering": ["software", "backend", "full-stack", "fullstack", "frontend", "api", "systems", "microservices", "developer", "engineer"],
    "ai_ml": ["machine learning", "ai", "artificial intelligence", "deep learning", "llm", "nlp", "computer vision", "data science"],
    "cybersecurity": ["security", "cybersecurity", "infosec", "appsec", "penetration", "vulnerability", "devsecops", "soc", "owasp"],
    "cloud": ["cloud", "aws", "gcp", "azure", "infrastructure", "serverless", "cloud engineer"],
    "devops_devsecops": ["devops", "devsecops", "ci/cd", "kubernetes", "docker", "terraform", "sre", "reliability"]
}


class UserJobMatchingEngine:
    """Computes personalized multi-factor match scores and eligibility for users."""

    def __init__(self, session: Session):
        self.session = session

    def extract_job_technical_skills(self, text: str) -> List[str]:
        """Extract technical skills mentioned in the job text based on taxonomy."""
        text_lower = text.lower()
        found_skills = []
        for kw, canonical in TECH_SKILL_TAXONOMY.items():
            pattern = r"\b" + re.escape(kw) + r"\b"
            if re.search(pattern, text_lower):
                if canonical not in found_skills:
                    found_skills.append(canonical)
        return found_skills

    def detect_job_seniority(self, title: str, description: str) -> Tuple[str, Optional[int]]:
        """Detect seniority level and minimum required years from job text."""
        full_text = f"{title} {description}".lower()
        
        # Years extraction regex (e.g. '3+ years of experience', '5 years experience')
        years_match = re.search(r"(\d+)\+?\s*(?:to\s*\d+\s*)?years?(?:\s+of)?\s+experience", full_text)
        required_years = int(years_match.group(1)) if years_match else None

        title_lower = title.lower()
        if any(w in title_lower for w in ["intern", "internship", "co-op"]):
            return "Internship", required_years or 0
        if any(w in title_lower for w in ["junior", "entry", "associate", "graduate", "new grad"]):
            return "Entry-Level", required_years or 0
        if any(w in title_lower for w in ["lead", "staff", "principal", "architect", "director", "head"]):
            return "Lead/Staff", required_years or 5
        if "senior" in title_lower or "sr." in title_lower:
            return "Senior", required_years or 5
        if required_years is not None:
            if required_years >= 5:
                return "Senior", required_years
            elif required_years >= 2:
                return "Mid-Level", required_years
            else:
                return "Entry-Level", required_years
        
        return "Mid-Level", None

    def identify_job_domains(self, title: str, description: str) -> List[str]:
        """Classify job into one or more priority technical domains."""
        full_text = f"{title} {description}".lower()
        matched_domains = []
        for domain, keywords in DOMAIN_MAPPINGS.items():
            if any(re.search(r"\b" + re.escape(kw) + r"\b", full_text) for kw in keywords):
                matched_domains.append(domain)
        return matched_domains

    def _build_gate_rejection(
        self,
        user_id: str,
        job: JobModel,
        existing_match: Optional[UserJobMatch],
        gate_status: str,
        reasoning: str
    ) -> UserJobMatch:
        """Create or update UserJobMatch as strictly ineligible with score 0.0."""
        match_record = existing_match or UserJobMatch(user_id=user_id, job_id=job.job_id)
        match_record.overall_match_score = 0.0
        match_record.technical_match_score = 0.0
        match_record.experience_match_score = 0.0
        match_record.education_match_score = 0.0
        match_record.project_match_score = 0.0
        match_record.domain_match_score = 0.0
        match_record.role_preference_score = 0.0
        match_record.eligibility_status = gate_status
        match_record.reasoning = reasoning
        match_record.matched_skills_json = []
        match_record.missing_skills_json = []
        match_record.strong_matches_json = []
        match_record.weak_matches_json = []

        if not existing_match:
            self.session.add(match_record)
        self.session.commit()
        return match_record

    def calculate_project_relevance(
        self,
        projects: Optional[List[Dict[str, Any]]],
        job_required_tech: List[str],
        job_domains: List[str],
        domain_score: float,
        is_technical_domain: bool
    ) -> Tuple[float, str]:
        """Calculate deterministic project relevance against job requirements."""
        if not is_technical_domain:
            return 10.0, "Non-technical role; portfolio projects not applicable."

        if not projects:
            return domain_score, "No portfolio projects recorded in master profile; scored based on general domain alignment."

        req_set = {s.lower() for s in job_required_tech}
        matching_projects = 0
        total_projects = len(projects)
        matched_titles = []

        for p in projects:
            title = str(p.get("title", ""))
            desc = str(p.get("description", ""))
            p_techs = p.get("technologies") or p.get("tech_stack") or []
            if isinstance(p_techs, str):
                p_techs = [t.strip() for t in p_techs.split(",")]
            p_text = f"{title} {desc} {' '.join(p_techs)}".lower()

            p_matched = [req for req in req_set if req in p_text]
            if p_matched or any(d.replace("_", " ") in p_text for d in job_domains):
                matching_projects += 1
                matched_titles.append(title or "Project")

        if matching_projects > 0:
            ratio = matching_projects / total_projects
            score = min(95.0, 75.0 + (ratio * 20.0))
            details = f"{matching_projects} of {total_projects} projects demonstrate required technologies/domains ({', '.join(matched_titles[:2])})."
            return round(score, 1), details
        else:
            return 60.0, f"Candidate has {total_projects} projects, but none directly target the required technologies."

    def calculate_education_match(
        self,
        education_records: Optional[List[Dict[str, Any]]],
        job_text: str
    ) -> Tuple[float, str]:
        """Calculate deterministic education alignment between candidate and job."""
        job_lower = job_text.lower()
        tech_majors = [
            "computer science", "software engineering", "computer engineering",
            "information technology", "data science", "cybersecurity",
            "electrical engineering"
        ]

        if not education_records:
            return 60.0, "No formal education records listed in profile; neutral baseline applied."

        has_tech_degree = False
        has_degree = False
        degree_labels = []

        for edu in education_records:
            degree = str(edu.get("degree", ""))
            major = str(edu.get("major", "")).lower()
            if degree:
                has_degree = True
                degree_labels.append(f"{degree} in {edu.get('major', 'Technical discipline')}")
            if any(tm in major for tm in tech_majors):
                has_tech_degree = True

        if has_tech_degree:
            label = degree_labels[0] if degree_labels else "Computer Science"
            if "master" in job_lower or "phd" in job_lower:
                has_advanced = any(
                    "master" in str(e.get("degree", "")).lower() or "phd" in str(e.get("degree", "")).lower()
                    for e in education_records
                )
                score = 95.0 if has_advanced else 80.0
                return score, f"Technical degree held ({label}); advanced degree {'confirmed' if has_advanced else 'preferred by job'}."
            return 90.0, f"Candidate holds relevant accredited technical degree ({label})."
        elif has_degree:
            label = degree_labels[0] if degree_labels else "Degree"
            return 75.0, f"Candidate holds degree in alternate field ({label})."
        else:
            return 60.0, "Education background listed without completed formal degree."

    def calculate_experience_match(
        self,
        work_exp: Optional[List[Dict[str, Any]]],
        freelance_exp: Optional[List[Dict[str, Any]]],
        seniority_level: str,
        required_years: Optional[int]
    ) -> Tuple[float, str]:
        """Calculate experience match and seniority alignment."""
        total_months = 0
        all_exp = list(work_exp or []) + list(freelance_exp or [])

        for exp in all_exp:
            months = exp.get("duration_months")
            if months and isinstance(months, (int, float)):
                total_months += int(months)
            else:
                total_months += 12  # Estimate 1 yr if unspecified

        approx_years = round(total_months / 12, 1)

        if seniority_level in ["Internship", "Entry-Level"]:
            if approx_years <= 2.5:
                return 95.0, f"Optimal seniority fit: {seniority_level} aligns with early-career profile ({approx_years} yrs experience)."
            else:
                return 85.0, f"Candidate has {approx_years} yrs experience; well-qualified for entry-level role."

        elif seniority_level == "Mid-Level":
            if required_years and required_years > 3 and approx_years < 2.0:
                return 65.0, f"Role specifies {required_years}+ years; candidate has ~{approx_years} yrs experience."
            elif approx_years >= 2.0 or not required_years:
                return 80.0, f"Mid-level role aligns reasonably with candidate's {approx_years} yrs experience."
            else:
                return 70.0, f"Candidate has {approx_years} yrs experience for mid-level position."

        elif seniority_level in ["Senior", "Lead/Staff"]:
            if approx_years >= 5.0:
                return 90.0, f"Senior experience confirmed ({approx_years} yrs)."
            else:
                req_str = f"{required_years}+" if required_years else "5+"
                return 40.0, f"Seniority gap: role requires {req_str} years leadership/systems experience; candidate has ~{approx_years} yrs."

        return 70.0, f"General experience alignment ({approx_years} yrs experience)."

    def evaluate_user_match(
        self,
        user_id: str,
        job: JobModel,
        require_verified: bool = False
    ) -> UserJobMatch:
        """Evaluate a global job against a user's profile and preferences using 5-factor scoring."""
        # 1. Fetch user profile and preferences
        profile = self.session.query(UserProfile).filter_by(user_id=user_id).first()
        preferences = self.session.query(UserPreferences).filter_by(user_id=user_id).first()

        existing_match = self.session.query(UserJobMatch).filter_by(
            user_id=user_id,
            job_id=job.job_id
        ).first()

        # ---------------------------------------------------------------------
        # GATE 1: Remote Hard-Gate Check
        # ---------------------------------------------------------------------
        requires_remote = preferences.remote_only if preferences else True
        if requires_remote:
            eligible_remote_statuses = {
                "FULLY_REMOTE", "REMOTE_INTERNSHIP", "REMOTE_PART_TIME", "REMOTE_CONTRACT"
            }
            if job.remote_status not in eligible_remote_statuses:
                return self._build_gate_rejection(
                    user_id=user_id,
                    job=job,
                    existing_match=existing_match,
                    gate_status="INELIGIBLE_REMOTE_GATE",
                    reasoning=f"Rejected by Remote Hard-Gate: role is {job.remote_status}, but user requires fully remote."
                )

        # ---------------------------------------------------------------------
        # GATE 2: Legitimacy Verification Gate
        # ---------------------------------------------------------------------
        if job.status == "REJECTED" or job.legitimacy_status in ["REJECTED", "SUSPICIOUS"]:
            return self._build_gate_rejection(
                user_id=user_id,
                job=job,
                existing_match=existing_match,
                gate_status="INELIGIBLE_VERIFICATION_GATE",
                reasoning=(
                    f"Rejected by Verification Gate: Job legitimacy status is '{job.legitimacy_status}' "
                    f"(status '{job.status}'). Unverified or suspicious listings cannot proceed to application."
                )
            )

        if require_verified and job.status != "VERIFIED":
            return self._build_gate_rejection(
                user_id=user_id,
                job=job,
                existing_match=existing_match,
                gate_status="INELIGIBLE_UNVERIFIED_GATE",
                reasoning=(
                    f"Rejected by Verification Gate: Job status is '{job.status}'. "
                    f"Verification must be complete before application matching."
                )
            )

        # ---------------------------------------------------------------------
        # GATE 3: Geographic Eligibility Gate
        # ---------------------------------------------------------------------
        if job.geographic_restriction and job.geographic_restriction.strip().lower() not in ["worldwide", "anywhere", "global", "unknown"]:
            geo_gate = GeographicEligibilityGate()
            user_countries = preferences.authorized_countries_json if preferences else None
            user_location = profile.location if profile else None
            geo_res = geo_gate.evaluate(
                job_restriction=job.geographic_restriction,
                user_authorized_countries=user_countries,
                user_location=user_location
            )
            if not geo_res.is_eligible:
                return self._build_gate_rejection(
                    user_id=user_id,
                    job=job,
                    existing_match=existing_match,
                    gate_status="INELIGIBLE_GEO_GATE",
                    reasoning=f"Rejected by Geographic Eligibility Gate: {geo_res.reason}"
                )

        # 3. Extract user ground truth skills
        user_skills_set: Set[str] = set()
        user_skills_display: Dict[str, str] = {}
        if profile and profile.skills_json:
            for cat, skills in profile.skills_json.items():
                if isinstance(skills, list):
                    for s in skills:
                        if isinstance(s, str):
                            sl = s.strip().lower()
                            user_skills_set.add(sl)
                            user_skills_display[sl] = s.strip()

        # 4. Extract Job Technical Skills & Populate JobAnalysis
        job_full_text = f"{job.role} {job.description}"
        job_required_tech = self.extract_job_technical_skills(job_full_text)
        seniority_level, required_years = self.detect_job_seniority(job.role, job.description)
        job_domains = self.identify_job_domains(job.role, job.description)

        # Update or create JobAnalysis
        job_analysis = self.session.query(JobAnalysis).filter_by(job_id=job.job_id).first()
        if not job_analysis:
            job_analysis = JobAnalysis(job_id=job.job_id)
            self.session.add(job_analysis)
        job_analysis.technical_domains_json = job_domains
        job_analysis.required_skills_json = job_required_tech
        job_analysis.seniority_level = seniority_level
        job_analysis.summary = f"{job.role} at {job.company} ({seniority_level}). Required skills: {', '.join(job_required_tech[:6]) if job_required_tech else 'General software engineering'}."

        # 5. Factor 1: Technical Skill Match (Weight: 0.40)
        # Ground Truth Guarantee: matched_skills can ONLY contain skills present in user profile
        matched_skills: List[str] = []
        missing_skills: List[str] = []

        for req_skill in job_required_tech:
            req_lower = req_skill.lower()
            if req_lower in user_skills_set or any(us in req_lower or req_lower in us for us in user_skills_set):
                matched_skills.append(req_skill)
            else:
                missing_skills.append(req_skill)

        is_technical_domain = bool(job_domains)

        if job_required_tech:
            tech_match_ratio = len(matched_skills) / len(job_required_tech)
            technical_score = min(100.0, tech_match_ratio * 100.0)
        elif is_technical_domain:
            # Baseline when role is technical but does not list specific stack keywords
            technical_score = 70.0
        else:
            # Entirely non-technical role (retail, store operations, cashier, etc.)
            technical_score = 0.0

        # 6. Factor 2: Experience / Seniority Match (Weight: 0.20)
        experience_score, exp_reason = self.calculate_experience_match(
            work_exp=profile.work_experience_json if profile else None,
            freelance_exp=profile.freelance_experience_json if profile else None,
            seniority_level=seniority_level,
            required_years=required_years
        )

        # 7. Factor 3: Domain / Industry Relevance (Weight: 0.15)
        preferred_cats = [c.lower() for c in (preferences.preferred_categories_json if preferences and preferences.preferred_categories_json else [])]
        domain_match_found = False
        for jd in job_domains:
            if any(jd.replace("_", " ") in pc or pc in jd.replace("_", " ") for pc in preferred_cats):
                domain_match_found = True
                break

        if domain_match_found:
            domain_score = 95.0
        elif is_technical_domain:
            domain_score = 75.0
        else:
            domain_score = 10.0

        # 8. Factor 4: Role Type & Preference Alignment (Weight: 0.15)
        if not is_technical_domain:
            role_pref_score = 15.0
        else:
            role_pref_score = 80.0
            preferred_types = [t.lower() for t in (preferences.preferred_employment_types_json if preferences and preferences.preferred_employment_types_json else [])]
            if preferred_types:
                role_lower = f"{job.role} {seniority_level}".lower()
                if any(pt in role_lower for pt in preferred_types):
                    role_pref_score = 95.0
                else:
                    role_pref_score = 70.0

        # 9. Factor 5: Education Match (Weight: 0.10)
        education_score, edu_reason = self.calculate_education_match(
            education_records=profile.education_json if profile else None,
            job_text=job_full_text
        )

        # 10. Factor 6: Project Relevance (Evaluated from profile.projects_json)
        project_score, proj_reason = self.calculate_project_relevance(
            projects=profile.projects_json if profile else None,
            job_required_tech=job_required_tech,
            job_domains=job_domains,
            domain_score=domain_score,
            is_technical_domain=is_technical_domain
        )

        # 11. Consolidated 5-Factor Weighted Score Calculation
        # Weights: Tech (0.40), Exp (0.20), Project/Domain (0.15), Role Pref (0.15), Edu (0.10)
        overall_score = round(
            (technical_score * 0.40) +
            (experience_score * 0.20) +
            (project_score * 0.15) +
            (role_pref_score * 0.15) +
            (education_score * 0.10),
            1
        )

        # 12. Initial Match Policy Action Routing
        # Below 60%: Do not apply; mark as a poor match
        # 60-80%: Eligible for resume tailoring and potential auto-apply subject to user authorization
        # Above 80%: High priority; tailor resume & notify user; do not auto-submit by default
        min_thresh = preferences.min_match_score if preferences else 60.0
        high_thresh = preferences.high_priority_threshold if preferences else 80.0

        if overall_score < min_thresh:
            eligibility = "REJECT_UNDER_THRESHOLD"
            policy_action = f"DO NOT APPLY: Match score {overall_score}% is below minimum threshold of {min_thresh}% (poor match)."
        elif overall_score <= high_thresh:
            eligibility = "ELIGIBLE_AUTO_APPLY"
            policy_action = (
                f"ELIGIBLE FOR TAILORING: Match score {overall_score}% satisfies 60-80% criteria. "
                f"Eligible for resume tailoring and potential automated application (dry-run mode)."
            )
        else:
            eligibility = "HIGH_PRIORITY_REVIEW"
            policy_action = (
                f"HIGH PRIORITY OPPORTUNITY: Exceptional match score {overall_score}% (> {high_thresh}%). "
                f"Flagged for high-priority notification and candidate review; auto-submit disabled by default."
            )

            # Automatically dispatch High-Priority Notification if not already generated
            existing_notif = self.session.query(Notification).filter_by(
                user_id=user_id,
                notification_type="HIGH_MATCH",
                title=f"High Match Opportunity ({overall_score}%): {job.company} - {job.role}"
            ).first()
            if not existing_notif:
                notif = Notification(
                    user_id=user_id,
                    notification_type="HIGH_MATCH",
                    title=f"High Match Opportunity ({overall_score}%): {job.company} - {job.role}",
                    message=f"Found exceptional {overall_score}% match for '{job.role}' at {job.company}. Review the breakdown before submitting.",
                    payload_json={
                        "job_id": job.job_id,
                        "overall_score": overall_score,
                        "technical_score": round(technical_score, 1),
                        "matched_skills": matched_skills,
                        "missing_skills": missing_skills,
                        "company": job.company,
                        "role": job.role
                    }
                )
                self.session.add(notif)

        # 13. Detailed Transparent Reasoning Explanation
        reasoning = (
            f"{policy_action}\n\n"
            f"Score Explanation & Disclaimer: This match score ({overall_score}%) evaluates profile qualification alignment against job requirements. "
            f"It does not represent an objective probability of hire.\n\n"
            f"Dimension Breakdown:\n"
            f"- Technical Skills Match ({round(technical_score, 1)}%): Matched [{', '.join(matched_skills) if matched_skills else 'None'}], Missing [{', '.join(missing_skills) if missing_skills else 'None'}].\n"
            f"- Experience / Seniority ({round(experience_score, 1)}%): {exp_reason}\n"
            f"- Education Match ({round(education_score, 1)}%): {edu_reason}\n"
            f"- Project Relevance ({round(project_score, 1)}%): {proj_reason}\n"
            f"- Domain & Preferences ({round(domain_score, 1)}% / {round(role_pref_score, 1)}%): Target domains: {', '.join(job_domains) if job_domains else 'General Software Engineering'}."
        )

        # 14. Save UserJobMatch record
        match_record = existing_match or UserJobMatch(user_id=user_id, job_id=job.job_id)
        match_record.overall_match_score = overall_score
        match_record.technical_match_score = round(technical_score, 1)
        match_record.experience_match_score = round(experience_score, 1)
        match_record.education_match_score = round(education_score, 1)
        match_record.project_match_score = round(project_score, 1)
        match_record.domain_match_score = round(domain_score, 1)
        match_record.role_preference_score = round(role_pref_score, 1)
        match_record.eligibility_status = eligibility
        match_record.matched_skills_json = matched_skills
        match_record.missing_skills_json = missing_skills
        match_record.strong_matches_json = matched_skills[:5]
        match_record.weak_matches_json = missing_skills[:5]
        match_record.reasoning = reasoning

        if not existing_match:
            self.session.add(match_record)
        self.session.commit()
        return match_record

    def evaluate_all_verified_jobs_for_user(self, user_id: str) -> List[UserJobMatch]:
        """Evaluate all jobs with status VERIFIED for a specific user."""
        verified_jobs = self.session.query(JobModel).filter_by(status="VERIFIED").all()
        matches = []
        for job in verified_jobs:
            m = self.evaluate_user_match(user_id=user_id, job=job)
            matches.append(m)
        return matches
