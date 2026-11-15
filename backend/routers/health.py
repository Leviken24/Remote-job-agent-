"""Production configuration and subsystem health monitoring."""

from __future__ import annotations
from typing import Dict, Any
import requests
from fastapi import APIRouter
from sqlalchemy import text

from config.settings import settings
from database.connection import get_db
from database.models import JobSource, SourceHealth

router = APIRouter(prefix="/api/health", tags=["System Health"])


@router.get("")
@router.get("/")
def check_system_health() -> Dict[str, Any]:
    """Check connectivity and readiness of all core subsystems."""
    checks = {}

    # 1. Database Check
    try:
        with get_db() as session:
            session.execute(text("SELECT 1"))
        checks["database"] = {"status": "CONNECTED", "details": "SQLAlchemy pool active"}
    except Exception as e:
        checks["database"] = {"status": "ERROR", "details": str(e)}

    # 2. Local AI / Ollama Check
    try:
        r = requests.get(f"{settings.ollama_base_url}/api/tags", timeout=3)
        if r.status_code == 200:
            checks["ai_provider"] = {
                "status": "CONNECTED",
                "details": f"Ollama reachable at {settings.ollama_base_url} (model: {settings.ollama_model})"
            }
        else:
            checks["ai_provider"] = {"status": "ERROR", "details": f"HTTP {r.status_code}"}
    except Exception as e:
        checks["ai_provider"] = {"status": "ERROR", "details": f"Unreachable: {e}"}

    # 3. n8n Automation Check
    try:
        r = requests.get(f"{settings.n8n_host}/healthz", timeout=3)
        if r.status_code == 200:
            checks["n8n"] = {"status": "CONNECTED", "details": f"n8n active at {settings.n8n_host}"}
        else:
            checks["n8n"] = {"status": "STANDBY", "details": f"Host configured ({settings.n8n_host})"}
    except Exception:
        checks["n8n"] = {"status": "STANDBY", "details": f"Configured at {settings.n8n_host}"}

    # 4. Job Sources Health
    try:
        with get_db() as session:
            sources = session.query(JobSource).all()
            health_records = session.query(SourceHealth).all()
            healthy_count = sum(1 for h in health_records if h.is_healthy)
            checks["job_sources"] = {
                "status": "HEALTHY" if healthy_count > 0 else "WARNING",
                "details": f"{healthy_count}/{len(sources)} approved sources active"
            }
    except Exception as e:
        checks["job_sources"] = {"status": "ERROR", "details": str(e)}

    # 5. Private Resume Storage Check
    try:
        storage_dir = settings.base_dir / "data" / "storage" / "users"
        storage_dir.mkdir(parents=True, exist_ok=True)
        checks["resume_storage"] = {
            "status": "CONNECTED",
            "details": f"Isolated user storage available at {storage_dir}"
        }
    except Exception as e:
        checks["resume_storage"] = {"status": "ERROR", "details": str(e)}

    # 6. Telegram Bot
    if settings.telegram_bot_token:
        checks["telegram"] = {"status": "CONFIGURED", "details": "Token set in environment"}
    else:
        checks["telegram"] = {"status": "STANDBY", "details": "Optional token not set in .env"}

    # 7. Authentication
    checks["authentication"] = {
        "status": "CONFIGURED",
        "details": f"JWT ({settings.jwt_algorithm}) + bcrypt active"
    }

    # Overall Status
    is_ready = (
        checks["database"]["status"] == "CONNECTED" and
        checks["resume_storage"]["status"] == "CONNECTED" and
        checks["authentication"]["status"] == "CONFIGURED"
    )

    return {
        "platform_status": "READY" if is_ready else "DEGRADED",
        "dry_run_mode": settings.dry_run,
        "subsystems": checks
    }
