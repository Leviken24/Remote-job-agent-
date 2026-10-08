"""Prometheus Telemetry & Metrics Exposition Engine.

Generates Prometheus-compliant plaintext metrics (OpenMetrics / Prometheus v0.0.4)
tracking job discovery throughput, application conversions, safety gates,
and system health.
"""

from __future__ import annotations
import time
from typing import Dict, Any, List
from sqlalchemy.orm import Session

from config.settings import settings
from database.connection import get_db
from database.models import User, Job as JobModel, Application, SourceHealth


class TelemetryEngine:
    """Enterprise telemetry collector and Prometheus metric formatter."""

    def __init__(self):
        self._custom_counters: Dict[str, float] = {
            "dry_runs_total": 0,
            "submissions_total": 0,
            "blocked_sensitive_questions_total": 0,
        }
        self._last_scheduler_duration_seconds: float = 0.0

    def increment_counter(self, name: str, amount: float = 1.0) -> None:
        if name in self._custom_counters:
            self._custom_counters[name] += amount
        else:
            self._custom_counters[name] = amount

    def record_scheduler_duration(self, duration_seconds: float) -> None:
        self._last_scheduler_duration_seconds = max(0.0, float(duration_seconds))

    def generate_metrics(self) -> str:
        """Produce Prometheus plaintext exposition format."""
        with get_db() as session:
            total_users = session.query(User).count()
            active_users = session.query(User).filter_by(is_active=True).count()
            
            total_jobs = session.query(JobModel).filter_by(is_test_data=False).count()
            remote_jobs = session.query(JobModel).filter(
                JobModel.is_test_data == False,
                JobModel.remote_status.in_(["FULLY_REMOTE", "REMOTE_INTERNSHIP", "REMOTE_PART_TIME", "REMOTE_CONTRACT"])
            ).count()

            total_apps = session.query(Application).count()
            submitted_apps = session.query(Application).filter_by(status="SUBMITTED").count()
            dry_run_apps = session.query(Application).filter_by(status="DRY_RUN_PASSED").count()

            # Source health
            sources = session.query(SourceHealth).all()
            total_sources = len(sources)
            healthy_sources = sum(1 for s in sources if s.is_healthy)
            health_ratio = (healthy_sources / total_sources) if total_sources > 0 else 1.0

        safety_gate_active = 1 if settings.dry_run else 0
        auto_apply_active = 1 if settings.auto_apply_enabled else 0

        lines: List[str] = [
            "# HELP remote_agent_users_total Total number of registered users.",
            "# TYPE remote_agent_users_total gauge",
            f"remote_agent_users_total {total_users}",
            "",
            "# HELP remote_agent_active_users Active users configured on the platform.",
            "# TYPE remote_agent_active_users gauge",
            f"remote_agent_active_users {active_users}",
            "",
            "# HELP remote_agent_jobs_discovered_total Total canonical jobs discovered.",
            "# TYPE remote_agent_jobs_discovered_total gauge",
            f"remote_agent_jobs_discovered_total {total_jobs}",
            "",
            "# HELP remote_agent_remote_jobs_total Verified remote jobs passing the >=85% certainty threshold.",
            "# TYPE remote_agent_remote_jobs_total gauge",
            f"remote_agent_remote_jobs_total {remote_jobs}",
            "",
            "# HELP remote_agent_applications_total Total applications tracked across all states.",
            "# TYPE remote_agent_applications_total gauge",
            f"remote_agent_applications_total {total_apps}",
            "",
            "# HELP remote_agent_applications_submitted_total Live applications submitted to ATS systems.",
            "# TYPE remote_agent_applications_submitted_total counter",
            f"remote_agent_applications_submitted_total {submitted_apps}",
            "",
            "# HELP remote_agent_dry_runs_executed_total Verified dry-run application simulations executed.",
            "# TYPE remote_agent_dry_runs_executed_total counter",
            f"remote_agent_dry_runs_executed_total {dry_run_apps + int(self._custom_counters.get('dry_runs_total', 0))}",
            "",
            "# HELP remote_agent_source_health_ratio Ratio of operational job sources (0.0 to 1.0).",
            "# TYPE remote_agent_source_health_ratio gauge",
            f"remote_agent_source_health_ratio {round(health_ratio, 4)}",
            "",
            "# HELP remote_agent_safety_dry_run_mode Whether dry_run safety mode is enforced (1=True, 0=False).",
            "# TYPE remote_agent_safety_dry_run_mode gauge",
            f"remote_agent_safety_dry_run_mode {safety_gate_active}",
            "",
            "# HELP remote_agent_auto_apply_enabled Whether autonomous submission without human gate is enabled.",
            "# TYPE remote_agent_auto_apply_enabled gauge",
            f"remote_agent_auto_apply_enabled {auto_apply_active}",
            "",
            "# HELP remote_agent_scheduler_last_duration_seconds Duration of last autonomous worker cycle in seconds.",
            "# TYPE remote_agent_scheduler_last_duration_seconds gauge",
            f"remote_agent_scheduler_last_duration_seconds {round(self._last_scheduler_duration_seconds, 4)}",
            ""
        ]

        return "\n".join(lines)


telemetry_engine = TelemetryEngine()
