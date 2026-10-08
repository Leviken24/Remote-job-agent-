"""Analytics and Conversion Reporting Engine.

Computes comprehensive funnel conversion metrics, match distributions,
source quality assessments, and exports reports in CSV/JSON/ASCII formats.
"""

from __future__ import annotations
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, Optional, List
from sqlalchemy.orm import Session

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from database.models import Job, UserJobMatch, Application, JobSource


class AnalyticsReporter:
    """Calculates operational and hiring funnel performance analytics."""

    def __init__(self, session: Session):
        self.session = session

    def generate_conversion_report(self, user_id: Optional[str] = None) -> Dict[str, Any]:
        """Compute complete conversion funnel, match quality, and source metrics."""
        # 1. Total Jobs Discovered
        job_query = self.session.query(Job).filter(Job.is_test_data.is_(False))
        total_discovered = job_query.count()

        # Remote & Legitimacy passes
        verified_jobs = job_query.filter(
            Job.remote_status.in_(["FULLY_REMOTE", "REMOTE_INTERNSHIP", "REMOTE_PART_TIME", "REMOTE_CONTRACT"]),
            Job.legitimacy_status == "VERIFIED"
        ).count()

        # 2. Match Scores & Tiers
        match_query = self.session.query(UserJobMatch)
        if user_id:
            match_query = match_query.filter(UserJobMatch.user_id == user_id)
        
        total_matches = match_query.count()
        tier_high_priority = match_query.filter(UserJobMatch.overall_match_score >= 80.0).count()
        tier_auto_eligible = match_query.filter(
            UserJobMatch.overall_match_score >= 60.0,
            UserJobMatch.overall_match_score < 80.0
        ).count()
        tier_rejected = match_query.filter(UserJobMatch.overall_match_score < 60.0).count()

        # Average match score
        all_match_scores = [m.overall_match_score for m in match_query.all()]
        avg_match_score = round(sum(all_match_scores) / len(all_match_scores), 2) if all_match_scores else 0.0

        # 3. Application Lifecycle Funnel
        app_query = self.session.query(Application)
        if user_id:
            app_query = app_query.filter(Application.user_id == user_id)
        
        all_apps = app_query.all()
        total_apps = len(all_apps)
        apps_prepared = sum(1 for a in all_apps if a.status == "PREPARED")
        apps_dry_run = sum(1 for a in all_apps if a.status == "DRY_RUN_COMPLETED" or a.is_dry_run)
        apps_submitted = sum(1 for a in all_apps if a.status in ["SUBMITTED", "UNDER_REVIEW", "INTERVIEW", "OFFER"])
        apps_interview = sum(1 for a in all_apps if a.status in ["INTERVIEW", "OFFER"])
        apps_offers = sum(1 for a in all_apps if a.status == "OFFER")
        apps_rejected = sum(1 for a in all_apps if a.status == "REJECTED")
        apps_paused = sum(1 for a in all_apps if a.status == "PAUSED_USER_INPUT_REQUIRED")

        # Conversion rates
        disc_to_verified = round((verified_jobs / total_discovered * 100), 2) if total_discovered else 0.0
        match_to_apply = round((total_apps / total_matches * 100), 2) if total_matches else 0.0
        apply_to_interview = round((apps_interview / apps_submitted * 100), 2) if apps_submitted else 0.0
        interview_to_offer = round((apps_offers / apps_interview * 100), 2) if apps_interview else 0.0

        # 4. Source Effectiveness
        sources = self.session.query(JobSource).all()
        source_breakdown: List[Dict[str, Any]] = []
        for src in sources:
            src_jobs = job_query.filter(Job.source == src.id).all()
            src_job_ids = [j.job_id for j in src_jobs]
            src_verified = sum(1 for j in src_jobs if j.legitimacy_status == "VERIFIED" and "REMOTE" in (j.remote_status or ""))
            
            src_matches = [m.overall_match_score for m in match_query.filter(UserJobMatch.job_id.in_(src_job_ids)).all()] if src_job_ids else []
            src_avg_match = round(sum(src_matches) / len(src_matches), 2) if src_matches else 0.0
            
            source_breakdown.append({
                "source_id": src.id,
                "source_name": src.name,
                "trust_level": src.trust_level,
                "total_jobs": len(src_jobs),
                "verified_remote_jobs": src_verified,
                "average_match_score": src_avg_match
            })

        return {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "user_id": user_id or "ALL",
            "funnel": {
                "total_discovered_jobs": total_discovered,
                "verified_remote_jobs": verified_jobs,
                "total_evaluated_matches": total_matches,
                "tier_1_high_priority_gt_80": tier_high_priority,
                "tier_2_auto_apply_60_to_80": tier_auto_eligible,
                "tier_3_rejected_lt_60": tier_rejected,
                "average_match_score": avg_match_score,
                "total_applications": total_apps,
                "applications_prepared": apps_prepared,
                "applications_dry_run_completed": apps_dry_run,
                "applications_submitted": apps_submitted,
                "applications_interviewing": apps_interview,
                "applications_offers": apps_offers,
                "applications_rejected": apps_rejected,
                "applications_paused_sensitive": apps_paused
            },
            "conversion_rates": {
                "discovery_to_verified_percent": disc_to_verified,
                "match_to_application_percent": match_to_apply,
                "submission_to_interview_percent": apply_to_interview,
                "interview_to_offer_percent": interview_to_offer
            },
            "sources": source_breakdown
        }

    def format_ascii_report(self, report: Dict[str, Any]) -> str:
        """Format conversion report into an ASCII table string."""
        f = report["funnel"]
        c = report["conversion_rates"]
        lines = [
            "=" * 65,
            "          REMOTE JOB AGENT: CONVERSION FUNNEL & ANALYTICS",
            "=" * 65,
            f"Generated: {report['timestamp']}",
            f"User Scope: {report['user_id']}",
            "-" * 65,
            "1. OPPORTUNITY DISCOVERY & VERIFICATION FUNNEL:",
            f"   * Total Jobs Discovered:              {f['total_discovered_jobs']:>6}",
            f"   * Verified Remote Roles (>=85%):      {f['verified_remote_jobs']:>6} ({c['discovery_to_verified_percent']}%)",
            f"   * Total Evaluated Matches:            {f['total_evaluated_matches']:>6}",
            f"   * Average Match Score:                {f['average_match_score']:>6.1f}%",
            "-" * 65,
            "2. 3-TIER MATCH STRATIFICATION:",
            f"   * Tier 1 (Score >80% Human Review):   {f['tier_1_high_priority_gt_80']:>6}",
            f"   * Tier 2 (Score 60-80% Auto-Eligible):{f['tier_2_auto_apply_60_to_80']:>6}",
            f"   * Tier 3 (Score <60% Auto-Rejected):  {f['tier_3_rejected_lt_60']:>6}",
            "-" * 65,
            "3. APPLICATION LIFECYCLE & CONVERSIONS:",
            f"   * Total Prepared Applications:        {f['total_applications']:>6}",
            f"   * Safe Dry-Run Completed:             {f['applications_dry_run_completed']:>6}",
            f"   * Actually Submitted:                 {f['applications_submitted']:>6}",
            f"   * In Interview Rounds:                {f['applications_interviewing']:>6} ({c['submission_to_interview_percent']}%)",
            f"   * Formal Offers Received:             {f['applications_offers']:>6} ({c['interview_to_offer_percent']}%)",
            f"   * Paused on Sensitive Questions:      {f['applications_paused_sensitive']:>6}",
            f"   * Rejected:                           {f['applications_rejected']:>6}",
            "=" * 65
        ]
        return "\n".join(lines)

    def export_report_json(self, report: Dict[str, Any], output_path: Path | str) -> Path:
        """Export report data to JSON format."""
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        return out

    def export_report_csv(self, report: Dict[str, Any], output_path: Path | str) -> Path:
        """Export report funnel and source breakdown to CSV format."""
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        
        with open(out, "w", newline="", encoding="utf-8") as csvfile:
            writer = csv.writer(csvfile)
            writer.writerow(["Metric Category", "Metric Name", "Value"])
            
            # Funnel
            for k, v in report.get("funnel", {}).items():
                writer.writerow(["Funnel", k, v])
            
            # Conversion Rates
            for k, v in report.get("conversion_rates", {}).items():
                writer.writerow(["Conversion Rate", k, f"{v}%"])
            
            # Sources
            writer.writerow([])
            writer.writerow(["Source ID", "Source Name", "Trust Level", "Total Jobs", "Verified Remote Jobs", "Avg Match Score"])
            for s in report.get("sources", []):
                writer.writerow([
                    s["source_id"],
                    s["source_name"],
                    s["trust_level"],
                    s["total_jobs"],
                    s["verified_remote_jobs"],
                    s["average_match_score"]
                ])
        return out
