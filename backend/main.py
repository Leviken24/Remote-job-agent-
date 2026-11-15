"""FastAPI application entrypoint for Remote Job Agent SaaS Backend."""

from __future__ import annotations
import sys
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from config.settings import settings
from database.connection import init_db
from backend.routers import auth, onboarding, jobs, matches, applications, health, admin, interviews

app = FastAPI(
    title="Remote Job Search & Application Agent API",
    description="Multi-user SaaS platform for verified remote job discovery, resume tailoring, and autonomous applications.",
    version="2.0.0"
)

# CORS configuration
allowed_origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
cors_kwargs = {
    "allow_methods": ["*"],
    "allow_headers": ["*"],
    "allow_credentials": True,
}
if "*" in allowed_origins:
    cors_kwargs["allow_origins"] = ["*"]
    cors_kwargs["allow_credentials"] = False
else:
    cors_kwargs["allow_origins"] = allowed_origins
    if settings.cors_origin_regex:
        cors_kwargs["allow_origin_regex"] = settings.cors_origin_regex

app.add_middleware(CORSMiddleware, **cors_kwargs)

# Register Subsystem Routers
app.include_router(auth.router)
app.include_router(onboarding.router)
app.include_router(jobs.router)
app.include_router(matches.router)
app.include_router(applications.router)
app.include_router(health.router)
app.include_router(admin.router)
app.include_router(interviews.router)

# Mount Dashboard SPA
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

dashboard_dir = BASE_DIR / "dashboard"
if dashboard_dir.exists():
    app.mount("/static-dashboard", StaticFiles(directory=str(dashboard_dir)), name="dashboard")

@app.get("/dashboard")
@app.get("/app")
def serve_dashboard():
    return FileResponse(str(dashboard_dir / "index.html"))


@app.on_event("startup")
def on_startup():
    """Ensure database tables and storage folders are initialized on startup."""
    init_db()


@app.get("/")
def root():
    return {
        "service": "Remote Job Search & Application Agent API",
        "status": "ONLINE",
        "version": "2.0.0",
        "dry_run_mode": settings.dry_run,
        "dashboard_url": "/dashboard",
        "docs_url": "/docs"
    }


from fastapi.responses import PlainTextResponse
from backend.telemetry import telemetry_engine


@app.get("/metrics", response_class=PlainTextResponse)
def get_prometheus_metrics():
    """Prometheus exposition metrics endpoint."""
    return PlainTextResponse(
        content=telemetry_engine.generate_metrics(),
        media_type="text/plain; version=0.0.4; charset=utf-8"
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000, reload=True)
