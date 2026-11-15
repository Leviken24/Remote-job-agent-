"""Autonomous AI Agent CLI Operations & Administrative Toolkit.

Provides a unified command-line interface for systems management, cycle execution,
scheduler daemon lifecycle, cryptographic backups, disaster recovery, and analytics.
"""

from __future__ import annotations
import argparse
import sys
from pathlib import Path
from typing import Optional

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from config.settings import settings
from database.connection import get_db, engine
from database.models import User, Job, Application
from database.backup_manager import BackupManager
from job_analyzer.analytics_reporter import AnalyticsReporter
from agent.pipeline_orchestrator import AutonomousPipelineOrchestrator
from agent.scheduler import scheduler_daemon
from agent.e2e_verifier import SystemAuditor, print_audit_report


def cmd_status(args: argparse.Namespace) -> int:
    """Check system health, database connection, statistics, and scheduler state."""
    print("=" * 65)
    print("         REMOTE JOB AGENT: SYSTEM OPERATIONS STATUS")
    print("=" * 65)

    # Database connectivity test
    db_ok = False
    try:
        with engine.connect() as conn:
            db_ok = True
        print(f"[+] Database Connection:  ONLINE ({settings.database_url.split('://')[0]})")
    except Exception as e:
        print(f"[-] Database Connection:  OFFLINE ({e})")

    if db_ok:
        with get_db() as db:
            user_count = db.query(User).count()
            job_count = db.query(Job).filter(Job.is_test_data.is_(False)).count()
            app_count = db.query(Application).count()

            print(f"[+] Active Candidates:    {user_count}")
            print(f"[+] Canonical Jobs:       {job_count}")
            print(f"[+] Managed Applications: {app_count}")

    # Scheduler Daemon status
    sched_status = scheduler_daemon.get_status()
    sched_state = sched_status.get("state", "UNKNOWN")
    print(f"[+] Scheduler Daemon:     {sched_state}")
    print(f"    * Interval Seconds:   {sched_status.get('interval_seconds', 0)}s")
    print(f"    * Discovery Limit:    {sched_status.get('discovery_limit', 0)}")
    print(f"    * Cycles Completed:   {sched_status.get('cycles_completed', 0)}")
    print(f"    * Cycles Failed:      {sched_status.get('cycles_failed', 0)}")

    # Backup status
    bm = BackupManager()
    backups = bm.list_backups()
    print(f"[+] Total Backups Found:  {len(backups)}")
    if backups:
        print(f"    * Latest Backup:      {backups[0]['filename']} ({backups[0]['size_bytes']} bytes)")

    print("=" * 65)
    return 0


def cmd_cycle(args: argparse.Namespace) -> int:
    """Execute an autonomous discovery, verification, and tailoring pipeline cycle."""
    dry_run = not args.no_dry_run
    print(f"[*] Starting Pipeline Cycle (Limit: {args.limit}, Dry Run: {dry_run}, User: {args.user_id})...")
    orchestrator = AutonomousPipelineOrchestrator()
    res = orchestrator.run_cycle(
        user_id=args.user_id,
        discovery_limit=args.limit,
        execute_dry_run=dry_run
    )
    print(f"[+] Pipeline cycle completed successfully:")
    print(f"    * Discovered Jobs:  {res.get('discovered_jobs', 0)}")
    print(f"    * Verified Matches: {res.get('verified_matches', 0)}")
    print(f"    * High Priority:    {res.get('high_priority_matches', 0)}")
    print(f"    * Tailored Resumes: {res.get('tailored_resumes', 0)}")
    print(f"    * Applications:     {res.get('applications_prepared', 0)}")
    return 0


