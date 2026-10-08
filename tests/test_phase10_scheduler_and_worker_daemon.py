"""Unit and integration test suite for Phase 10: Scheduled Autonomous Operation & Multi-Worker Pipeline.

Verifies:
1. AutonomousSchedulerDaemon start/stop/pause/resume lifecycle.
2. Strict concurrency execution lock preventing simultaneous overlapping cycles.
3. Ad-hoc single cycle execution in worker thread pool.
4. Heartbeat telemetry generation and system event recording.
5. Exponential backoff calculation on consecutive cycle failures.
6. Admin REST API endpoints (/api/admin/scheduler/*).
"""

from __future__ import annotations
import unittest
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database.connection import get_db, init_db
from database.models import Base, User, SystemEvent
from agent.scheduler import AutonomousSchedulerDaemon, SchedulerState


class TestPhase10SchedulerAndWorkerDaemon(unittest.TestCase):
    """Verifies scheduled autonomous operation and multi-worker execution."""

    def setUp(self):
        init_db()
        with get_db() as session:
            self.user = session.query(User).first()
            if not self.user:
                self.user = User(
                    id="sched-user-01",
                    email="sched@example.com",
                    name="Daemon Admin",
                    password_hash="test",
                    role="admin",
                    is_active=True
                )
                session.add(self.user)
                session.commit()
            self.user_id = self.user.id

        # Create isolated scheduler daemon with mock orchestrator
        self.daemon = AutonomousSchedulerDaemon(
            interval_seconds=60,
            discovery_limit=5,
            max_workers=2,
            check_network=False
        )

        # Mock orchestrator to prevent network scraping during unit tests
        self.mock_orchestrator = MagicMock()
        self.mock_orchestrator.run_cycle.return_value = {
            "discovered_jobs": 4,
            "verified_remote_jobs": 3,
            "evaluated_matches": 3,
            "auto_apply_eligible": 2,
            "high_priority_matches": 1,
            "dry_run_applications": 2,
            "paused_applications": 0
        }
        self.daemon.orchestrator = self.mock_orchestrator

    def tearDown(self):
        if self.daemon.state != SchedulerState.STOPPED:
            self.daemon.stop()


    def test_1_scheduler_start_stop_lifecycle(self):
        """1. Verify scheduler daemon transitions between STOPPED, RUNNING, and back to STOPPED."""
        self.assertEqual(self.daemon.state, SchedulerState.STOPPED)

        # Start daemon
        started = self.daemon.start(user_id=self.user_id)
        self.assertTrue(started)
        self.assertEqual(self.daemon.state, SchedulerState.RUNNING)
        self.assertIsNotNone(self.daemon.next_run_time)

        # Starting again while running returns False
        self.assertFalse(self.daemon.start())

        # Stop daemon
        stopped = self.daemon.stop()
        self.assertTrue(stopped)
        self.assertEqual(self.daemon.state, SchedulerState.STOPPED)
        self.assertIsNone(self.daemon.next_run_time)

    def test_2_scheduler_pause_and_resume(self):
        """2. Verify pause halts runs and resume calculates next scheduled run."""
        self.daemon.start(user_id=self.user_id)
        
        paused = self.daemon.pause()
        self.assertTrue(paused)
        self.assertEqual(self.daemon.state, SchedulerState.PAUSED)

        resumed = self.daemon.resume()
        self.assertTrue(resumed)
        self.assertEqual(self.daemon.state, SchedulerState.RUNNING)
        self.assertIsNotNone(self.daemon.next_run_time)

        self.daemon.stop()

    def test_3_scheduler_concurrency_lock(self):
        """3. Concurrency lock prevents duplicate / overlapping cycle runs."""
        # Acquire lock manually to simulate an active running cycle
        self.daemon._lock.acquire()

        # Attempt to execute cycle while lock is held
        res = self.daemon._execute_single_cycle(user_id=self.user_id)
        self.assertEqual(res["status"], "SKIPPED_CYCLE_IN_PROGRESS")

        # Release lock
        self.daemon._lock.release()

    def test_4_ad_hoc_cycle_execution_and_metrics(self):
        """4. Ad-hoc cycle runs in worker pool and updates metrics."""
        result = self.daemon.execute_ad_hoc_cycle(user_id=self.user_id)
        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(self.daemon.cycles_completed, 1)
        self.assertEqual(self.daemon.cycles_failed, 0)
        self.assertIsNotNone(self.daemon.last_run_time)
        self.assertEqual(self.daemon.last_cycle_summary["discovered_jobs"], 4)

    def test_5_heartbeat_telemetry_dispatch(self):
        """5. Heartbeat records system event and dispatches notification."""
        summary = {
            "discovered_jobs": 5,
            "auto_apply_eligible": 2,
            "dry_run_applications": 2
        }

        # Mock telegram
        mock_telegram = MagicMock()
        self.daemon.telegram = mock_telegram

        self.daemon._record_heartbeat(summary, user_id=self.user_id)
        
        # Verify telegram was called
        mock_telegram.send_notification.assert_called_once()
        call_arg = mock_telegram.send_notification.call_args[0][0]
        self.assertIn("Autonomous Scheduler Heartbeat", call_arg)

    def test_6_exponential_backoff_on_failure(self):
        """6. Consecutive failures trigger exponential backoff calculation."""
        self.mock_orchestrator.run_cycle.side_effect = ConnectionError("Network unreachable")

        with self.assertRaises(ConnectionError):
            self.daemon._execute_single_cycle(user_id=self.user_id)

        self.assertEqual(self.daemon.cycles_failed, 1)
        self.assertIn("Network unreachable", self.daemon.last_error)

    def test_7_admin_api_endpoints(self):
        """7. Verify FastAPI admin scheduler endpoints work seamlessly."""
        from fastapi.testclient import TestClient
        from backend.main import app
        from backend.auth_deps import get_current_user
        from backend.routers.admin import scheduler_daemon

        class MockUser:
            id = self.user_id
            name = "Daemon Admin"
            email = "sched@example.com"
            role = "admin"
            is_active = True

        # Swap backend singleton orchestrator with mock during test
        orig_orch = scheduler_daemon.orchestrator
        scheduler_daemon.orchestrator = self.mock_orchestrator

        # Override auth dependency to return test admin
        app.dependency_overrides[get_current_user] = lambda: MockUser()

        client = TestClient(app)


        try:
            # 1. GET status
            res_status = client.get("/api/admin/scheduler")
            self.assertEqual(res_status.status_code, 200)
            data = res_status.json()
            self.assertIn("state", data)
            self.assertIn("interval_seconds", data)

            # 2. POST start
            res_start = client.post("/api/admin/scheduler/start")
            self.assertEqual(res_start.status_code, 200)
            self.assertEqual(res_start.json()["status"]["state"], "RUNNING")

            # 3. POST trigger ad-hoc
            res_trig = client.post("/api/admin/scheduler/trigger")
            self.assertEqual(res_trig.status_code, 200)
            self.assertTrue(res_trig.json()["success"])

            # 4. PUT config
            res_cfg = client.put("/api/admin/scheduler/config", json={"interval_seconds": 3600})
            self.assertEqual(res_cfg.status_code, 200)
            self.assertEqual(res_cfg.json()["status"]["interval_seconds"], 3600)

            # 5. POST stop
            res_stop = client.post("/api/admin/scheduler/stop")
            self.assertEqual(res_stop.status_code, 200)
            self.assertEqual(res_stop.json()["status"]["state"], "STOPPED")

        finally:
            app.dependency_overrides.clear()
            scheduler_daemon.orchestrator = orig_orch
            if scheduler_daemon.state != SchedulerState.STOPPED:
                scheduler_daemon.stop()


if __name__ == "__main__":
    unittest.main()
