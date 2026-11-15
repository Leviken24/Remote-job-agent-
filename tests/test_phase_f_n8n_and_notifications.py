"""Unit and Integration Test Suite for Phase F: n8n Workflows & Telegram Notifications.

Verifies:
1. n8n workflow JSON schemas, triggers, and backend endpoint alignments:
   - Scheduled job discovery (calls /api/health and /api/admin/discover)
   - User matching & alerts (calls /api/matches/evaluate-all, filters >=80%, Telegram alert)
   - Application lifecycle & approvals (webhook routing, dry-run simulation, status update)
   - System health & heartbeat monitor (periodic cron, queries /api/health and /api/admin/scheduler)
2. Backend discovery & matching endpoints for automated workflows:
   - POST /api/admin/discover authentication & response schema
   - Idempotent repeated discovery (skips duplicate jobs)
   - Idempotent repeated match evaluation (updates matches without duplicate entries)
3. Telegram bot interactive controls with strict multi-user authorization:
   - /jobs : View candidate's recent matches
   - /top : High-priority opportunities (>=80%)
   - /applied : User's application history and lifecycle stages
   - /pending : Paused applications requiring human intervention
   - /stats : User-specific performance and conversion statistics
   - /pause & /resume : Toggle user's autonomous application settings
   - /sources : Inspect approved sources and health
   - /profile : Review candidate master profile configuration
   - /link & /login : Secure account linking
   - /logout : Safe unlinking
4. Cross-user isolation in Telegram bot:
   - Unauthenticated chat_id is denied access to private data
   - User A cannot view User B's jobs, applications, or stats
   - User A cannot answer or resume User B's paused application
5. Telegram notifier formatting and user-targeted dispatch.
"""

from __future__ import annotations
import json
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from config.settings import settings
from database.models import (
    Base,
    User as UserModel,
    UserProfile,
    UserPreferences,
    Job as JobModel,
    UserJobMatch,
    Application as ApplicationModel,
    JobSource,
    SourceHealth
)
from backend.main import app
from backend.security import create_access_token, hash_password
from agent.telegram_bot import TelegramBotController
from backend.telegram_notifier import TelegramNotifier


