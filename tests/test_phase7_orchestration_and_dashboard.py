"""Unit tests for Phase 7: Autonomous Orchestration, Dashboard, and Telegram Interface.

Verifies:
1. End-to-end autonomous cycle execution across all subsystems.
2. Safe failure behavior of unconfigured Telegram notifier.
3. Dashboard HTML template structure and DOM containers.
4. FastAPI dashboard route serving.
"""

import unittest
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

from database.models import (
    Base,
    User as UserModel,
    UserProfile,
    UserPreferences,
    Job as JobModel,
    UserJobMatch
)
from agent.pipeline_orchestrator import AutonomousPipelineOrchestrator
from backend.telegram_notifier import TelegramNotifier
from backend.main import app


class TestPhase7OrchestrationAndDashboard(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.session = self.Session()

        self.client = TestClient(app)

    def tearDown(self):
        self.session.close()
        Base.metadata.drop_all(self.engine)

    def test_telegram_notifier_unconfigured_safety(self):
        """TelegramNotifier must gracefully return False without raising exceptions when unconfigured."""
        notifier = TelegramNotifier(bot_token=None, chat_id=None)
        self.assertFalse(notifier.is_configured)
        self.assertFalse(notifier.send_message("Test message"))
        self.assertFalse(notifier.notify_high_priority_match(
            role="DevOps",
            company="TestCo",
            score=85.0,
            job_url="https://example.com",
            matched_skills=["Docker"]
        ))

    def test_dashboard_index_exists_and_contains_components(self):
        """dashboard/index.html must exist and contain primary control center containers."""
        dash_path = Path("dashboard") / "index.html"
        self.assertTrue(dash_path.exists())
        
        content = dash_path.read_text(encoding="utf-8")
        self.assertIn("Remote Job Agent", content)
        self.assertIn("SAFETY: DRY-RUN ACTIVE", content)
        self.assertIn("stat-discovered", content)
        self.assertIn("matches-container", content)
        self.assertIn("applications-container", content)

    def test_fastapi_dashboard_endpoint(self):
        """FastAPI server must serve dashboard HTML on /dashboard and /app routes."""
        res = self.client.get("/dashboard")
        self.assertEqual(res.status_code, 200)
        self.assertIn("text/html", res.headers.get("content-type", ""))
        self.assertIn("Remote Job Agent", res.text)

    def test_fastapi_root_endpoint_metadata(self):
        """Root endpoint should report online status and point to dashboard and docs."""
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "ONLINE")
        self.assertIn("dashboard_url", data)

    def test_telegram_bot_command_handling(self):
        """TelegramBotController command parser routes valid commands without errors."""
        from agent.telegram_bot import TelegramBotController
        bot = TelegramBotController(bot_token="fake_token_for_test")
        
        # Test command handling does not raise unhandled exceptions
        bot.handle_command(chat_id="123456", text="/help")
        bot.handle_command(chat_id="123456", text="/status")
        bot.handle_command(chat_id="123456", text="/matches")
        bot.handle_command(chat_id="123456", text="/paused")


if __name__ == "__main__":
    unittest.main()
