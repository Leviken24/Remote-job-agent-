"""Configuration loader and settings management for Remote Job Agent."""

import json
from pathlib import Path
from typing import List, Dict, Any, Optional
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore"
    )

    # Base Paths
    base_dir: Path = BASE_DIR
    data_dir: Path = BASE_DIR / "data"
    original_resumes_dir: Path = BASE_DIR / "data" / "resumes" / "original"
    tailored_resumes_dir: Path = BASE_DIR / "data" / "resumes" / "tailored"
    db_dir: Path = BASE_DIR / "data" / "db"
    logs_dir: Path = BASE_DIR / "data" / "logs"

    # Database
    database_url: str = Field(
        default=f"sqlite:///{BASE_DIR / 'data' / 'db' / 'remote_job_agent.db'}",
        alias="DATABASE_URL"
    )

    # Ollama Local LLM
    ollama_base_url: str = Field(default="http://localhost:11434", alias="OLLAMA_BASE_URL")
    ollama_model: str = Field(default="llama3.2:latest", alias="OLLAMA_MODEL")
    ollama_timeout_seconds: int = Field(default=60, alias="OLLAMA_TIMEOUT_SECONDS")

    # n8n Automation
    n8n_host: str = Field(default="http://localhost:5678", alias="N8N_HOST")
    n8n_api_key: Optional[str] = Field(default=None, alias="N8N_API_KEY")
    n8n_webhook_url: str = Field(default="http://localhost:5678/webhook", alias="N8N_WEBHOOK_URL")

    # Telegram
    telegram_bot_token: Optional[str] = Field(default=None, alias="TELEGRAM_BOT_TOKEN")
    telegram_chat_id: Optional[str] = Field(default=None, alias="TELEGRAM_CHAT_ID")
    telegram_admin_user_id: Optional[str] = Field(default=None, alias="TELEGRAM_ADMIN_USER_ID")

    # Matching & Quality Gates
    min_match_threshold: float = Field(default=60.0, alias="MIN_MATCH_THRESHOLD")
    high_priority_threshold: float = Field(default=80.0, alias="HIGH_PRIORITY_THRESHOLD")
    auto_apply_enabled: bool = Field(default=False, alias="AUTO_APPLY_ENABLED")
    min_remote_confidence: float = Field(default=0.85, alias="MIN_REMOTE_CONFIDENCE")
    min_legitimacy_confidence: float = Field(default=0.85, alias="MIN_LEGITIMACY_CONFIDENCE")

    # Authentication & Security
    jwt_secret_key: str = Field(
        default="remote-job-agent-super-secret-jwt-key-change-in-production-2026",
        alias="JWT_SECRET_KEY"
    )
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    access_token_expire_minutes: int = Field(default=1440, alias="ACCESS_TOKEN_EXPIRE_MINUTES")  # 24 hours

    # CORS & Deployment
    cors_origins: str = Field(
        default="http://localhost:3000,http://localhost:8000,http://127.0.0.1:8000,http://127.0.0.1:3000",
        alias="CORS_ORIGINS"
    )
    cors_origin_regex: Optional[str] = Field(
        default=r"^https:\/\/.*\.vercel\.app$",
        alias="CORS_ORIGIN_REGEX"
    )

    # Dry-Run & Safety
    dry_run: bool = Field(default=True, alias="DRY_RUN")

    # Browser Agent
    browser_headless: bool = Field(default=True, alias="BROWSER_HEADLESS")
    browser_slow_mo_ms: int = Field(default=500, alias="BROWSER_SLOW_MO_MS")
    browser_user_data_dir: Path = BASE_DIR / "data" / "browser_profile"

    def ensure_directories(self) -> None:
        """Create necessary data and storage directories if they do not exist."""
        for path in [
            self.data_dir,
            self.original_resumes_dir,
            self.tailored_resumes_dir,
            self.db_dir,
            self.logs_dir,
            self.browser_user_data_dir,
        ]:
            path.mkdir(parents=True, exist_ok=True)

    def load_sources_config(self) -> Dict[str, Any]:
        """Load sources allowlist and blacklist configuration."""
        sources_path = self.base_dir / "config" / "sources.json"
        if sources_path.exists():
            with open(sources_path, "r", encoding="utf-8") as f:
                return json.load(f)
        return {"policy": {}, "sources": []}


settings = Settings()
settings.ensure_directories()
