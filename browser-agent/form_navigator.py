"""Intelligent Form Navigator and Semantic DOM Analyzer.

Analyzes web forms, resolves input fields to candidate profile attributes,
detects sensitive questions, and identifies anti-bot/CAPTCHA challenges.
"""

from __future__ import annotations
import re
from typing import Dict, Any, List, Optional, Tuple
from bs4 import BeautifulSoup


class FormField:
    """Represents a discovered interactive form field."""

    def __init__(
        self,
        name: str,
        field_type: str,
        label: str = "",
        placeholder: str = "",
        required: bool = False,
        options: Optional[List[str]] = None
    ):
        self.name = name
        self.field_type = field_type  # text, email, tel, file, select, textarea, checkbox, radio
        self.label = label
        self.placeholder = placeholder
        self.required = required
        self.options = options or []

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "type": self.field_type,
            "label": self.label,
            "placeholder": self.placeholder,
            "required": self.required,
            "options": self.options
        }


class FormNavigator:
    """Parses and maps HTML forms against candidate profile data."""

    # Field matching regexes
    FIELD_PATTERNS = {
        "first_name": re.compile(r"\b(first_?name|fname|given_?name)\b", re.I),
        "last_name": re.compile(r"\b(last_?name|lname|family_?name|surname)\b", re.I),
        "full_name": re.compile(r"\b(full_?name|candidate_?name|^name$)\b", re.I),
        "email": re.compile(r"\b(email|email_?address)\b", re.I),
        "phone": re.compile(r"\b(phone|mobile|tel|telephone|phone_?number)\b", re.I),
        "resume": re.compile(r"\b(resume|cv|curriculum_?vitae|resume_?file|attachment)\b", re.I),
        "linkedin": re.compile(r"\b(linkedin|linkedin_?url|linkedin_?profile)\b", re.I),
        "github": re.compile(r"\b(github|github_?url|github_?profile)\b", re.I),
        "website": re.compile(r"\b(website|portfolio|personal_?site|url)\b", re.I),
    }

    # Sensitive Question Patterns
    SENSITIVE_PATTERNS = {
        "visa_sponsorship": re.compile(
            r"\b(visa\s+sponsorship|require\s+sponsorship|work\s+authorization|authorized\s+to\s+work|future\s+sponsorship)\b",
            re.I
        ),
        "desired_salary": re.compile(
            r"\b(desired\s+(\w+\s+)*salary|expected\s+(\w+\s+)*salary|salary\s+expectation|compensation\s+requirement|target\s+comp|desired\s+(\w+\s+)*compensation|expected\s+(\w+\s+)*compensation)\b",
            re.I
        ),
        "background_check": re.compile(
            r"\b(background\s+check|security\s+clearance|drug\s+screening)\b",
            re.I
        )
    }

    # CAPTCHA patterns in HTML
    CAPTCHA_SELECTORS = [
        "iframe[src*='recaptcha']",
        "div[class*='g-recaptcha']",
        "div[class*='h-captcha']",
        "iframe[src*='hcaptcha']",
        "div[id*='turnstile']",
        "div[class*='cf-turnstile']",
        "iframe[src*='challenges.cloudflare.com']"
    ]

    def parse_form_html(self, html_content: str) -> Dict[str, Any]:
        """Extract interactive fields, detect sensitive questions, and flag CAPTCHAs."""
        soup = BeautifulSoup(html_content, "html.parser")

        # 1. Check for CAPTCHAs
        has_captcha = False
        captcha_type = None
        for sel in self.CAPTCHA_SELECTORS:
            if soup.select(sel):
                has_captcha = True
                if "hcaptcha" in sel or "h-captcha" in sel:
                    captcha_type = "hCaptcha"
                elif "recaptcha" in sel:
                    captcha_type = "reCAPTCHA"
                elif "turnstile" in sel or "cloudflare" in sel:
                    captcha_type = "Cloudflare Turnstile"
                else:
                    captcha_type = "Generic CAPTCHA"
                break

        # 2. Extract Fields
        fields: List[FormField] = []
        for tag in soup.find_all(["input", "textarea", "select"]):
            tag_name = tag.get("name") or tag.get("id") or ""
            input_type = tag.get("type", "text").lower() if tag.name == "input" else tag.name
            
            if input_type in ["hidden", "submit", "button", "reset"]:
                continue

            # Associated label
            label_text = ""
            tag_id = tag.get("id")
            if tag_id:
                lbl = soup.find("label", attrs={"for": tag_id})
                if lbl:
                    label_text = lbl.get_text(strip=True)
            if not label_text and tag.parent and tag.parent.name == "label":
                label_text = tag.parent.get_text(strip=True)

            placeholder = tag.get("placeholder", "")
            required = tag.has_attr("required") or "required" in tag.get("class", [])

            options = []
            if tag.name == "select":
                options = [opt.get_text(strip=True) for opt in tag.find_all("option")]

            fields.append(FormField(
                name=tag_name,
                field_type=input_type,
                label=label_text,
                placeholder=placeholder,
                required=required,
                options=options
            ))

        # 3. Detect Sensitive Questions
        sensitive_questions: List[Dict[str, str]] = []
        page_text = soup.get_text(separator=" ")

        for cat, pattern in self.SENSITIVE_PATTERNS.items():
            for f in fields:
                combined_desc = f"{f.label} {f.placeholder} {f.name}"
                if pattern.search(combined_desc):
                    sensitive_questions.append({
                        "category": cat,
                        "field_name": f.name,
                        "label": f.label or f.placeholder or f.name
                    })

        return {
            "has_captcha": has_captcha,
            "captcha_type": captcha_type,
            "fields": [f.to_dict() for f in fields],
            "sensitive_questions": sensitive_questions
        }

    def map_candidate_data(
        self,
        form_fields: List[Dict[str, Any]],
        candidate_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Map candidate profile data to identified form fields."""
        mapped_data: Dict[str, Any] = {}

        for field in form_fields:
            fname = field["name"]
            ftype = field["type"]
            flabel = field["label"]
            fplace = field["placeholder"]
            combined = f"{fname} {flabel} {fplace}".lower()

            if ftype == "file" or self.FIELD_PATTERNS["resume"].search(combined):
                mapped_data[fname] = candidate_data.get("resume_pdf_path", "")
            elif self.FIELD_PATTERNS["first_name"].search(combined):
                mapped_data[fname] = candidate_data.get("first_name", "")
            elif self.FIELD_PATTERNS["last_name"].search(combined):
                mapped_data[fname] = candidate_data.get("last_name", "")
            elif self.FIELD_PATTERNS["full_name"].search(combined):
                mapped_data[fname] = candidate_data.get("full_name", "")
            elif self.FIELD_PATTERNS["email"].search(combined):
                mapped_data[fname] = candidate_data.get("email", "")
            elif self.FIELD_PATTERNS["phone"].search(combined):
                mapped_data[fname] = candidate_data.get("phone", "")
            elif self.FIELD_PATTERNS["linkedin"].search(combined):
                mapped_data[fname] = candidate_data.get("linkedin_url", "")
            elif self.FIELD_PATTERNS["github"].search(combined):
                mapped_data[fname] = candidate_data.get("github_url", "")
            elif self.FIELD_PATTERNS["website"].search(combined):
                mapped_data[fname] = candidate_data.get("portfolio_url", "")

        return mapped_data
