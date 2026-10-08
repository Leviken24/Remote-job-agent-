"""Phase 24 Tests: Prometheus Telemetry, OpenMetrics, and Enterprise Multi-Region Failover."""

import unittest
from fastapi.testclient import TestClient

from database.connection import init_db
from backend.main import app
from backend.auth_deps import get_current_user
from backend.telemetry import telemetry_engine, TelemetryEngine
from agent.failover_manager import failover_manager, FailoverManager


class TestPhase24TelemetryAndEnterpriseFailover(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        init_db()

    def setUp(self):
        self.client = TestClient(app)

        class MockUser:
            id = "admin_p24"
            email = "admin@p24.com"
            name = "Admin P24"
            role = "admin"
            is_active = True

        class MockCandidate:
            id = "user_p24"
            email = "user@p24.com"
            name = "User P24"
            role = "user"
            is_active = True

        self.mock_admin = MockUser()
        self.mock_candidate = MockCandidate()

    def tearDown(self):
        app.dependency_overrides.clear()

    def test_telemetry_engine_prometheus_output(self):
        """Test telemetry engine produces standard Prometheus plaintext metrics."""
        engine = TelemetryEngine()
        engine.increment_counter("dry_runs_total", 5)
        engine.record_scheduler_duration(1.85)

        metrics_text = engine.generate_metrics()
        self.assertIsInstance(metrics_text, str)
        self.assertIn("# HELP remote_agent_users_total", metrics_text)
        self.assertIn("# TYPE remote_agent_users_total gauge", metrics_text)
        self.assertIn("remote_agent_jobs_discovered_total", metrics_text)
        self.assertIn("remote_agent_remote_jobs_total", metrics_text)
        self.assertIn("remote_agent_applications_total", metrics_text)
        self.assertIn("remote_agent_dry_runs_executed_total", metrics_text)
        self.assertIn("remote_agent_safety_dry_run_mode 1", metrics_text)
        self.assertIn("remote_agent_scheduler_last_duration_seconds 1.85", metrics_text)

    def test_metrics_http_endpoint(self):
        """Test GET /metrics returns HTTP 200 with text/plain OpenMetrics."""
        resp = self.client.get("/metrics")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/plain", resp.headers["content-type"])
        self.assertIn("remote_agent_safety_dry_run_mode", resp.text)
        self.assertIn("remote_agent_source_health_ratio", resp.text)

    def test_failover_manager_database_probe(self):
        """Test failover manager database probe verifies connectivity."""
        probe = failover_manager.check_database_health()
        self.assertEqual(probe["status"], "HEALTHY")
        self.assertGreaterEqual(probe["latency_ms"], 0.0)
        self.assertIsNotNone(probe["checked_at"])

    def test_failover_manager_cluster_and_simulation(self):
        """Test cluster status retrieval and failover simulation."""
        cluster = failover_manager.get_cluster_status()
        self.assertIn("node_region", cluster)
        self.assertIn("cluster_state", cluster)
        self.assertEqual(cluster["cluster_state"], "ONLINE")
        self.assertIn("standby_regions", cluster)
        self.assertIn("us-west-2", cluster["standby_regions"])

        # Test failover simulation
        sim = failover_manager.trigger_failover_test(target_region="eu-west-1")
        self.assertEqual(sim["status"], "FAILOVER_SUCCESS")
        self.assertEqual(sim["active_region"], "eu-west-1")
        self.assertEqual(sim["current_role"], "FAILOVER_ACTIVE")

        # Reset role
        failover_manager.role = "PRIMARY"

    def test_failover_api_endpoints(self):
        """Test GET /api/admin/failover-status and POST /api/admin/failover-test."""
        # 1. Candidate forbidden -> 403
        app.dependency_overrides[get_current_user] = lambda: self.mock_candidate
        resp_cand = self.client.get("/api/admin/failover-status")
        self.assertEqual(resp_cand.status_code, 403)

        # 2. Admin allowed -> 200
        app.dependency_overrides[get_current_user] = lambda: self.mock_admin
        resp_admin = self.client.get("/api/admin/failover-status")
        self.assertEqual(resp_admin.status_code, 200)
        data = resp_admin.json()
        self.assertEqual(data["cluster_state"], "ONLINE")

        # 3. Admin simulates failover
        resp_sim = self.client.post("/api/admin/failover-test", json={"target_region": "ap-southeast-1"})
        self.assertEqual(resp_sim.status_code, 200)
        sim_data = resp_sim.json()
        self.assertEqual(sim_data["active_region"], "ap-southeast-1")

        # Reset
        failover_manager.role = "PRIMARY"


if __name__ == "__main__":
    unittest.main()
