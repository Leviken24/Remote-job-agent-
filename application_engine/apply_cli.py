"""CLI runner for Phase 6: Application Submission Engine & Safety Controls.

Executes application processing with dry-run safety gates, sensitive question
interception, and comprehensive event logging.
"""

from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

# Ensure project root in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from database.connection import get_db, init_db
from database.models import User as UserModel, Job as JobModel, Application as ApplicationModel, ApplicationEvent
from application_engine.submission_coordinator import ApplicationSubmissionCoordinator


def main():
    parser = argparse.ArgumentParser(description="Run Application Submission Coordinator")
    parser.add_argument("--job-id", required=True, help="Target Job ID")
    parser.add_argument("--user-id", help="Target User ID (defaults to primary user)")
    parser.add_argument("--live", action="store_true", help="Execute live submission (defaults to safe dry-run)")
    args = parser.parse_args()

    init_db()

    with get_db() as session:
        if args.user_id:
            user = session.query(UserModel).filter_by(id=args.user_id).first()
        else:
            user = session.query(UserModel).first()

        if not user:
            print("Error: No user found.")
            sys.exit(1)

        job = session.query(JobModel).filter_by(job_id=args.job_id).first()
        if not job:
            print(f"Error: Job {args.job_id} not found.")
            sys.exit(1)

        is_dry_run = not args.live

        print(f"\n=== Processing Application for {user.name} ({user.email}) ===")
        print(f"Target Role:    {job.role}")
        print(f"Company:        {job.company}")
        print(f"Execution Mode: {'DRY-RUN (Safe Simulation)' if is_dry_run else 'LIVE SUBMISSION'}")

        coordinator = ApplicationSubmissionCoordinator(session)
        result = coordinator.process_application(
            user_id=user.id,
            job_id=job.job_id,
            dry_run=is_dry_run
        )

        print("\n=== Application Result ===")
        print(f"Status:         {result.get('status')}")
        if "reason" in result:
            print(f"Reason:         {result.get('reason')}")
        if "resume_version" in result:
            print(f"Resume Version: {result.get('resume_version')}")
        if "confirmation" in result:
            print(f"Confirmation:   {result.get('confirmation')}")

        # List recent events
        app_id = result.get("application_id")
        if app_id:
            events = session.query(ApplicationEvent).filter_by(application_id=app_id).all()
            print(f"\nLogged Application Events ({len(events)}):")
            for ev in events:
                print(f"  * [{ev.event_type}] {ev.description} ({ev.timestamp})")


if __name__ == "__main__":
    main()