def cmd_scheduler(args: argparse.Namespace) -> int:
    """Manage the background autonomous scheduler daemon."""
    subaction = args.sched_action
    if subaction == "start":
        started = scheduler_daemon.start()
        print("[+] Scheduler daemon started." if started else "[!] Scheduler daemon is already running.")
    elif subaction == "stop":
        stopped = scheduler_daemon.stop()
        print("[+] Scheduler daemon stopped." if stopped else "[!] Scheduler daemon was not running.")
    elif subaction == "status":
        status = scheduler_daemon.get_status()
        print(f"Scheduler Status: {status.get('state', 'UNKNOWN')}")
        print(f"Config: Interval={status.get('interval_seconds', 0)}s, Discovery Limit={status.get('discovery_limit', 0)}")
        print(f"Metrics: Completed Cycles={status.get('cycles_completed', 0)}, Failed Cycles={status.get('cycles_failed', 0)}")
    elif subaction == "trigger":
        try:
            res = scheduler_daemon.execute_ad_hoc_cycle()
            print(f"[+] Ad-hoc cycle executed: Status={res.get('status')}")
        except Exception as e:
            print(f"[!] Error triggering ad-hoc cycle: {e}")
    return 0


def cmd_backup(args: argparse.Namespace) -> int:
    """Create a cryptographic point-in-time backup archive."""
    bm = BackupManager()
    if args.list:
        backups = bm.list_backups()
        print(f"Found {len(backups)} backups:")
        for b in backups:
            print(f"  - {b['filename']} ({b['size_bytes']} bytes) - {b['modified_at']}")
        return 0

    print("[*] Creating cryptographic system backup...")
    res = bm.create_backup(custom_name=args.name)
    if res.get("success"):
        print(f"[PASS] Backup created successfully:")
        print(f"       File:    {res['archive_filename']}")
        print(f"       Path:    {res['archive_path']}")
        print(f"       SHA-256: {res['archive_sha256']}")
        print(f"       Files:   {res['total_archived_files']}")
        return 0
    else:
        print(f"[FAIL] Backup failed: {res.get('error')}")
        return 1


def cmd_verify_backup(args: argparse.Namespace) -> int:
    """Verify integrity of a backup archive against internal SHA-256 manifest."""
    bm = BackupManager()
    print(f"[*] Verifying archive: {args.archive}...")
    res = bm.verify_backup(args.archive)
    if res.get("valid"):
        print(f"[PASS] Backup is cryptographically VALID and UNTAMPERED.")
        print(f"       Verified Files: {res['verified_files_count']}")
        print(f"       Created At:     {res['created_at']}")
        return 0
    else:
        print(f"[FAIL] Backup verification FAILED:")
        for err in res.get("errors", [res.get("error")]):
            print(f"       - {err}")
        return 1


def cmd_restore(args: argparse.Namespace) -> int:
    """Restore database and resume artifacts from a verified backup archive."""
    bm = BackupManager()
    pre_safety = not args.no_safety_backup
    print(f"[*] Restoring from backup: {args.archive} (Pre-safety backup: {pre_safety})...")
    res = bm.restore_backup(args.archive, pre_restore_backup=pre_safety)
    if res.get("success"):
        print(f"[PASS] Restoration completed successfully:")
        print(f"       Restored Files: {res['restored_files_count']}")
        if res.get("pre_restore_backup"):
            print(f"       Safety Backup:  {res['pre_restore_backup']}")
        return 0
    else:
        print(f"[FAIL] Restoration failed: {res.get('error')}")
        return 1


def cmd_audit(args: argparse.Namespace) -> int:
    """Run the 19-point deterministic system auditor."""
    auditor = SystemAuditor()
    rep = auditor.run_full_audit()
    print_audit_report(rep)
    return 0 if rep["failed"] == 0 else 1


def cmd_analytics(args: argparse.Namespace) -> int:
    """Generate pipeline conversion funnel and source analytics."""
    with get_db() as db:
        reporter = AnalyticsReporter(db)
        rep = reporter.generate_conversion_report(user_id=args.user_id)

    if args.export == "json":
        out = args.output or (BASE_DIR / "data" / "analytics_report.json")
        saved = reporter.export_report_json(rep, out)
        print(f"[+] Analytics report exported to JSON: {saved}")
    elif args.export == "csv":
        out = args.output or (BASE_DIR / "data" / "analytics_report.csv")
        saved = reporter.export_report_csv(rep, out)
        print(f"[+] Analytics report exported to CSV: {saved}")
    else:
        print(reporter.format_ascii_report(rep))
    return 0


