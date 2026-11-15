"""Automated validation tests for Phase H — Deployment Readiness.

Validates:
1. Dockerfile configuration, non-root user enforcement, health check probes.
2. Docker Compose multi-service definitions, volume persistence, and network security.
3. Render Blueprint specification (render.yaml) for web backend and managed PostgreSQL.
4. Vercel deployment specification (vercel.json) for frontend rewrites and security headers.
5. CORS security policy: explicit origins and Vercel preview domain regex verification.
6. Health check endpoints (/api/health and /api/health/) returning HTTP 200 without redirect.
7. Prometheus metrics exposition (/metrics).
8. Environment template synchronization (.env.example & config/deploy.env.example).
9. Private resume storage isolation (non-public directory).
"""

from __future__ import annotations
import os
import re
import unittest
from pathlib import Path
from fastapi.testclient import TestClient

from config.settings import settings
from backend.main import app

BASE_DIR = Path(__file__).resolve().parent.parent


class TestPhaseHDeploymentReadiness(unittest.TestCase):
    """Test suite for deployment readiness and infrastructure configurations."""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_dockerfile_security_and_structure(self):
        """Confirm Dockerfile employs non-root user, proper directories, and health checks."""
        dockerfile_path = BASE_DIR / "Dockerfile"
        self.assertTrue(dockerfile_path.exists(), "Dockerfile must exist in project root")

        content = dockerfile_path.read_text(encoding="utf-8")

        # 1. Non-root user enforcement
        self.assertIn("useradd", content, "Dockerfile must create a dedicated non-root user")
        self.assertIn("USER appuser", content, "Dockerfile must switch to non-root USER appuser")

        # 2. Healthcheck definition
        self.assertIn("HEALTHCHECK", content, "Dockerfile must define a container HEALTHCHECK")
        self.assertIn("http://localhost:8000/api/health", content, "Healthcheck must probe /api/health")

        # 3. Port exposure
        self.assertIn("EXPOSE 8000", content, "Dockerfile must expose application port 8000")

        # 4. Storage directories creation
        self.assertIn("/app/data/storage", content, "Dockerfile must create persistent storage directory")

    def test_docker_compose_multi_service_topology(self):
        """Confirm docker-compose.yml defines postgres, backend, n8n, and persistent volumes."""
        compose_path = BASE_DIR / "docker-compose.yml"
        self.assertTrue(compose_path.exists(), "docker-compose.yml must exist")

        content = compose_path.read_text(encoding="utf-8")

        # Service definitions
        self.assertIn("postgres:", content, "Compose must define PostgreSQL service")
        self.assertIn("agent-backend:", content, "Compose must define agent-backend service")
        self.assertIn("n8n:", content, "Compose must define n8n workflow engine service")

        # Volume persistence
        self.assertIn("postgres_data:", content, "PostgreSQL must have persistent volume")
        self.assertIn("storage_data:", content, "Backend must have persistent storage volume")
        self.assertIn("n8n_data:", content, "n8n must have persistent volume")

        # Port security: internal database should not be exposed globally on 0.0.0.0
        self.assertIn("127.0.0.1:5432:5432", content, "PostgreSQL port must be bound to localhost only")
        self.assertIn("127.0.0.1:5678:5678", content, "n8n editor must be bound to localhost only")

        # Host Ollama connectivity
        self.assertIn("host.docker.internal", content, "Compose must configure host gateway for Ollama")

    def test_render_blueprint_specification(self):
        """Validate render.yaml for Render cloud backend and managed database."""
        render_path = BASE_DIR / "render.yaml"
        self.assertTrue(render_path.exists(), "render.yaml must exist")

        content = render_path.read_text(encoding="utf-8")

        # Web service
        self.assertIn("name: remote-job-agent-backend", content)
        self.assertIn("healthCheckPath: /api/health", content)
        self.assertIn("mountPath: /app/data/storage", content)

        # Database service
        self.assertIn("name: rja-postgres", content)
        self.assertIn("databaseName: remote_job_agent", content)

        # Mandatory safety flags
        self.assertIn("DRY_RUN", content)
        self.assertIn("AUTO_APPLY_ENABLED", content)

    def test_vercel_frontend_specification(self):
        """Validate vercel.json for frontend Edge routing and security headers."""
        vercel_path = BASE_DIR / "vercel.json"
        self.assertTrue(vercel_path.exists(), "vercel.json must exist")

        content = vercel_path.read_text(encoding="utf-8")

        # API rewrite rule
        self.assertIn("/api/:path*", content, "Vercel must proxy /api requests to Render backend")

        # Security headers
        self.assertIn("X-Content-Type-Options", content)
        self.assertIn("X-Frame-Options", content)
        self.assertIn("X-XSS-Protection", content)
        self.assertIn("Referrer-Policy", content)

    def test_health_check_endpoints(self):
        """Verify /api/health and /api/health/ return HTTP 200 without redirect loops."""
        for path in ["/api/health", "/api/health/"]:
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, f"Path {path} must return 200 OK")
            data = resp.json()
            self.assertIn("platform_status", data)
            self.assertIn("dry_run_mode", data)
            self.assertIn("subsystems", data)
            self.assertEqual(data["subsystems"]["database"]["status"], "CONNECTED")
            self.assertEqual(data["subsystems"]["resume_storage"]["status"], "CONNECTED")

    def test_prometheus_metrics_exposition(self):
        """Verify /metrics returns Prometheus text format."""
        resp = self.client.get("/metrics")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/plain", resp.headers["content-type"])
        self.assertIn("remote_agent_jobs_discovered_total", resp.text)
        self.assertIn("remote_agent_safety_dry_run_mode", resp.text)

    def test_cors_policy_allowed_origin(self):
        """Verify CORS allows registered localhost and Vercel preview domains."""
        # 1. Allowed localhost origin
        resp = self.client.options(
            "/api/health",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "GET"
            }
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("access-control-allow-origin"), "http://localhost:3000")
        self.assertEqual(resp.headers.get("access-control-allow-credentials"), "true")

        # 2. Vercel preview regex match
        resp_vercel = self.client.options(
            "/api/health",
            headers={
                "Origin": "https://remote-job-agent-preview-123.vercel.app",
                "Access-Control-Request-Method": "GET"
            }
        )
        self.assertEqual(resp_vercel.status_code, 200)
        self.assertEqual(
            resp_vercel.headers.get("access-control-allow-origin"),
            "https://remote-job-agent-preview-123.vercel.app"
        )

        # 3. Disallowed origin
        resp_bad = self.client.options(
            "/api/health",
            headers={
                "Origin": "https://unauthorized-attacker.example.com",
                "Access-Control-Request-Method": "GET"
            }
        )
        # Unauthorized origin must NOT receive access-control-allow-origin
        self.assertNotEqual(
            resp_bad.headers.get("access-control-allow-origin"),
            "https://unauthorized-attacker.example.com"
        )

    def test_environment_configuration_synchronization(self):
        """Confirm environment templates match all core production configuration variables."""
        env_example = (BASE_DIR / ".env.example").read_text(encoding="utf-8")
        deploy_example = (BASE_DIR / "config" / "deploy.env.example").read_text(encoding="utf-8")

        required_keys = [
            "DATABASE_URL",
            "JWT_SECRET_KEY",
            "DRY_RUN",
            "AUTO_APPLY_ENABLED",
            "MIN_MATCH_THRESHOLD",
            "HIGH_PRIORITY_THRESHOLD",
            "MIN_REMOTE_CONFIDENCE",
            "MIN_LEGITIMACY_CONFIDENCE",
            "CORS_ORIGINS"
        ]

        for k in required_keys:
            self.assertIn(k, env_example, f".env.example must document {k}")
            self.assertIn(k, deploy_example, f"config/deploy.env.example must document {k}")

    def test_private_resume_storage_directory_protection(self):
        """Confirm user storage directory is initialized and not exposed as a public static mount."""
        user_storage = settings.base_dir / "data" / "storage" / "users"
        user_storage.mkdir(parents=True, exist_ok=True)
        self.assertTrue(user_storage.exists())

        # Attempt to access user storage via static dashboard route - should return 404
        resp = self.client.get("/static-dashboard/../data/storage/users/secret.pdf")
        self.assertIn(resp.status_code, [404, 400])

    def test_deployment_guide_documentation(self):
        """Confirm deployment documentation exists and outlines architecture, costs, and backup."""
        guide_path = BASE_DIR / "docs" / "DEPLOYMENT_GUIDE.md"
        self.assertTrue(guide_path.exists(), "docs/DEPLOYMENT_GUIDE.md must exist")
        content = guide_path.read_text(encoding="utf-8")
        self.assertIn("Vercel", content)
        self.assertIn("Render", content)
        self.assertIn("host.docker.internal", content)
        self.assertIn("cost", content.lower())


if __name__ == "__main__":
    unittest.main()
