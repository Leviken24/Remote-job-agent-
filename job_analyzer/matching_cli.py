"""CLI runner for Phase 4: Job Matching & Scoring Engine.

Runs multi-dimensional matching across all verified jobs for a user,
displays detailed scoring breakdowns, and lists high-priority opportunities.
"""

from __future__ import annotations
import argparse
import sys
from pathlib import Path

# Ensure project root in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from database.connection import get_db, init_db
from database.models import User as UserModel, Job as JobModel, UserJobMatch, Notification
from job_analyzer.user_matcher import UserJobMatchingEngine


def run_matching_cli():
    parser = argparse.ArgumentParser(description="Run Job Matching & Scoring Engine")
    parser.add_argument("--user-id", help="Target user ID to match against (defaults to first user)")
    parser.add_argument("--min-score", type=float, default=0.0, help="Filter matches by minimum score")
    args = parser.parse_args()

    init_db()

    with get_db() as session:
        # Determine target user
        if args.user_id:
            user = session.query(UserModel).filter_by(id=args.user_id).first()
        else:
            user = session.query(UserModel).first()

        if not user:
            print("Error: No user found in database. Run 'python setup_wizard.py' or create an account first.")
            return

        print(f"=== Running Job Matching Engine for User: {user.name} ({user.email}) ===")
        matcher = UserJobMatchingEngine(session)
        matches = matcher.evaluate_all_verified_jobs_for_user(user.id)

        print(f"\nEvaluated {len(matches)} verified jobs against user profile.\n")

        # Sort matches by overall score descending
        matches.sort(key=lambda m: m.overall_match_score, reverse=True)

        for m in matches:
            if m.overall_match_score < args.min_score:
                continue

            job = session.query(JobModel).filter_by(job_id=m.job_id).first()
            if not job:
                continue

            status_badge = f"[{m.eligibility_status}]"
            print(f"{status_badge:<25} {job.company} - {job.role}")
            print(f"  Overall Score: {m.overall_match_score}% | Tech: {m.technical_match_score}% | Exp: {m.experience_match_score}% | Domain: {m.domain_match_score}% | Pref: {m.role_preference_score}% | Edu: {m.education_match_score}%")
            if m.matched_skills_json:
                print(f"  Matched Skills: {', '.join(m.matched_skills_json)}")
            if m.missing_skills_json:
                print(f"  Missing Skills: {', '.join(m.missing_skills_json)}")
            print(f"  Decision: {m.reasoning}")
            print("-" * 80)

        # Check high priority notifications
        notifications = session.query(Notification).filter_by(user_id=user.id, notification_type="HIGH_MATCH").all()
        print(f"\nActive High-Match Notifications: {len(notifications)}")
        for n in notifications:
            print(f"  * {n.title} (Created: {n.created_at})")


if __name__ == "__main__":
    run_matching_cli()
