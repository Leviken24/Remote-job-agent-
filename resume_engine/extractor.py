"""Structured data extractor for parsed resumes.

Provides deterministic heuristic NLP extraction, keyword categorization,
and optional Ollama LLM enrichment to build Master Profile components.
"""

from __future__ import annotations
import re
import json
from typing import Dict, Any, List, Optional
import requests

from config.settings import settings


# Predefined technical taxonomy for accurate skill classification
KNOWN_LANGUAGES = {
    "python", "javascript", "typescript", "java", "c++", "c#", "c", "go", "golang",
    "rust", "ruby", "php", "scala", "kotlin", "swift", "sql", "bash", "shell", "r"
}

KNOWN_FRAMEWORKS = {
    "fastapi", "flask", "django", "express", "react", "react.js", "next.js", "vue",
    "vue.js", "angular", "node.js", "nodejs", "spring", "spring boot", "tailwind",
    "bootstrap", "graphql", "rest", "restful", "html5", "css3"
}

KNOWN_CLOUD = {
    "aws", "amazon web services", "azure", "gcp", "google cloud", "docker", "kubernetes",
    "terraform", "serverless", "lambda", "ec2", "s3", "cloudformation"
}

KNOWN_DEVOPS = {
    "git", "github", "gitlab", "ci/cd", "github actions", "jenkins", "linux",
    "ansible", "prometheus", "grafana", "nginx", "bash", "devsecops"
}

KNOWN_SECURITY = {
    "cybersecurity", "owasp", "penetration testing", "oauth", "oauth2", "jwt",
    "cryptography", "burp suite", "wireshark", "nmap", "vulnerability assessment",
    "siem", "soc", "iam", "zero trust", "network security"
}

KNOWN_AIML = {
    "machine learning", "deep learning", "ai", "artificial intelligence", "nlp",
    "computer vision", "pytorch", "tensorflow", "scikit-learn", "langchain",
    "ollama", "rag", "llm", "hugging face", "openai", "transformers", "pandas", "numpy"
}

KNOWN_DATABASES = {
    "postgresql", "postgres", "mysql", "sqlite", "mongodb", "redis", "supabase",
    "elasticsearch", "dynamodb", "mariadb", "cassandra"
}