def cmd_emergency_pause(args: argparse.Namespace) -> int:
    """Trigger platform-wide emergency pause."""
    from application_engine.safety_gates import GlobalSafetySwitch
    reason = args.reason or "Operator triggered emergency pause via CLI"
    with get_db() as db:
        GlobalSafetySwitch.trigger_emergency_pause(db, reason=reason, triggered_by="CLI_OPERATOR")
    print(f"[!] EMERGENCY PAUSE ACTIVATED: {reason}")
    print("[!] All autonomous application submissions are halted across all users.")
    return 0


def cmd_emergency_resume(args: argparse.Namespace) -> int:
    """Release platform-wide emergency pause."""
    from application_engine.safety_gates import GlobalSafetySwitch
    reason = args.reason or "Operator released emergency pause via CLI"
    with get_db() as db:
        GlobalSafetySwitch.release_emergency_pause(db, reason=reason, released_by="CLI_OPERATOR")
    print(f"[+] EMERGENCY PAUSE RELEASED: {reason}")
    print("[+] Autonomous application submission is restored (subject to user preferences).")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Construct argument parser for the administrative CLI."""
    parser = argparse.ArgumentParser(
        prog="remote-agent-cli",
        description="Remote Job Search & Application Agent - Enterprise Operations CLI"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # 1. status
    subparsers.add_parser("status", help="Display system, database, and scheduler status")

    # 2. cycle
    p_cycle = subparsers.add_parser("cycle", help="Execute an autonomous discovery and tailoring cycle")
    p_cycle.add_argument("--limit", type=int, default=10, help="Maximum jobs to discover per source (default: 10)")
    p_cycle.add_argument("--user-id", type=str, default=None, help="Target specific candidate user ID")
    p_cycle.add_argument("--no-dry-run", action="store_true", help="Execute actual external applications")

    # 3. scheduler
    p_sched = subparsers.add_parser("scheduler", help="Manage the autonomous scheduler daemon")
    p_sched.add_argument("sched_action", choices=["start", "stop", "status", "trigger"], help="Scheduler action")

    # 4. backup
    p_backup = subparsers.add_parser("backup", help="Create a cryptographic point-in-time backup")
    p_backup.add_argument("--name", type=str, default=None, help="Custom archive filename")
    p_backup.add_argument("--list", action="store_true", help="List all available backups")

    # 5. verify-backup
    p_vbackup = subparsers.add_parser("verify-backup", help="Verify integrity of a backup archive")
    p_vbackup.add_argument("archive", type=str, help="Path to backup zip archive")

    # 6. restore
    p_restore = subparsers.add_parser("restore", help="Restore database and files from backup archive")
    p_restore.add_argument("archive", type=str, help="Path to backup zip archive")
    p_restore.add_argument("--no-safety-backup", action="store_true", help="Skip pre-restoration safety snapshot")

    # 7. audit
    subparsers.add_parser("audit", help="Run deterministic 19-point system verification")

    # 8. analytics
    p_analytics = subparsers.add_parser("analytics", help="Generate conversion funnel and hiring analytics")
    p_analytics.add_argument("--user-id", type=str, default=None, help="Filter metrics for specific candidate")
    p_analytics.add_argument("--export", choices=["json", "csv"], default=None, help="Export format")
    p_analytics.add_argument("--output", type=str, default=None, help="Target export file path")

    # 9. emergency-pause
    p_epause = subparsers.add_parser("emergency-pause", help="Trigger platform-wide emergency halt on submissions")
    p_epause.add_argument("--reason", type=str, default="Operator emergency pause", help="Audit reason")

    # 10. emergency-resume
    p_eresume = subparsers.add_parser("emergency-resume", help="Release platform-wide emergency halt")
    p_eresume.add_argument("--reason", type=str, default="Operator released emergency pause", help="Audit reason")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    handlers = {
        "status": cmd_status,
        "cycle": cmd_cycle,
        "scheduler": cmd_scheduler,
        "backup": cmd_backup,
        "verify-backup": cmd_verify_backup,
        "restore": cmd_restore,
        "audit": cmd_audit,
        "analytics": cmd_analytics,
        "emergency-pause": cmd_emergency_pause,
        "emergency-resume": cmd_emergency_resume,
    }

    handler = handlers.get(args.command)
    if handler:
        return handler(args)
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
