"""Headless Browser Session and Context Management.

Manages persistent browser profiles, anti-bot evasion parameters,
isolated download folders, and session lifecycle.
"""

from __future__ import annotations
import os
import sys
import json
from pathlib import Path
from typing import Dict, Any, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from config.settings import settings


class BrowserSessionManager:
    """Configures and manages headless browser sessions with stealth evasion settings."""

    DEFAULT_USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )

    def __init__(self, session_dir: Optional[Path] = None):
        self.session_dir = session_dir or (BASE_DIR / "data" / "browser")
        self.screenshots_dir = BASE_DIR / "data" / "storage" / "screenshots"
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self.screenshots_dir.mkdir(parents=True, exist_ok=True)

    def get_context_options(self, user_id: Optional[str] = None) -> Dict[str, Any]:
        """Generate browser launch and context configuration with stealth parameters."""
        user_storage = self.session_dir / (f"user_{user_id}" if user_id else "default")
        user_storage.mkdir(parents=True, exist_ok=True)

        return {
            "viewport": {"width": 1280, "height": 800},
            "user_agent": self.DEFAULT_USER_AGENT,
            "locale": "en-US",
            "timezone_id": "America/New_York",
            "geolocation": {"longitude": -74.006, "latitude": 40.7128},
            "permissions": ["geolocation"],
            "ignore_https_errors": True,
            "storage_state_path": str(user_storage / "storage_state.json"),
            "downloads_path": str(user_storage / "downloads")
        }

    def cleanup_old_sessions(self, max_age_days: int = 7) -> int:
        """Remove stale session caches and temporary screenshots."""
        cleaned_count = 0
        if not self.screenshots_dir.exists():
            return 0

        for item in self.screenshots_dir.glob("*.png"):
            try:
                item.unlink()
                cleaned_count += 1
            except Exception:
                pass
        return cleaned_count