def extract_contact_info(text: str) -> Dict[str, Optional[str]]:
    """Extract contact details like email, phone number, and social links."""
    # Email
    email_match = re.search(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", text)
    email = email_match.group(0) if email_match else None

    # Phone (common international & national patterns)
    phone_match = re.search(
        r"(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}|\+?\d{10,14}",
        text
    )
    phone = phone_match.group(0).strip() if phone_match else None

    # GitHub URL / username (handling github.com/user or user@github.com)
    github_match = re.search(r"(?:https?://)?(?:www\.)?github\.com/([a-zA-Z0-9_-]+)", text, re.IGNORECASE)
    if not github_match:
        github_match = re.search(r"([a-zA-Z0-9_-]+)@github\.com", text, re.IGNORECASE)
    github_url = f"https://github.com/{github_match.group(1)}" if github_match else None

    # LinkedIn
    linkedin_match = re.search(r"(?:https?://)?(?:www\.)?linkedin\.com/in/([a-zA-Z0-9_-]+)", text, re.IGNORECASE)
    linkedin_url = f"https://linkedin.com/in/{linkedin_match.group(1)}" if linkedin_match else None

    # Portfolio / generic personal website
    portfolio_match = re.search(r"(?:https?://)?([a-zA-Z0-9_-]+\.(?:dev|me|io|tech))", text, re.IGNORECASE)
    portfolio_url = f"https://{portfolio_match.group(1)}" if portfolio_match else None

    # Candidate Name
    candidate_name = "Candidate"
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    if lines:
        first_line = lines[0]
        # Check if first line contains title/tagline splitters
        name_part = re.split(r"(?:\||\baspiring\b|\bsoftware\b|\bdeveloper\b|\bengineer\b|\bcse\b|\bstudent\b)", first_line, flags=re.IGNORECASE)[0].strip()
        if name_part and len(name_part.split()) <= 4 and "@" not in name_part:
            candidate_name = name_part
        elif "@" not in first_line and len(first_line.split()) <= 4:
            candidate_name = first_line

    return {
        "full_name": candidate_name,
        "email": email,
        "phone": phone,
        "github_url": github_url,
        "linkedin_url": linkedin_url,
        "portfolio_url": portfolio_url,
    }


def classify_skills(text: str) -> Dict[str, List[str]]:
    """Classify technical terms mentioned in the resume text into taxonomy categories."""
    lowered = f" {text.lower()} "
    
    def find_in(vocab: set) -> List[str]:
        found = []
        for term in sorted(vocab, key=len, reverse=True):
            pattern = r"(?:\b|_)" + re.escape(term) + r"(?:\b|_)"
            if re.search(pattern, lowered):
                # Format properly
                term_lower = term.lower()
                if term_lower in {"aws", "gcp", "sql", "ai", "ml", "nlp", "rag", "llm", "jwt", "iam", "ci/cd", "owasp"}:
                    cap = term_lower.upper()
                elif term_lower in {"oauth", "oauth2"}:
                    cap = "OAuth2" if "2" in term_lower else "OAuth"
                elif term_lower in {"postgresql", "postgres"}:
                    cap = "PostgreSQL"
                elif term_lower in {"fastapi", "react.js", "vue.js", "node.js"}:
                    cap = "FastAPI" if term_lower == "fastapi" else term
                else:
                    cap = term.title()
                found.append(cap)
        return sorted(list(set(found)))

    return {
        "programming_languages": find_in(KNOWN_LANGUAGES),
        "frameworks_and_libraries": find_in(KNOWN_FRAMEWORKS),
        "cloud_technologies": find_in(KNOWN_CLOUD),
        "devops_and_tools": find_in(KNOWN_DEVOPS),
        "cybersecurity_knowledge": find_in(KNOWN_SECURITY),
        "ai_and_ml": find_in(KNOWN_AIML),
        "databases": find_in(KNOWN_DATABASES),
        "other_skills": []
    }


def extract_education(text: str) -> List[Dict[str, Any]]:
    """Extract education entries like degrees, graduation years, universities."""
    education_items = []
    
    # Common degree patterns
    degree_patterns = [
        r"(Bachelor(?:'s)?(?:\s+of\s+[A-Za-z\s]+)?|B\.?S\.?|B\.?Tech|B\.?E\.?|Master(?:'s)?(?:\s+of\s+[A-Za-z\s]+)?|M\.?S\.?|M\.?Tech|PhD|Associate)",
    ]
    
    # Look for graduation years between 2015 and 2030
    years = [int(y) for y in re.findall(r"\b(20[1-3][0-9])\b", text)]
    grad_year = max(years) if years else None

    # Detect college/university
    university_match = re.search(r"([A-Za-z\s]+(?:University|Institute|College|Academy))", text, re.IGNORECASE)
    institution = university_match.group(1).strip() if university_match else "Higher Education Institution"

    # Detect degree
    degree_found = "Bachelor of Science in Computer Science"
    for pat in degree_patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            degree_found = m.group(0).strip()
            break

    education_items.append({
        "institution": institution,
        "degree": degree_found,
        "major": "Computer Science / Related Field",
        "graduation_year": grad_year,
        "relevant_coursework": []
    })

    return education_items


def extract_projects_and_experience(text: str) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Parse project and experience sections cleanly."""
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    
    work_items = []
    project_items = []
    
    current_section = None
    
    action_verbs = {
        "built", "developed", "designed", "implemented", "created", "engineered",
        "configured", "deployed", "automated", "conducted", "led", "managed",
        "assisted", "analyzed", "seeking", "and", "or", "of", "to", "in", "with"
    }

    for line in lines:
        lower_line = line.lower()
        
        # Section headers
        if any(h in lower_line for h in ["work experience", "professional experience", "employment", "internships"]):
            current_section = "experience"
            continue
        elif any(h in lower_line for h in ["projects", "personal projects", "academic projects", "key projects"]):
            current_section = "projects"
            continue
        elif any(h in lower_line for h in ["education", "technical skills", "skills", "certifications", "achievements"]):
            current_section = "other"
            continue

        if current_section == "experience":
            if line.startswith(("-", "•", "*", "–")):
                if work_items:
                    work_items[-1]["bullet_points"].append(line.lstrip("-•*– ").strip())
            elif ("intern" in lower_line or "engineer" in lower_line or "developer" in lower_line) and len(line.split()) <= 7:
                work_items.append({
                    "company": "Organization",
                    "role": line,
                    "location": "Remote",
                    "is_remote": True,
                    "start_date": "2023",
                    "end_date": "Present",
                    "bullet_points": [],
                    "technologies_used": []
                })
            elif work_items and len(line) > 15:
                work_items[-1]["bullet_points"].append(line)

        elif current_section == "projects":
            words = line.split()
            first_word = words[0].lower().rstrip(",.:;") if words else ""
            
            is_bullet = line.startswith(("-", "•", "*", "–")) or first_word in action_verbs
            
            if is_bullet:
                bullet_text = line.lstrip("-•*– ").strip()
                if project_items:
                    project_items[-1]["highlights"].append(bullet_text)
                elif len(bullet_text) > 10:
                    project_items.append({
                        "name": "Technical Project",
                        "description": "",
                        "technologies": [],
                        "highlights": [bullet_text]
                    })
            elif 2 <= len(words) <= 12 and not line.endswith((".", ";")):
                project_items.append({
                    "name": line,
                    "description": "",
                    "technologies": [],
                    "highlights": []
                })
            elif project_items and len(line) > 15:
                project_items[-1]["highlights"].append(line)

    return work_items, project_items


def enrich_with_ollama(raw_text: str, timeout: int = 3) -> Optional[Dict[str, Any]]:
    """Optionally use local Ollama to parse complex unstructured resume text.
    
    Gracefully returns None if Ollama is unreachable.
    """
    try:
        url = f"{settings.ollama_base_url}/api/generate"
        prompt = f"""
You are a resume parser. Extract structured details from this resume text into JSON format.
Only return valid JSON with keys:
"full_name", "email", "phone", "summary", "skills": {{"programming_languages": [], "frameworks_and_libraries": [], "cloud_technologies": [], "devops_and_tools": [], "cybersecurity_knowledge": [], "ai_and_ml": [], "databases": []}}

RESUME TEXT:
{raw_text[:3000]}
"""
        resp = requests.post(
            url,
            json={
                "model": settings.ollama_model,
                "prompt": prompt,
                "stream": False,
                "format": "json"
            },
            timeout=timeout
        )
        if resp.status_code == 200:
            result = resp.json().get("response", "")
            return json.loads(result)
    except Exception:
        # Fall back silently to deterministic rule-based extractor
        pass
    return None


def extract_structured_resume_data(raw_text: str) -> Dict[str, Any]:
    """Master extraction function combining deterministic regex rules and optional LLM enrichment."""
    contact = extract_contact_info(raw_text)
    skills = classify_skills(raw_text)
    education = extract_education(raw_text)
    experience, projects = extract_projects_and_experience(raw_text)

    # Base structured data
    structured: Dict[str, Any] = {
        "full_name": contact["full_name"],
        "email": contact["email"] or "candidate@example.com",
        "phone": contact["phone"],
        "github_url": contact["github_url"],
        "linkedin_url": contact["linkedin_url"],
        "portfolio_url": contact["portfolio_url"],
        "summary": "Software engineer with experience in modern backend technologies and distributed systems.",
        "skills": skills,
        "education": education,
        "work_experience": experience,
        "projects": projects,
        "certifications": [],
        "achievements": []
    }

    # Attempt Ollama enrichment if available
    llm_data = enrich_with_ollama(raw_text)
    if llm_data and isinstance(llm_data, dict):
        if llm_data.get("full_name") and llm_data["full_name"] != "Candidate":
            structured["full_name"] = llm_data["full_name"]
        if llm_data.get("summary"):
            structured["summary"] = llm_data["summary"]
        if "skills" in llm_data and isinstance(llm_data["skills"], dict):
            for k, val in llm_data["skills"].items():
                if k in structured["skills"] and isinstance(val, list):
                    combined = list(set(structured["skills"][k] + [v for v in val if isinstance(v, str)]))
                    structured["skills"][k] = sorted(combined)

    return structured
