"""Autonomous Scheduler Daemon & Multi-Worker Pipeline Engine.

Executes continuous, unattended background cycles:
1. Scheduled cron / periodic timer execution (default every 30-60 min).
2. Concurrency-safe execution lock preventing race conditions or duplicate runs.
3. Multi-worker pool for parallel job verification and ATS payload preparation.
4. Rate limiting and exponential backoff on transient network faults.
5. Periodic system heartbeat dispatch to database telemetry and Telegram.
6. Graceful shutdown handler preserving database state.
"""

from __future__ import annotations
import os
import sys
import time
import threading
import logging
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Optional, List, Callable
from concurrent.futures import ThreadPoolExecutor

# Ensure project root in sys.path
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from database.connection import get_db, init_db
from database.models import SystemEvent, User
from agent.pipeline_orchestrator import AutonomousPipelineOrchestrator
from backend.telegram_notifier import TelegramNotifier

logger = logging.getLogger("remote_job_agent.scheduler")


class SchedulerState:
    STOPPED = "STOPPED"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    EXECUTING = "EXECUTING"


class AutonomousSchedulerDaemon:
    """Manages unattended background cycles and multi-worker task execution."""

    def __init__(
        self,
        interval_seconds: int = 1800,  # Default: 30 minutes
        discovery_limit: int = 15,
        max_workers: int = 4,
        check_network: bool = True
    ):
        self.interval_seconds = interval_seconds
        self.discovery_limit = discovery_limit
        self.max_workers = max_workers
        self.check_network = check_network

        self.state = SchedulerState.STOPPED
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

        # Telemetry & Metrics
        self.cycles_completed = 0
        self.cycles_failed = 0
        self.consecutive_failures = 0
        self.last_run_time: Optional[datetime] = None
        self.next_run_time: Optional[datetime] = None
        self.last_error: Optional[str] = None
        self.last_cycle_summary: Dict[str, Any] = {}

        # Worker thread pool for concurrent tasks
        self.worker_pool = ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix="RJAWorker")
        self.orchestrator = AutonomousPipelineOrchestrator(check_network=self.check_network)
        self.telegram = TelegramNotifier()

    def start(self, user_id: Optional[str] = None) -> bool:
        """Start the background scheduler daemon."""
        with self._lock:
            if self.state in [SchedulerState.RUNNING, SchedulerState.EXECUTING]:
                return False

            self.state = SchedulerState.RUNNING
            self._stop_event.clear()
            self.next_run_time = datetime.now(timezone.utc) + timedelta(seconds=self.interval_seconds)

            self._thread = threading.Thread(
                target=self._run_loop,
                args=(user_id,),
                name="RJASchedulerDaemon",
                daemon=True
            )
            self._thread.start()

            self._record_system_event(
                event_type="SCHEDULER_STARTED",
                description=f"Autonomous Scheduler started with interval of {self.interval_seconds}s.",
                user_id=user_id
            )
            return True

    def stop(self) -> bool:
        """Gracefully stop the background scheduler daemon."""
        with self._lock:
            if self.state == SchedulerState.STOPPED:
                return False

            self.state = SchedulerState.STOPPED
            self._stop_event.set()
            self.next_run_time = None

            self._record_system_event(
                event_type="SCHEDULER_STOPPED",
                description="Autonomous Scheduler daemon stopped."
            )
            return True

    def pause(self) -> bool:
        """Temporarily pause scheduled execution."""
        with self._lock:
            if self.state != SchedulerState.RUNNING:
                return False
            self.state = SchedulerState.PAUSED
            return True

    def resume(self) -> bool:
        """Resume paused schedule."""
        with self._lock:
            if self.state != SchedulerState.PAUSED:
                return False
            self.state = SchedulerState.RUNNING
            self.next_run_time = datetime.now(timezone.utc) + timedelta(seconds=self.interval_seconds)
            return True

    def execute_ad_hoc_cycle(self, user_id: Optional[str] = None) -> Dict[str, Any]:
        """Trigger an immediate ad-hoc autonomous cycle in the worker pool."""
        future = self.worker_pool.submit(self._execute_single_cycle, user_id)
        return future.result(timeout=120)

    def _run_loop(self, user_id: Optional[str] = None):
        """Internal daemon loop sleeping in short intervals to support instant cancellation."""
        while not self._stop_event.is_set():
            if self.state == SchedulerState.RUNNING:
                now = datetime.now(timezone.utc)
                if self.next_run_time and now >= self.next_run_time:
                    try:
                        self._execute_single_cycle(user_id=user_id)
                        self.consecutive_failures = 0
                    except Exception as e:
                        self.consecutive_failures += 1
                        logger.error(f"Scheduler cycle encountered error: {e}")
                    finally:
                        # Compute next run with exponential backoff on consecutive failures
                        backoff = min(self.interval_seconds * (2 ** min(self.consecutive_failures, 4)), 14400)
                        self.next_run_time = datetime.now(timezone.utc) + timedelta(seconds=backoff)

            # Check every second for clean stop / pause responsiveness
            self._stop_event.wait(timeout=1.0)

    def _execute_single_cycle(self, user_id: Optional[str] = None) -> Dict[str, Any]:
        """Execute a single pipeline cycle with strict lock to avoid concurrent overlapping runs."""
        # Non-blocking lock check to ensure no overlapping cycles
        acquired = self._lock.acquire(blocking=False)
        if not acquired:
            logger.warning("Cycle skipped: Another autonomous cycle is already in progress.")
            return {"status": "SKIPPED_CYCLE_IN_PROGRESS"}

        prior_state = self.state
        self.state = SchedulerState.EXECUTING
        cycle_start = datetime.now(timezone.utc)

        try:
            summary = self.orchestrator.run_cycle(
                user_id=user_id,
                discovery_limit=self.discovery_limit,
                execute_dry_run=True
            )

            self.cycles_completed += 1
            self.last_run_time = cycle_start
            self.last_error = None
            self.last_cycle_summary = summary

            # Heartbeat telemetry
            self._record_heartbeat(summary, user_id=user_id)

            return {
                "status": "COMPLETED",
                "summary": summary,
                "timestamp": cycle_start.isoformat()
            }

        except Exception as e:
            self.cycles_failed += 1
            self.last_error = str(e)
            self._record_system_event(
                event_type="CYCLE_FAILED",
                description=f"Autonomous cycle failed: {str(e)}",
                user_id=user_id
            )
            raise e

        finally:
            self.state = prior_state if prior_state != SchedulerState.EXECUTING else SchedulerState.RUNNING
            self._lock.release()

    def _record_heartbeat(self, summary: Dict[str, Any], user_id: Optional[str] = None):
        """Record periodic heartbeat event and notify Telegram if enabled."""
        desc = (
            f"Heartbeat: Cycle #{self.cycles_completed} completed. "
            f"Discovered: {summary.get('discovered_jobs', 0)}, "
            f"Eligible: {summary.get('auto_apply_eligible', 0)}, "
            f"Dry-Runs: {summary.get('dry_run_applications', 0)}."
        )

        self._record_system_event(
            event_type="HEARTBEAT",
            description=desc,
            user_id=user_id
        )

        # Telegram heartbeat dispatch
        try:
            self.telegram.send_notification(f"⚡ *Autonomous Scheduler Heartbeat*\n\n{desc}")
        except Exception:
            pass

    def _record_system_event(self, event_type: str, description: str, user_id: Optional[str] = None):
        """Save telemetry event into database."""
        try:
            with get_db() as session:
                target_user_id = user_id
                if not target_user_id:
                    user = session.query(User).first()
                    target_user_id = user.id if user else None

                event = SystemEvent(
                    user_id=target_user_id,
                    event_type=event_type,
                    description=description
                )
                session.add(event)
                session.commit()
        except Exception as e:
            logger.debug(f"Could not record system event: {e}")

    def get_status(self) -> Dict[str, Any]:
        """Return comprehensive scheduler status and metrics."""
        return {
            "state": self.state,
            "interval_seconds": self.interval_seconds,
            "discovery_limit": self.discovery_limit,
            "max_workers": self.max_workers,
            "cycles_completed": self.cycles_completed,
            "cycles_failed": self.cycles_failed,
            "last_run_time": self.last_run_time.isoformat() if self.last_run_time else None,
            "next_run_time": self.next_run_time.isoformat() if self.next_run_time else None,
            "last_error": self.last_error,
            "last_cycle_summary": self.last_cycle_summary
        }


# Global Daemon Singleton
scheduler_daemon = AutonomousSchedulerDaemon()
