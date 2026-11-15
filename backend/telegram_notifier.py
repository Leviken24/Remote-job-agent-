"""Telegram notification and control dispatch service.

Provides real-time notifications for:
- High-priority job matches (>80%)
- Applications paused due to sensitive questions or CAPTCHAs
- Application submission confirmations

Gracefully handles environments where Telegram credentials are not yet configured.
"""

from __future__ import annotations
import requests
from typing import Dict, Any, Optional
from config.settings import settings


class TelegramNotifier:
    """Dispatches notifications and alerts via Telegram Bot API."""

    def __init__(
        self,
        bot_token: Optional[str] = None,
        chat_id: Optional[str] = None
    ):
        self.bot_token = bot_token or settings.telegram_bot_token
        self.chat_id = chat_id or settings.telegram_chat_id

    @property
    def is_configured(self) -> bool:
        return bool(self.bot_token and self.chat_id)

    def is_configured_for(self, chat_id: Optional[str] = None) -> bool:
        """Check if bot token and target chat ID are available."""
        return bool(self.bot_token and (chat_id or self.chat_id))

    def send_message(
        self,
        text: str,
        parse_mode: str = "Markdown",
        chat_id: Optional[str] = None
    ) -> bool:
        """Send a formatted text message to the configured or designated Telegram chat."""
        target_chat = chat_id or self.chat_id
        if not self.bot_token or not target_chat:
            return False

        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        payload = {
            "chat_id": target_chat,
            "text": text,
            "parse_mode": parse_mode
        }

        try:
            r = requests.post(url, json=payload, timeout=8)
            return r.status_code == 200
        except Exception:
            return False

    def notify_high_priority_match(
        self,
        role: str,
        company: str,
        score: float,
        job_url: str,
        matched_skills: list[str],
        chat_id: Optional[str] = None
    ) -> bool:
        """Alert candidate of an exceptional job match."""
        skills_str = ", ".join(matched_skills[:5]) if matched_skills else "Strong overall profile fit"
        msg = (
            f"🎯 *HIGH-PRIORITY JOB MATCH ({score}%)*\n\n"
            f"🏢 *Company:* {company}\n"
            f"💼 *Role:* {role}\n"
            f"✨ *Key Skills:* {skills_str}\n"
            f"🔗 [View Job Posting]({job_url})\n\n"
            f"Review this match in your dashboard or CLI."
        )
        return self.send_message(msg, chat_id=chat_id)

    def notify_application_paused(
        self,
        role: str,
        company: str,
        reason: str,
        application_id: str,
        chat_id: Optional[str] = None
    ) -> bool:
        """Alert candidate that application requires human decision."""
        msg = (
            f"⚠️ *APPLICATION PAUSED — ACTION REQUIRED*\n\n"
            f"🏢 *Company:* {company}\n"
            f"💼 *Role:* {role}\n"
            f"🛑 *Reason:* {reason}\n"
            f"🆔 *App ID:* `{application_id}`\n\n"
            f"Please review the question in your portal to approve the response."
        )
        return self.send_message(msg, chat_id=chat_id)

    def notify_submission_success(
        self,
        role: str,
        company: str,
        confirmation: str,
        is_dry_run: bool = False,
        chat_id: Optional[str] = None
    ) -> bool:
        """Notify candidate of completed submission or dry-run."""
        mode_str = "DRY-RUN SIMULATION COMPLETED" if is_dry_run else "LIVE APPLICATION SUBMITTED"
        msg = (
            f"🚀 *{mode_str}*\n\n"
            f"🏢 *Company:* {company}\n"
            f"💼 *Role:* {role}\n"
            f"📝 *Confirmation:* `{confirmation}`\n\n"
            f"Recorded in your application audit log."
        )
        return self.send_message(msg, chat_id=chat_id)
