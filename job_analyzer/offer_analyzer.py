"""Contract, Equity & Offer Term Sheet Analyzer.

Evaluates job offers and employment agreements: computes total first-year cash and annualized equity,
flags restrictive non-competes and broad IP assignment clauses, and generates negotiation playbooks.
"""

from __future__ import annotations
import re
from typing import Dict, Any, List, Optional
from pydantic import BaseModel


class OfferTerms(BaseModel):
    company: str
    base_salary_usd: float
    signing_bonus_usd: float = 0.0
    equity_type: str = "RSU"  # RSU, ISO, NSO, NONE
    equity_total_value_usd: float = 0.0
    vesting_years: int = 4
    has_one_year_cliff: bool = True
    remote_stipend_annual_usd: float = 0.0
    pto_policy: str = "Unlimited"
    has_restrictive_non_compete: bool = False
    has_broad_ip_assignment: bool = False


class OfferAnalysisReport(BaseModel):
    company: str
    first_year_cash_usd: float
    annualized_total_comp_usd: float
    four_year_expected_comp_usd: float
    equity_evaluation_summary: str
    legal_risk_flags: List[str]
    favorable_terms: List[str]
    counter_offer_playbook: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return self.model_dump()


class OfferTermAnalyzer:
    """Analyzes compensation packages and employment contract terms."""

    NON_COMPETE_PATTERN = re.compile(
        r"\b(non-compete|covenant\s+not\s+to\s+compete|shall\s+not\s+engage\s+in\s+competing|restrictive\s+covenant)\b",
        re.I
    )

    BROAD_IP_PATTERN = re.compile(
        r"\b(all\s+inventions|prior\s+inventions|personal\s+time|outside\s+working\s+hours|all\s+intellectual\s+property)\b",
        re.I
    )

    def analyze_offer(self, terms: OfferTerms, contract_text: Optional[str] = None) -> OfferAnalysisReport:
        """Calculate annualized compensation and audit contractual clauses."""
        legal_flags: List[str] = []
        favorable: List[str] = []

        # 1. Total Compensation Mathematics
        first_year_cash = terms.base_salary_usd + terms.signing_bonus_usd + terms.remote_stipend_annual_usd
        annual_equity = (terms.equity_total_value_usd / terms.vesting_years) if terms.vesting_years > 0 else 0.0
        annualized_total = terms.base_salary_usd + annual_equity + terms.remote_stipend_annual_usd
        four_year_total = (terms.base_salary_usd * 4) + terms.equity_total_value_usd + terms.signing_bonus_usd + (terms.remote_stipend_annual_usd * 4)

        # 2. Equity summary
        if terms.equity_type == "NONE" or terms.equity_total_value_usd == 0:
            equity_summary = "Pure cash compensation package without equity grants."
        else:
            cliff_text = "with standard 1-year cliff" if terms.has_one_year_cliff else "without cliff"
            equity_summary = (
                f"{terms.equity_type} grant of ${terms.equity_total_value_usd:,.0f} vesting over {terms.vesting_years} years "
                f"(${annual_equity:,.0f}/year) {cliff_text}."
            )

        # 3. Contractual Risk Auditing
        full_contract = contract_text or ""
        non_compete = terms.has_restrictive_non_compete or bool(self.NON_COMPETE_PATTERN.search(full_contract))
        broad_ip = terms.has_broad_ip_assignment or bool(self.BROAD_IP_PATTERN.search(full_contract))

        if non_compete:
            legal_flags.append(
                "Restrictive Non-Compete Clause: Prohibits working for industry competitors post-employment. "
                "Request removal or narrowing of geographic/time scope."
            )
        else:
            favorable.append("Clean employment terms: No restrictive post-employment non-compete clause.")

        if broad_ip:
            legal_flags.append(
                "Broad IP Assignment Clause: May claim inventions developed outside company hours or on personal equipment. "
                "Request standard carve-out for pre-existing and off-hours projects."
            )
        else:
            favorable.append("Bounded IP Assignment: Intellectual property claims restricted to company scope.")

        if terms.signing_bonus_usd > 0:
            favorable.append(f"Immediate liquidity: ${terms.signing_bonus_usd:,.0f} signing bonus included.")
        if terms.remote_stipend_annual_usd > 0:
            favorable.append(f"Remote support: ${terms.remote_stipend_annual_usd:,.0f} annual remote stipend.")

        # 4. Counter-Offer Playbook
        playbook = [
            f"Base Salary: Consider anchoring counter-offer at ${round(terms.base_salary_usd * 1.08, -3):,.0f} USD (+8%).",
            "Equity: Request accelerated vesting (double-trigger) upon change of control.",
            "Sign-On: If base salary band is rigid, request additional sign-on bonus to bridge gap."
        ]
        if legal_flags:
            playbook.append("Legal Terms: Request explicit side-project carve-out schedule prior to signing.")

        return OfferAnalysisReport(
            company=terms.company,
            first_year_cash_usd=round(first_year_cash, 2),
            annualized_total_comp_usd=round(annualized_total, 2),
            four_year_expected_comp_usd=round(four_year_total, 2),
            equity_evaluation_summary=equity_summary,
            legal_risk_flags=legal_flags,
            favorable_terms=favorable,
            counter_offer_playbook=playbook
        )
