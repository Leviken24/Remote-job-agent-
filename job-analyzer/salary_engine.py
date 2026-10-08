"""Salary Intelligence, Normalization & Remote Compensation Benchmark Engine.

Extracts, normalizes, and benchmarks salary ranges from remote job postings,
calculating market percentiles, annual equivalents, and negotiation guidance.
"""

from __future__ import annotations
import re
from typing import Dict, Any, Optional, Tuple, List
from pydantic import BaseModel


class NormalizedSalary(BaseModel):
    has_salary: bool
    currency: str
    period: str  # YEARLY, HOURLY, MONTHLY
    min_amount: Optional[float] = None
    max_amount: Optional[float] = None
    annual_min_usd: Optional[float] = None
    annual_max_usd: Optional[float] = None
    raw_match: Optional[str] = None


class SalaryBenchmarkResult(BaseModel):
    normalized_salary: NormalizedSalary
    domain: str
    seniority: str
    market_p25_usd: float
    market_p50_usd: float
    market_p75_usd: float
    market_p90_usd: float
    competitiveness_tier: str  # BELOW_MARKET, MARKET_COMPETITIVE, TOP_TIER, UNKNOWN
    target_satisfaction: bool  # Meets user min salary
    suggested_counter_offer_usd: Optional[float] = None
    negotiation_talking_points: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return self.model_dump()