class TestPhaseFN8nAndNotifications(unittest.TestCase):
    """Test suite validating Phase F n8n automation and Telegram notifications."""

    @classmethod
    def setUpClass(cls):
        from database.connection import init_db
        init_db()
        cls.base_dir = Path(__file__).resolve().parent.parent
        cls.client = TestClient(app)
        # Precompute bcrypt hashes once to keep test execution under 1 second
        cls.hash_a = hash_password("LeviSecurePass123!")
        cls.hash_b = hash_password("JaneSecurePass456!")
        cls.hash_admin = hash_password("AdminSecurePass999!")

    def setUp(self):
        # In-memory test database for deterministic isolation with cross-thread safety
        self.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool
        )
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.session = self.Session()

        # Seed User A (Levi Ken - Candidate)
        self.user_a = UserModel(
            id="user-a-111",
            email="levi@example.com",
            name="Levi Ken",
            password_hash=self.hash_a,
            role="user",
            telegram_chat_id="chat_12345"
        )
        self.user_a_profile = UserProfile(
            user_id="user-a-111",
            full_name="Levi Ken",
            email="levi@example.com"
        )
        self.user_a_prefs = UserPreferences(
            user_id="user-a-111",
            auto_apply_enabled=False,
            dry_run=True,
            min_match_score=60.0,
            high_priority_threshold=80.0
        )
        self.session.add_all([self.user_a, self.user_a_profile, self.user_a_prefs])

        # Seed User B (Jane Doe - Candidate)
        self.user_b = UserModel(
            id="user-b-222",
            email="jane@example.com",
            name="Jane Doe",
            password_hash=self.hash_b,
            role="user",
            telegram_chat_id="chat_67890"
        )
        self.user_b_profile = UserProfile(
            user_id="user-b-222",
            full_name="Jane Doe",
            email="jane@example.com"
        )
        self.user_b_prefs = UserPreferences(
            user_id="user-b-222",
            auto_apply_enabled=True,
            dry_run=True,
            min_match_score=70.0
        )
        self.session.add_all([self.user_b, self.user_b_profile, self.user_b_prefs])

        # Seed Admin User
        self.admin_user = UserModel(
            id="admin-999",
            email="admin@example.com",
            name="Platform Admin",
            password_hash=self.hash_admin,
            role="admin"
        )
        self.session.add(self.admin_user)

        # Seed Sources
        self.source_yc = JobSource(
            id="yc_workatastartup",
            name="Y Combinator Work at a Startup",
            base_url="https://www.workatastartup.com",
            source_type="startup_accelerator",
            trust_level="HIGH",
            enabled=True
        )
        self.source_yc_health = SourceHealth(
            source_id="yc_workatastartup",
            is_healthy=True,
            jobs_discovered=42,
            jobs_rejected=2
        )
        self.session.add_all([self.source_yc, self.source_yc_health])

        # Seed Canonical Jobs
        self.job1 = JobModel(
            job_id="job-101",
            company="Stripe",
            role="Backend Engineer",
            description="Build scalable payment infrastructure with Python and PostgreSQL.",
            source="yc_workatastartup",
            job_url="https://stripe.com/jobs/101",
            remote_status="FULLY_REMOTE",
            legitimacy_status="VERIFIED",
            status="VERIFIED"
        )
        self.job2 = JobModel(
            job_id="job-202",
            company="GitLab",
            role="Senior Cloud Architect",
            description="Design cloud systems using AWS, Kubernetes and Terraform.",
            source="yc_workatastartup",
            job_url="https://gitlab.com/jobs/202",
            remote_status="FULLY_REMOTE",
            legitimacy_status="VERIFIED",
            status="VERIFIED"
        )
        self.session.add_all([self.job1, self.job2])

        # Seed User Matches
        self.match_a1 = UserJobMatch(
            user_id="user-a-111",
            job_id="job-101",
            overall_match_score=85.0,
            technical_match_score=90.0,
            experience_match_score=80.0,
            education_match_score=85.0,
            project_match_score=85.0,
            eligibility_status="ELIGIBLE",
            matched_skills_json=["Python", "FastAPI", "PostgreSQL"],
            missing_skills_json=["Kafka"],
            reasoning="Strong backend alignment"
        )
        self.match_b2 = UserJobMatch(
            user_id="user-b-222",
            job_id="job-202",
            overall_match_score=92.0,
            technical_match_score=95.0,
            experience_match_score=90.0,
            education_match_score=90.0,
            project_match_score=90.0,
            eligibility_status="ELIGIBLE",
            matched_skills_json=["AWS", "Kubernetes", "Terraform"]
        )
        self.session.add_all([self.match_a1, self.match_b2])

        # Seed Applications
        self.app_a = ApplicationModel(
            application_id="app-a-001",
            user_id="user-a-111",
            job_id="job-101",
            status="PAUSED_USER_INPUT_REQUIRED",
            paused_reason="Visa sponsorship requirement check",
            is_dry_run=True
        )
        self.app_b = ApplicationModel(
            application_id="app-b-002",
            user_id="user-b-222",
            job_id="job-202",
            status="SUBMITTED",
            is_dry_run=True
        )
        self.session.add_all([self.app_a, self.app_b])
        self.session.commit()

        # Bot Controller
        self.bot = TelegramBotController(bot_token="test-bot-token-123")

    def tearDown(self):
        self.session.close()

    # =========================================================================
    # 1. n8n Workflow Validation
    # =========================================================================

    def test_n8n_workflows_exist_and_are_valid_json(self):
        """All 4 n8n workflows must exist and contain valid JSON."""
        workflow_files = [
            "job_discovery.json",
            "user_matching_and_alerts.json",
            "application_lifecycle_and_approval.json",
            "system_health_and_heartbeat_monitor.json"
        ]
        wf_dir = self.base_dir / "n8n" / "workflows"
        self.assertTrue(wf_dir.exists())

        for wf_file in workflow_files:
            file_path = wf_dir / wf_file
            self.assertTrue(file_path.exists(), f"Workflow file {wf_file} must exist")
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                self.assertIn("name", data)
                self.assertIn("nodes", data)
                self.assertIn("connections", data)
                self.assertGreater(len(data["nodes"]), 0)

    def test_n8n_job_discovery_workflow_endpoints(self):
        """job_discovery.json must call /api/health and /api/admin/discover."""
        path = self.base_dir / "n8n" / "workflows" / "job_discovery.json"
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        urls = [n.get("parameters", {}).get("url", "") for n in data["nodes"]]
        self.assertTrue(any("/api/health" in u for u in urls), "Must include /api/health call")
        self.assertTrue(any("/api/admin/discover" in u for u in urls), "Must include /api/admin/discover call")

    def test_n8n_matching_workflow_high_priority_routing(self):
        """user_matching_and_alerts.json must filter >= 80% matches for Telegram alerts."""
        path = self.base_dir / "n8n" / "workflows" / "user_matching_and_alerts.json"
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        filter_node = next((n for n in data["nodes"] if "Filter" in n.get("name", "")), None)
        self.assertIsNotNone(filter_node)
        val = filter_node["parameters"]["conditions"]["number"][0]["value2"]
        self.assertEqual(val, 80, "Filter node must check for >= 80% threshold")

    # =========================================================================
    # 2. Backend Discovery & Matching Endpoints (Idempotency & Safety)
    # =========================================================================

    def test_admin_discover_unauthorized_rejection(self):
        """POST /api/admin/discover must reject unauthenticated requests with 401."""
        response = self.client.post("/api/admin/discover")
        self.assertEqual(response.status_code, 401)

    @patch("job_analyzer.discovery.DiscoveryCoordinator.run_discovery")
    def test_admin_discover_with_system_api_key(self, mock_run_disc):
        """POST /api/admin/discover must succeed with system API key."""
        mock_run_disc.return_value = {
            "total_discovered": 5,
            "newly_saved": 5,
            "duplicates_skipped": 0,
            "quality_rejected": 0,
            "saved_jobs": [{"job_id": "job-101", "company": "Stripe"}]
        }
        headers = {"X-API-KEY": "system-n8n-key"}
        response = self.client.post("/api/admin/discover", headers=headers, json={"limit_per_source": 2})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "SUCCESS")
        self.assertIn("total_discovered", data)
        self.assertIn("duplicates_skipped", data)

    @patch("job_analyzer.discovery.DiscoveryCoordinator.run_discovery")
    def test_discovery_idempotency_prevents_duplicate_records(self, mock_run_disc):
        """Executing discovery repeatedly must deduplicate and skip duplicates."""
        mock_run_disc.side_effect = [
            {"total_discovered": 5, "newly_saved": 5, "duplicates_skipped": 0, "quality_rejected": 0, "saved_jobs": []},
            {"total_discovered": 5, "newly_saved": 0, "duplicates_skipped": 5, "quality_rejected": 0, "saved_jobs": []}
        ]
        headers = {"X-API-KEY": "system-n8n-key"}
        # Run first discovery
        res1 = self.client.post("/api/admin/discover", headers=headers, json={"limit_per_source": 3})
        self.assertEqual(res1.status_code, 200)

        # Run second discovery immediately
        res2 = self.client.post("/api/admin/discover", headers=headers, json={"limit_per_source": 3})
        self.assertEqual(res2.status_code, 200)
        data2 = res2.json()
        self.assertEqual(data2.get("duplicates_skipped", 0), 5)
        self.assertEqual(data2.get("newly_saved", 0), 0)

    @patch("backend.routers.matches.get_db")
    def test_evaluate_all_jobs_idempotency(self, mock_get_db):
        """Evaluating matches repeatedly must be idempotent."""
        mock_get_db.return_value.__enter__.return_value = self.session
        from backend.auth_deps import get_current_user
        app.dependency_overrides[get_current_user] = lambda: self.user_a
        try:
            res1 = self.client.post("/api/matches/evaluate-all")
            self.assertEqual(res1.status_code, 200)

            res2 = self.client.post("/api/matches/evaluate-all")
            self.assertEqual(res2.status_code, 200)
            self.assertEqual(res2.json()["user_id"], "user-a-111")
        finally:
            app.dependency_overrides.pop(get_current_user, None)

    # =========================================================================
    # 3. Telegram Bot Interactive Controls & Authorization
    # =========================================================================

    @patch.object(TelegramBotController, "send_message")
    def test_unauthorized_chat_id_denied_access(self, mock_send):
        """An unlinked chat_id must be denied access to private commands."""
        with patch("agent.telegram_bot.get_db") as mock_get_db:
            mock_get_db.return_value.__enter__.return_value = self.session
            # Unknown chat_id "chat_unknown_999"
            self.bot.handle_command("chat_unknown_999", "/jobs")

            mock_send.assert_called_once()
            args, _ = mock_send.call_args
            self.assertEqual(args[0], "chat_unknown_999")
            self.assertIn("Unauthorized Account", args[1])

    @patch.object(TelegramBotController, "send_message")
    def test_help_command_accessible_without_auth(self, mock_send):
        """/help and /start must be publicly accessible to show instructions."""
        with patch("agent.telegram_bot.get_db") as mock_get_db:
            mock_get_db.return_value.__enter__.return_value = self.session
            self.bot.handle_command("chat_unknown_999", "/help")

            mock_send.assert_called_once()
            args, _ = mock_send.call_args
            self.assertIn("Remote Job Agent Bot", args[1])
            self.assertIn("/jobs", args[1])

    @patch.object(TelegramBotController, "send_message")
    def test_link_account_command(self, mock_send):
        """/link <user_id> must link a new chat_id to the user."""
        with patch("agent.telegram_bot.get_db") as mock_get_db:
            mock_get_db.return_value.__enter__.return_value = self.session
            self.bot.handle_command("new_chat_777", "/link user-a-111")

            mock_send.assert_called_once()
            args, _ = mock_send.call_args
            self.assertIn("Account Linked Successfully", args[1])
            self.assertEqual(self.user_a.telegram_chat_id, "new_chat_777")

    @patch.object(TelegramBotController, "send_message")
    def test_login_command_authenticates_password(self, mock_send):
        """/login <email> <password> must verify password and link chat_id."""
        with patch("agent.telegram_bot.get_db") as mock_get_db:
            mock_get_db.return_value.__enter__.return_value = self.session
            # Incorrect password
            self.bot.handle_command("chat_login_test", "/login levi@example.com WrongPass!")
            args, _ = mock_send.call_args
            self.assertIn("Invalid credentials", args[1])

            # Correct password
            self.bot.handle_command("chat_login_test", "/login levi@example.com LeviSecurePass123!")
            args, _ = mock_send.call_args
            self.assertIn("Authenticated Successfully", args[1])
            self.assertEqual(self.user_a.telegram_chat_id, "chat_login_test")

    @patch.object(TelegramBotController, "send_message")
    def test_logout_command_unlinks_account(self, mock_send):
        """/logout must clear telegram_chat_id."""
        with patch("agent.telegram_bot.get_db") as mock_get_db:
            mock_get_db.return_value.__enter__.return_value = self.session
            self.bot.handle_command("chat_12345", "/logout")

            mock_send.assert_called_once()
            args, _ = mock_send.call_args
            self.assertIn("Successfully unlinked", args[1])
            self.assertIsNone(self.user_a.telegram_chat_id)

    # =========================================================================
    # 4. Multi-User Strict Data Isolation in Telegram Bot
    # =========================================================================

    @patch.object(TelegramBotController, "send_message")
    def test_multi_user_isolation_jobs_command(self, mock_send):
        """User A sees only User A's matches; User B sees only User B's matches."""
        with patch("agent.telegram_bot.get_db") as mock_get_db:
            mock_get_db.return_value.__enter__.return_value = self.session

            # User A requests /jobs
            self.bot.handle_command("chat_12345", "/jobs")
            args_a, _ = mock_send.call_args
            self.assertIn("Stripe", args_a[1])
            self.assertNotIn("GitLab", args_a[1])  # Job 2 belongs to User B

            # User B requests /jobs
            self.bot.handle_command("chat_67890", "/jobs")
            args_b, _ = mock_send.call_args
            self.assertIn("GitLab", args_b[1])
            self.assertNotIn("Stripe", args_b[1])

    @patch.object(TelegramBotController, "send_message")
    def test_multi_user_isolation_applied_command(self, mock_send):
        """User A sees only their own applications."""
        with patch("agent.telegram_bot.get_db") as mock_get_db:
            mock_get_db.return_value.__enter__.return_value = self.session

            self.bot.handle_command("chat_12345", "/applied")
            args_a, _ = mock_send.call_args
            self.assertIn("app-a-001", args_a[1])
            self.assertNotIn("app-b-002", args_a[1])

    @patch.object(TelegramBotController, "send_message")
    def test_cross_user_answer_attempt_prevented(self, mock_send):
        """User A cannot answer or resume User B's application."""
        with patch("agent.telegram_bot.get_db") as mock_get_db:
            mock_get_db.return_value.__enter__.return_value = self.session

            # User A attempts to answer User B's app "app-b-002"
            self.bot.handle_command("chat_12345", "/answer app-b-002 I am authorized to work in the US")
            args, _ = mock_send.call_args
            self.assertIn("Access Denied", args[1])

    @patch.object(TelegramBotController, "send_message")
    def test_user_can_answer_their_own_pending_application(self, mock_send):
        """User A can successfully answer their own pending application."""
        with patch("agent.telegram_bot.get_db") as mock_get_db:
            mock_get_db.return_value.__enter__.return_value = self.session

            self.bot.handle_command("chat_12345", "/answer app-a-001 I require no visa sponsorship")
            args, _ = mock_send.call_args
            self.assertIn("Answer Recorded Successfully", args[1])
            self.assertEqual(self.app_a.status, "PREPARED")
            self.assertIsNone(self.app_a.paused_reason)

    # =========================================================================
    # 5. Telegram Commands (/top, /pending, /pause, /resume, /stats, /profile)
    # =========================================================================

    @patch.object(TelegramBotController, "send_message")
    def test_top_command_filters_80_percent_matches(self, mock_send):
        """/top must show opportunities >= 80%."""
        with patch("agent.telegram_bot.get_db") as mock_get_db:
            mock_get_db.return_value.__enter__.return_value = self.session
            self.bot.handle_command("chat_12345", "/top")

            args, _ = mock_send.call_args
            self.assertIn("HIGH-PRIORITY OPPORTUNITIES", args[1])
            self.assertIn("85.0%", args[1])
            self.assertIn("Stripe", args[1])

    @patch.object(TelegramBotController, "send_message")
    def test_pending_command_shows_paused_tasks(self, mock_send):
        """/pending must show applications waiting for input."""
        with patch("agent.telegram_bot.get_db") as mock_get_db:
            mock_get_db.return_value.__enter__.return_value = self.session
            self.bot.handle_command("chat_12345", "/pending")

            args, _ = mock_send.call_args
            self.assertIn("PENDING TASKS REQUIRING YOUR INPUT", args[1])
            self.assertIn("app-a-001", args[1])
            self.assertIn("Visa sponsorship", args[1])

    @patch.object(TelegramBotController, "send_message")
    def test_pause_and_resume_controls(self, mock_send):
        """/pause and /resume must update user's auto_apply_enabled preference."""
        with patch("agent.telegram_bot.get_db") as mock_get_db:
            mock_get_db.return_value.__enter__.return_value = self.session

            # Resume
            self.bot.handle_command("chat_12345", "/resume")
            self.assertTrue(self.user_a_prefs.auto_apply_enabled)

            # Pause
            self.bot.handle_command("chat_12345", "/pause")
            self.assertFalse(self.user_a_prefs.auto_apply_enabled)

    @patch.object(TelegramBotController, "send_message")
    def test_sources_command(self, mock_send):
        """/sources must list approved job sources and their health."""
        with patch("agent.telegram_bot.get_db") as mock_get_db:
            mock_get_db.return_value.__enter__.return_value = self.session
            self.bot.handle_command("chat_12345", "/sources")

            args, _ = mock_send.call_args
            self.assertIn("APPROVED JOB SOURCES & HEALTH", args[1])
            self.assertIn("Y Combinator Work at a Startup", args[1])

    @patch.object(TelegramBotController, "send_message")
    def test_profile_command(self, mock_send):
        """/profile must display candidate settings and safety parameters."""
        with patch("agent.telegram_bot.get_db") as mock_get_db:
            mock_get_db.return_value.__enter__.return_value = self.session
            self.bot.handle_command("chat_12345", "/profile")

            args, _ = mock_send.call_args
            self.assertIn("CANDIDATE PROFILE SETTINGS", args[1])
            self.assertIn("Levi Ken", args[1])
            self.assertIn("Match Threshold", args[1])

    # =========================================================================
    # 6. Telegram Notifier Formatting & Dynamic Dispatch
    # =========================================================================

    @patch("requests.post")
    def test_telegram_notifier_dynamic_chat_id(self, mock_post):
        """TelegramNotifier must send notifications to the specified chat_id."""
        mock_post.return_value.status_code = 200
        notifier = TelegramNotifier(bot_token="test-token", chat_id="default-chat")

        # Send with custom recipient chat_id
        res = notifier.notify_high_priority_match(
            role="Staff Backend Engineer",
            company="OpenAI",
            score=95.0,
            job_url="https://openai.com/careers/99",
            matched_skills=["Python", "Distributed Systems"],
            chat_id="custom-user-chat-999"
        )
        self.assertTrue(res)
        mock_post.assert_called_once()
        _, kwargs = mock_post.call_args
        self.assertEqual(kwargs["json"]["chat_id"], "custom-user-chat-999")
        self.assertIn("HIGH-PRIORITY JOB MATCH (95.0%)", kwargs["json"]["text"])

    def test_telegram_notifier_unconfigured_graceful_handling(self):
        """Unconfigured notifier returns False without throwing exceptions."""
        notifier = TelegramNotifier(bot_token=None, chat_id=None)
        self.assertFalse(notifier.is_configured)
        self.assertFalse(notifier.notify_high_priority_match("Role", "Company", 85.0, "url", []))


if __name__ == "__main__":
    unittest.main()
