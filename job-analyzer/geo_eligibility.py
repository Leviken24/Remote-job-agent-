"""Geographic eligibility gate.

Evaluates whether the applicant is authorized and eligible to apply given
the job's geographic restrictions (e.g. Worldwide, US only, Europe only, India only).
"""

from __future__ import annotations
from typing import List, Optional
from pydantic import BaseModel


class GeoEligibilityResult(BaseModel):
    is_eligible: bool
    job_region: str
    user_authorized_regions: List[str]
    reason: str


class GeographicEligibilityGate:
    """Enforces geographic work authorization constraints."""

    def evaluate(
        self,
        job_restriction: str,
        user_authorized_countries: Optional[List[str]] = None,
        user_location: Optional[str] = None
    ) -> GeoEligibilityResult:
        user_countries = [c.lower() for c in (user_authorized_countries or [])]
        user_loc_clean = (user_location or "").lower()

        # By default, add user's detected location if provided
        if "india" in user_loc_clean or not user_countries:
            user_countries.append("india")
        user_countries.append("worldwide")

        job_norm = job_restriction.lower().strip()

        # 1. Worldwide jobs are open to all
        if job_norm in ["worldwide", "anywhere", "global", "unknown"]:
            return GeoEligibilityResult(
                is_eligible=True,
                job_region=job_restriction,
                user_authorized_regions=user_authorized_countries or ["India", "Worldwide contracts"],
                reason="Position is globally remote (Worldwide)."
            )

        # 2. India only
        if "india" in job_norm:
            if "india" in user_countries or "india" in user_loc_clean:
                return GeoEligibilityResult(
                    is_eligible=True,
                    job_region=job_restriction,
                    user_authorized_regions=user_authorized_countries or ["India"],
                    reason="Candidate is eligible for India-based remote opportunity."
                )
            else:
                return GeoEligibilityResult(
                    is_eligible=False,
                    job_region=job_restriction,
                    user_authorized_regions=user_authorized_countries or [],
                    reason=f"Job restricted to '{job_restriction}', but user is not authorized in India."
                )

        # 3. US only
        if "us only" in job_norm or "united states" in job_norm:
            if any(c in ["us", "usa", "united states"] for c in user_countries):
                return GeoEligibilityResult(
                    is_eligible=True,
                    job_region=job_restriction,
                    user_authorized_regions=user_authorized_countries or [],
                    reason="Candidate explicitly authorized for US remote roles."
                )
            else:
                return GeoEligibilityResult(
                    is_eligible=False,
                    job_region=job_restriction,
                    user_authorized_regions=user_authorized_countries or ["India"],
                    reason=f"Position requires '{job_restriction}'. Candidate has not provided US work authorization."
                )

        # 4. Europe only
        if "eu" in job_norm or "europe" in job_norm or "uk" in job_norm:
            if any(c in ["europe", "eu", "uk", "germany", "france"] for c in user_countries):
                return GeoEligibilityResult(
                    is_eligible=True,
                    job_region=job_restriction,
                    user_authorized_regions=user_authorized_countries or [],
                    reason="Candidate authorized for Europe/UK roles."
                )
            else:
                return GeoEligibilityResult(
                    is_eligible=False,
                    job_region=job_restriction,
                    user_authorized_regions=user_authorized_countries or ["India"],
                    reason=f"Position restricted to '{job_restriction}'. Candidate not authorized in EU/UK."
                )

        # Conservative fallback: if restriction is specific and unmatched, reject
        return GeoEligibilityResult(
            is_eligible=False,
            job_region=job_restriction,
            user_authorized_regions=user_authorized_countries or [],
            reason=f"Unmatched geographic restriction: '{job_restriction}'."
        )
