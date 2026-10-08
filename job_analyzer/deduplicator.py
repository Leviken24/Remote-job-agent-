"""Multi-factor job deduplication and repost detector."""

from __future__ import annotations
import re
from typing import Optional, List, Set
from sqlalchemy.orm import Session

from database.models import Job as JobModel
from job_analyzer.models import RawJob, DeduplicationResult


def normalize_string(s: str) -> str:
    """Normalize text by lowercasing, removing punctuation and standardizing spaces."""
    s = s.lower().strip()
    s = re.sub(r"[^\w\s]", "", s)
    s = re.sub(r"\s+", " ", s)
    return s


def normalize_company_name(name: str) -> str:
    """Strip common legal entity suffixes to compare company roots."""
    norm = normalize_string(name)
    suffixes = [
        " inc", " incorporated", " llc", " ltd", " limited", " corp",
        " corporation", " technologies", " technology", " tech", " labs", " ai"
    ]
    for suff in suffixes:
        if norm.endswith(suff):
            norm = norm[:-len(suff)].strip()
    return norm


def normalize_role_title(title: str) -> str:
    """Normalize role titles by standardizing common prefixes/suffixes."""
    norm = normalize_string(title)
    # Strip location tags e.g. "remote", "us only"
    norm = re.sub(r"\b(remote|us only|india only|worldwide|hybrid|onsite)\b", "", norm).strip()
    return norm


def calculate_jaccard_similarity(text_a: str, text_b: str) -> float:
    """Calculate token-level Jaccard similarity between two texts."""
    tokens_a = set(normalize_string(text_a).split())
    tokens_b = set(normalize_string(text_b).split())
    if not tokens_a or not tokens_b:
        return 0.0
    intersection = tokens_a.intersection(tokens_b)
    union = tokens_a.union(tokens_b)
    return len(intersection) / len(union)


class JobDeduplicator:
    """Identifies exact and semantic duplicates to ensure no job is applied to twice."""

    SIMILARITY_THRESHOLD = 0.80

    def __init__(self, session: Session):
        self.session = session

    def check_duplicate(self, candidate_job: RawJob) -> DeduplicationResult:
        # 1. Exact Job URL match
        existing_by_url = self.session.query(JobModel).filter_by(job_url=candidate_job.job_url).first()
        if existing_by_url:
            return DeduplicationResult(
                is_duplicate=True,
                duplicate_type="EXACT_JOB_URL",
                existing_job_id=existing_by_url.job_id,
                confidence=1.0,
                details=f"Exact job URL already exists in database (Job ID: {existing_by_url.job_id})"
            )

        # 2. Exact Application URL match
        if candidate_job.application_url:
            existing_by_app_url = self.session.query(JobModel).filter_by(
                application_url=candidate_job.application_url
            ).first()
            if existing_by_app_url:
                return DeduplicationResult(
                    is_duplicate=True,
                    duplicate_type="EXACT_APP_URL",
                    existing_job_id=existing_by_app_url.job_id,
                    confidence=1.0,
                    details=f"Exact application URL already exists (Job ID: {existing_by_app_url.job_id})"
                )

        # 3. Company & Role Match with Semantic / Description Check (Repost Detection)
        candidate_comp_norm = normalize_company_name(candidate_job.company)
        candidate_role_norm = normalize_role_title(candidate_job.role)

        existing_jobs = self.session.query(JobModel).all()
        for ej in existing_jobs:
            ej_comp_norm = normalize_company_name(ej.company)
            ej_role_norm = normalize_role_title(ej.role)

            same_company = candidate_comp_norm == ej_comp_norm or (
                len(candidate_comp_norm) > 4 and candidate_comp_norm in ej_comp_norm
            )
            same_role = candidate_role_norm == ej_role_norm

            if same_company and same_role:
                sim = calculate_jaccard_similarity(candidate_job.description, ej.description)
                if sim >= self.SIMILARITY_THRESHOLD:
                    return DeduplicationResult(
                        is_duplicate=True,
                        duplicate_type="REPOST_IDENTICAL",
                        existing_job_id=ej.job_id,
                        confidence=round(sim, 3),
                        details=f"Identical repost detected for {ej.company} - {ej.role} (similarity: {sim:.1%})"
                    )
                else:
                    return DeduplicationResult(
                        is_duplicate=True,
                        duplicate_type="COMPANY_ROLE_MATCH",
                        existing_job_id=ej.job_id,
                        confidence=0.88,
                        details=f"Matching role already exists for company {ej.company} ({ej.role})"
                    )

            # High text overlap even if title has minor tweak
            if same_company:
                sim = calculate_jaccard_similarity(candidate_job.description, ej.description)
                if sim >= 0.85:
                    return DeduplicationResult(
                        is_duplicate=True,
                        duplicate_type="DESCRIPTION_SIMILARITY",
                        existing_job_id=ej.job_id,
                        confidence=round(sim, 3),
                        details=f"High description overlap ({sim:.1%}) with existing job {ej.job_id}"
                    )

        return DeduplicationResult(
            is_duplicate=False,
            confidence=0.0,
            details="New unique opportunity"
        )
