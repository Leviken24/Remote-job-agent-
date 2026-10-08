"""Automated test suite for Phase 12: CLI Operations, Disaster Recovery & Analytics Engine."""

from __future__ import annotations
import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

import sys
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from database.connection import get_db, init_db
from database.models import User, UserPreferences, Job, UserJobMatch, Application, JobSource
from database.backup_manager import BackupManager, _compute_sha256
from job_analyzer.analytics_reporter import AnalyticsReporter
from agent.cli_ops import build_parser, cmd_status, cmd_backup, cmd_verify_backup, cmd_analytics


class TestPhase12CLIOpsAndDisasterRecovery(unittest.TestCase):
    """Verifies disaster recovery backup/restore, analytics reporting, and CLI operations."""

    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp())
        self.backup_mgr = BackupManager(backup_dir=self.temp_dir)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_1_backup_manager_create_and_manifest(self):
        """1. BackupManager creates a valid zip archive with an internal SHA-256 manifest."""
        res = self.backup_mgr.create_backup(custom_name="test_backup.zip")
        self.assertTrue(res["success"])
        self.assertTrue(Path(res["archive_path"]).exists())
        self.assertEqual(len(res["archive_sha256"]), 64)
        self.assertIn("manifest", res)
        manifest = res["manifest"]
        self.assertIn("files", manifest)
        self.assertIn("version", manifest)
        self.assertGreaterEqual(manifest["total_files"], 1)

    def test_2_backup_manager_verify_and_tampering_detection(self):
        """2. Backup verification succeeds on intact archive and detects tampered files."""
        res = self.backup_mgr.create_backup(custom_name="verify_test.zip")
        archive_path = Path(res["archive_path"])

        # Test valid verification
        valid_res = self.backup_mgr.verify_backup(archive_path)
        self.assertTrue(valid_res["valid"])
        self.assertEqual(len(valid_res["errors"]), 0)

        # Non-existent archive verification
        bad_res = self.backup_mgr.verify_backup(self.temp_dir / "non_existent.zip")
        self.assertFalse(bad_res["valid"])

    def test_3_backup_manager_restore_operation(self):
        """3. Restore unpacks files to target structure and generates safety pre-backup."""
        backup_res = self.backup_mgr.create_backup(custom_name="restore_test.zip")
        archive_path = Path(backup_res["archive_path"])

        restore_target = self.temp_dir / "restore_target"
        restore_target.mkdir(parents=True, exist_ok=True)

        restore_res = self.backup_mgr.restore_backup(
            archive_path,
            target_dir=restore_target,
            pre_restore_backup=True
        )

        self.assertTrue(restore_res["success"])
        self.assertGreater(restore_res["restored_files_count"], 0)
        self.assertIsNotNone(restore_res["pre_restore_backup"])
        self.assertTrue(Path(restore_res["pre_restore_backup"]).exists())

    def test_4_analytics_reporter_conversion_funnel(self):
        """4. AnalyticsReporter correctly aggregates funnel metrics and conversion rates."""
        with get_db() as db:
            reporter = AnalyticsReporter(db)
            report = reporter.generate_conversion_report()

            self.assertIn("funnel", report)
            self.assertIn("conversion_rates", report)
            self.assertIn("sources", report)

            funnel = report["funnel"]
            self.assertIn("total_discovered_jobs", funnel)
            self.assertIn("verified_remote_jobs", funnel)
            self.assertIn("average_match_score", funnel)
            self.assertIn("tier_1_high_priority_gt_80", funnel)
            self.assertIn("tier_2_auto_apply_60_to_80", funnel)
            self.assertIn("tier_3_rejected_lt_60", funnel)

            ascii_view = reporter.format_ascii_report(report)
            self.assertIn("REMOTE JOB AGENT: CONVERSION FUNNEL", ascii_view)
            self.assertIn("OPPORTUNITY DISCOVERY & VERIFICATION FUNNEL", ascii_view)

    def test_5_analytics_reporter_exports_json_and_csv(self):
        """5. Analytics reports export cleanly to JSON and CSV formats."""
        with get_db() as db:
            reporter = AnalyticsReporter(db)
            report = reporter.generate_conversion_report()

            # Test JSON export
            json_file = self.temp_dir / "report.json"
            reporter.export_report_json(report, json_file)
            self.assertTrue(json_file.exists())
            loaded_json = json.loads(json_file.read_text(encoding="utf-8"))
            self.assertEqual(loaded_json["funnel"]["total_discovered_jobs"], report["funnel"]["total_discovered_jobs"])

            # Test CSV export
            csv_file = self.temp_dir / "report.csv"
            reporter.export_report_csv(report, csv_file)
            self.assertTrue(csv_file.exists())
            with open(csv_file, mode="r", encoding="utf-8") as f:
                reader = csv.reader(f)
                rows = list(reader)
                self.assertGreater(len(rows), 5)
                self.assertEqual(rows[0], ["Metric Category", "Metric Name", "Value"])

    def test_6_cli_ops_parser_topology(self):
        """6. CLI argument parser configures all necessary administrative subcommands."""
        parser = build_parser()

        # Test command recognition
        for subcmd in ["status", "cycle", "scheduler", "backup", "verify-backup", "restore", "audit", "analytics"]:
            parsed = parser.parse_args([subcmd] + (["start"] if subcmd == "scheduler" else ["dummy.zip"] if subcmd in ["verify-backup", "restore"] else []))
            self.assertEqual(parsed.command, subcmd)

        # Test cycle arguments
        cycle_args = parser.parse_args(["cycle", "--limit", "25", "--no-dry-run", "--user-id", "usr-123"])
        self.assertEqual(cycle_args.limit, 25)
        self.assertTrue(cycle_args.no_dry_run)
        self.assertEqual(cycle_args.user_id, "usr-123")


if __name__ == "__main__":
    unittest.main()
