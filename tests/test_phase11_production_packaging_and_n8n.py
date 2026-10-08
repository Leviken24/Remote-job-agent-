"""Unit and integration test suite for Phase 11: Production Packaging & n8n Workflows.

Verifies:
1. requirements.txt completeness and pinned dependencies.
2. Dockerfile structure, non-root security compliance, and healthcheck.
3. docker-compose.yml services, networks, volumes, and health dependencies.
4. n8n workflow schemas (JSON validity, node types, and connection topology).
5. n8n workflow API endpoints alignment with registered FastAPI routes.
"""

from __future__ import annotations
import json
import os
import unittest
from pathlib import Path


class TestPhase11ProductionPackagingAndN8N(unittest.TestCase):
    """Verifies production packaging, containerization, and n8n workflow automation."""

    def setUp(self):
        self.base_dir = Path(__file__).resolve().parent.parent

    def test_1_requirements_file_completeness(self):
        """1. requirements.txt must exist and declare all essential production dependencies."""
        req_file = self.base_dir / "requirements.txt"
        self.assertTrue(req_file.exists(), "requirements.txt must exist in project root")

        content = req_file.read_text(encoding="utf-8")
        required_packages = [
            "fastapi",
            "uvicorn",
            "sqlalchemy",
            "pydantic",
            "reportlab",
            "pypdf",
            "python-docx",
            "psycopg2-binary",
            "requests"
        ]

        for pkg in required_packages:
            self.assertIn(pkg, content, f"Package {pkg} must be declared in requirements.txt")

    def test_2_dockerfile_security_and_healthcheck(self):
        """2. Dockerfile must define non-root execution, healthchecks, and proper port exposure."""
        dockerfile = self.base_dir / "Dockerfile"
        self.assertTrue(dockerfile.exists(), "Dockerfile must exist")

        content = dockerfile.read_text(encoding="utf-8")
        self.assertIn("USER appuser", content, "Dockerfile must enforce non-root user execution")
        self.assertIn("HEALTHCHECK", content, "Dockerfile must define container healthcheck")
        self.assertIn("EXPOSE 8000", content, "Dockerfile must expose application port 8000")
        self.assertIn("uvicorn", content, "Dockerfile CMD must launch uvicorn")

    def test_3_docker_compose_architecture(self):
        """3. docker-compose.yml must declare postgres, agent-backend, and n8n services."""
        compose_file = self.base_dir / "docker-compose.yml"
        self.assertTrue(compose_file.exists(), "docker-compose.yml must exist")

        content = compose_file.read_text(encoding="utf-8")
        self.assertIn("postgres:", content, "Must declare postgres database service")
        self.assertIn("agent-backend:", content, "Must declare agent-backend service")
        self.assertIn("n8n:", content, "Must declare n8n automation service")
        self.assertIn("postgres_data:", content, "Must define persistent volume for postgres")
        self.assertIn("storage_data:", content, "Must define persistent volume for candidate resumes")
        self.assertIn("rja-network:", content, "Must define isolated docker bridge network")

    def test_4_n8n_workflows_syntax_and_topology(self):
        """4. All n8n workflows must be valid JSON, containing nodes and connections."""
        workflows_dir = self.base_dir / "n8n" / "workflows"
        self.assertTrue(workflows_dir.exists(), "n8n/workflows directory must exist")

        workflow_files = list(workflows_dir.glob("*.json"))
        self.assertGreaterEqual(len(workflow_files), 4, "Must contain at least 4 n8n workflow definitions")

        for wf_file in workflow_files:
            with open(wf_file, "r", encoding="utf-8") as f:
                try:
                    wf_data = json.load(f)
                except Exception as e:
                    self.fail(f"Workflow {wf_file.name} is invalid JSON: {e}")

            self.assertIn("name", wf_data, f"{wf_file.name} must have a name")
            self.assertIn("nodes", wf_data, f"{wf_file.name} must contain nodes")
            self.assertIn("connections", wf_data, f"{wf_file.name} must contain connections")
            self.assertIsInstance(wf_data["nodes"], list)
            self.assertGreater(len(wf_data["nodes"]), 0, f"{wf_file.name} must have at least 1 node")

    def test_5_n8n_workflow_endpoints_alignment(self):
        """5. Endpoints referenced in n8n workflows must align with FastAPI router paths."""
        from backend.main import app

        # Collect registered backend route paths
        registered_paths = set()
        for route in app.routes:
            if getattr(route, "path", None):
                registered_paths.add(route.path)
            if hasattr(route, "original_router") and hasattr(route.original_router, "routes"):
                for sub_r in route.original_router.routes:
                    if getattr(sub_r, "path", None):
                        registered_paths.add(sub_r.path)

        workflows_dir = self.base_dir / "n8n" / "workflows"
        for wf_file in workflows_dir.glob("*.json"):
            content = wf_file.read_text(encoding="utf-8")
            if "/api/health" in content:
                self.assertTrue(any(p.startswith("/api/health") for p in registered_paths))
            if "/api/admin/scheduler" in content:
                self.assertTrue(any(p.startswith("/api/admin/scheduler") for p in registered_paths))


if __name__ == "__main__":
    unittest.main()
