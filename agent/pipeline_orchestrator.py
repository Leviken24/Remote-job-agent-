"""Master Autonomous Pipeline Orchestrator.

Unifies all phases into an end-to-end autonomous cycle:
1. Discovery (YC & Direct Careers with quality & deduplication)
2. Legitimacy Verification & Remote Hard-Gate
3. Multi-Factor User Matching & Scoring (<60%, 60-80%, >80%)
4. Targeted Resume Tailoring with Zero-Hallucination Guard
5. Application Processing with Dry-Run Safety Gates & Event Logging
6. Telegram & Notification Dispatching
"""

from __future__ import annotations
import argparse
import sys
from pathlib import Path
from typing import Dict, Any, List, Optional

# Ensure UTF-8 stdout on Windows console
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Ensure project root in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from database.connection import get_db, init_db
from database.models import (
    User as UserModel,
    UserProfile,
    Job as JobModel,
    UserJobMatch,
    Notification
)
from job_analyzer.discovery import DiscoveryCoordinator
from job_analyzer.verification_pipeline import VerificationPipeline
from job_analyzer.user_matcher import UserJobMatchingEngine
from application_engine.submission_coordinator import ApplicationSubmissionCoordinator
from backend.telegram_notifier import TelegramNotifier


class AutonomousPipelineOrchestrator:
    """Coordinates the continuous end-to-end lifecycle of the Remote Job Agent."""

    def __init__(self, check_network: bool = True):
        self.check_network = check_network
        self.telegram = TelegramNotifier()

    def run_cycle(
        self,
        user_id: Optional[str] = None,
        discovery_limit: int = 15,
        execute_dry_run: bool = True
    ) -> Dict[str, Any]:
        """Execute a full autonomous discovery-to-application cycle."""
        init_db()
        summary = {
            "discovered_jobs": 0,
            "verified_remote_jobs": 0,
            "evaluated_matches": 0,
            "auto_apply_eligible": 0,
            "high_priority_matches": 0,
            "dry_run_applications": 0,
            "paused_applications": 0
        }

        with get_db() as session:
            # Determine target candidate user
            if user_id:
                user = session.query(UserModel).filter_by(id=user_id).first()
            else:
                user = session.query(UserModel).first()

            if not user:
                raise ValueError("No user account found. Create a user or run setup_wizard.py first.")

            print(f"\n========================================================")
            print(f"[>>>] STARTING AUTONOMOUS PIPELINE CYCLE FOR: {user.name}")
            print(f"========================================================")

            # -------------------------------------------------------------
            # STEP 1: Discovery & Quality Filtering
            # -------------------------------------------------------------
            print("\n[*] Step 1: Discovering opportunities from approved sources...")
            discovery_coord = DiscoveryCoordinator()
            disc_res = discovery_coord.run_discovery(limit_per_source=discovery_limit)
            newly_saved = disc_res.get("newly_saved", 0)
            summary["discovered_jobs"] = newly_saved
            print(f"    -> Added {newly_saved} new jobs (rejected {disc_res.get('quality_rejected', 0)} low-quality/scam, {disc_res.get('duplicates_skipped', 0)} duplicates skipped).")

            # -------------------------------------------------------------
            # STEP 2: Legitimacy Verification & Remote Hard-Gate
            # -------------------------------------------------------------
            print("\n[*] Step 2: Executing Legitimacy Verification & Remote Work Gate...")
            verifier = VerificationPipeline(check_network=self.check_network)
            v_results = verifier.verify_all_discovered(limit=30)
            verified_count = sum(1 for v in v_results if v.get("final_status") == "VERIFIED")
            summary["verified_remote_jobs"] = verified_count
            print(f"    -> Verified {verified_count} jobs as authentic and fully remote.")

            # -------------------------------------------------------------
            # STEP 3: Multi-Factor User Matching & Scoring
            # -------------------------------------------------------------
            print("\n[*] Step 3: Computing personalized 5-factor match scores...")
            matcher = UserJobMatchingEngine(session)
            matches = matcher.evaluate_all_verified_jobs_for_user(user.id)
            summary["evaluated_matches"] = len(matches)

            eligible_matches = [m for m in matches if m.eligibility_status == "ELIGIBLE_AUTO_APPLY"]
            high_priority = [m for m in matches if m.eligibility_status == "HIGH_PRIORITY_REVIEW"]
            summary["auto_apply_eligible"] = len(eligible_matches)
            summary["high_priority_matches"] = len(high_priority)
            print(f"    -> {len(eligible_matches)} Auto-Apply Eligible (60-80% band).")
            print(f"    -> {len(high_priority)} High-Priority (>80% review required).")

            # -------------------------------------------------------------
            # STEP 4 & 5: Resume Tailoring & Dry-Run Application Execution
            # -------------------------------------------------------------
            if execute_dry_run and eligible_matches:
                print("\n[*] Step 4 & 5: Tailoring resumes and simulating applications in dry-run mode...")
                app_coordinator = ApplicationSubmissionCoordinator(session)
                
                for m in eligible_matches:
                    job = session.query(JobModel).filter_by(job_id=m.job_id).first()
                    if not job:
                        continue

                    print(f"    * Processing {job.company} - {job.role} (Score: {m.overall_match_score}%)...")
                    app_res = app_coordinator.process_application(
                        user_id=user.id,
                        job_id=job.job_id,
                        dry_run=True
                    )

                    if app_res.get("status") == "DRY_RUN_COMPLETED":
                        summary["dry_run_applications"] += 1
                        print(f"      [OK] Dry-run simulated with tailored resume: {app_res.get('resume_version')}")
                    elif app_res.get("status") == "PAUSED_USER_INPUT_REQUIRED":
                        summary["paused_applications"] += 1
                        print(f"      [PAUSED] Requires candidate input: {app_res.get('reason')}")

            print(f"\n========================================================")
            print(f"[SUCCESS] PIPELINE CYCLE COMPLETED")
            print(f"========================================================")
            for k, v in summary.items():
                print(f"  * {k.replace('_', ' ').title():<30}: {v}")

            return summary


def main():
    parser = argparse.ArgumentParser(description="Run Master Autonomous Pipeline")
    parser.add_argument("--user-id", help="Target user ID")
    parser.add_argument("--limit", type=int, default=10, help="Discovery limit")
    parser.add_argument("--no-dry-run", action="store_true", help="Skip application dry runs")
    args = parser.parse_args()

    orchestrator = AutonomousPipelineOrchestrator()
    orchestrator.run_cycle(
        user_id=args.user_id,
        discovery_limit=args.limit,
        execute_dry_run=not args.no_dry_run
    )


if __name__ == "__main__":
    main()