class SalaryEngine:
    """Parses salary disclosures and benchmarks compensation against remote market rates."""

    CURRENCY_SYMBOLS = {
        "$": "USD",
        "€": "EUR",
        "£": "GBP",
        "cad": "CAD",
        "aud": "AUD"
    }

    CURRENCY_TO_USD_RATES = {
        "USD": 1.0,
        "EUR": 1.08,
        "GBP": 1.28,
        "CAD": 0.74,
        "AUD": 0.65
    }

    # Market percentiles for US/Global remote engineering (Annual USD)
    BENCHMARKS = {
        "Software Engineering": {
            "Entry-Level": (80000, 100000, 120000, 140000),
            "Mid-Level": (110000, 135000, 160000, 185000),
            "Senior": (145000, 175000, 210000, 250000),
            "Lead": (175000, 215000, 260000, 310000),
        },
        "AI/ML": {
            "Entry-Level": (95000, 115000, 140000, 165000),
            "Mid-Level": (130000, 160000, 195000, 230000),
            "Senior": (170000, 210000, 255000, 310000),
            "Lead": (205000, 255000, 315000, 380000),
        },
        "Cybersecurity": {
            "Entry-Level": (85000, 105000, 125000, 145000),
            "Mid-Level": (120000, 145000, 175000, 205000),
            "Senior": (155000, 190000, 230000, 275000),
            "Lead": (185000, 230000, 280000, 335000),
        }
    }

    # Regex patterns for compensation ranges
    SALARY_PATTERN = re.compile(
        r"([\$€£]|CAD|AUD)?\s*(\d{2,3}(?:,\d{3})*|\d{2,3})\s*(k|thousand)?\s*(?:-|to|–)\s*([\$€£]|CAD|AUD)?\s*(\d{2,3}(?:,\d{3})*|\d{2,3})\s*(k|thousand)?\s*(usd|eur|gbp|cad|aud)?\s*(?:per\s+(year|yr|annum|hr|hour|mo|month)|/(?:yr|year|hr|hour|mo)|annually|hourly)?",
        re.I
    )

    HOURLY_PATTERN = re.compile(
        r"([\$€£])?\s*(\d{2,3})\s*(?:-|to|–)\s*([\$€£])?\s*(\d{2,3})\s*(?:/hr|per\s+hour|hourly)",
        re.I
    )

    def extract_salary(self, text: str) -> NormalizedSalary:
        """Extract and normalize compensation bounds from text."""
        # 1. Check hourly rates first
        h_match = self.HOURLY_PATTERN.search(text)
        if h_match:
            min_h = float(h_match.group(2))
            max_h = float(h_match.group(4))
            curr = "USD"
            if h_match.group(1) and h_match.group(1) in self.CURRENCY_SYMBOLS:
                curr = self.CURRENCY_SYMBOLS[h_match.group(1)]

            rate = self.CURRENCY_TO_USD_RATES.get(curr, 1.0)
            ann_min = min_h * 2080 * rate
            ann_max = max_h * 2080 * rate

            return NormalizedSalary(
                has_salary=True,
                currency=curr,
                period="HOURLY",
                min_amount=min_h,
                max_amount=max_h,
                annual_min_usd=round(ann_min, 2),
                annual_max_usd=round(ann_max, 2),
                raw_match=h_match.group(0).strip()
            )

        # 2. General range match
        s_match = self.SALARY_PATTERN.search(text)
        if s_match:
            c_prefix = s_match.group(1) or s_match.group(4) or "$"
            val1_str = s_match.group(2).replace(",", "")
            k1 = bool(s_match.group(3))
            val2_str = s_match.group(5).replace(",", "")
            k2 = bool(s_match.group(6))
            c_suffix = (s_match.group(7) or "").upper()
            period_str = (s_match.group(8) or "").lower()

            try:
                val1 = float(val1_str)
                val2 = float(val2_str)
                if k1 or (val1 < 1000 and not "hr" in period_str):
                    val1 *= 1000
                if k2 or (val2 < 1000 and not "hr" in period_str):
                    val2 *= 1000

                # Currency determination
                curr = c_suffix if c_suffix in self.CURRENCY_TO_USD_RATES else "USD"
                for sym, code in self.CURRENCY_SYMBOLS.items():
                    if sym in str(c_prefix).lower():
                        curr = code
                        break

                period = "YEARLY"
                if "hr" in period_str or "hour" in period_str or val2 < 500:
                    period = "HOURLY"
                    rate = self.CURRENCY_TO_USD_RATES.get(curr, 1.0)
                    ann_min = val1 * 2080 * rate
                    ann_max = val2 * 2080 * rate
                elif "mo" in period_str or "month" in period_str:
                    period = "MONTHLY"
                    rate = self.CURRENCY_TO_USD_RATES.get(curr, 1.0)
                    ann_min = val1 * 12 * rate
                    ann_max = val2 * 12 * rate
                else:
                    rate = self.CURRENCY_TO_USD_RATES.get(curr, 1.0)
                    ann_min = val1 * rate
                    ann_max = val2 * rate

                return NormalizedSalary(
                    has_salary=True,
                    currency=curr,
                    period=period,
                    min_amount=val1,
                    max_amount=val2,
                    annual_min_usd=round(ann_min, 2),
                    annual_max_usd=round(ann_max, 2),
                    raw_match=s_match.group(0).strip()
                )
            except Exception:
                pass

        return NormalizedSalary(
            has_salary=False,
            currency="USD",
            period="YEARLY"
        )

    def benchmark_salary(
        self,
        job_description: str,
        domain: str = "Software Engineering",
        seniority: str = "Mid-Level",
        candidate_min_target_usd: Optional[float] = None
    ) -> SalaryBenchmarkResult:
        """Benchmark role compensation against industry tiers and generate negotiation intelligence."""
        norm = self.extract_salary(job_description)

        domain_key = domain if domain in self.BENCHMARKS else "Software Engineering"
        seniority_key = seniority if seniority in self.BENCHMARKS[domain_key] else "Mid-Level"
        p25, p50, p75, p90 = self.BENCHMARKS[domain_key][seniority_key]

        tier = "UNKNOWN"
        meets_target = True
        counter_offer = None
        points: List[str] = []

        if norm.has_salary and norm.annual_max_usd:
            max_usd = norm.annual_max_usd
            if max_usd >= p90:
                tier = "TOP_TIER"
                points.append(f"Top 10% market compensation for remote {seniority_key} {domain_key}.")
            elif max_usd >= p50:
                tier = "MARKET_COMPETITIVE"
                points.append(f"Competitively positioned at or above the 50th percentile market baseline (${p50:,} USD).")
            else:
                tier = "BELOW_MARKET"
                points.append(f"Offered band is below the median market baseline (${p50:,} USD) for this seniority level.")

            if candidate_min_target_usd:
                meets_target = max_usd >= candidate_min_target_usd
                if not meets_target:
                    points.append(f"Upper range (${max_usd:,.0f}) is below candidate threshold (${candidate_min_target_usd:,.0f}).")

            # Suggest counter offer near 75th percentile or upper bound + 10%
            counter_offer = round(max(max_usd * 1.08, float(p75)), -3)
            points.append(f"Recommended negotiation anchor: ${counter_offer:,.0f} USD based on candidate skills alignment.")
        else:
            points.append("Salary undisclosed in job posting. Anchor initial conversations around the market median ($" + f"{p50:,} USD).")
            counter_offer = float(p75)

        return SalaryBenchmarkResult(
            normalized_salary=norm,
            domain=domain_key,
            seniority=seniority_key,
            market_p25_usd=float(p25),
            market_p50_usd=float(p50),
            market_p75_usd=float(p75),
            market_p90_usd=float(p90),
            competitiveness_tier=tier,
            target_satisfaction=meets_target,
            suggested_counter_offer_usd=counter_offer,
            negotiation_talking_points=points
        )
