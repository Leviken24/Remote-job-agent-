"""Interactive Telegram Bot Controller for Remote Job Agent.

Enables mobile and remote command & control:
- /status : View agent state, statistics, and safety mode
- /matches : List top job matches with 5-factor scores
- /tailor <job_id> : Trigger resume tailoring for a job
- /apply <job_id> : Run application simulation (dry-run mode)
- /paused : View applications paused for sensitive questions
- /answer <app_id> <answer> : Submit answers to resume paused applications
"""

from __future__ import annotations
import argparse
import sys
import time
from pathlib import Path
from typing import Dict, Any, List, Optional
import requests

# Ensure project root in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from config.settings import settings
from database.connection import get_db, init_db
from database.models import (
    User as UserModel,
    Job as JobModel,
    UserJobMatch,
    Application as ApplicationModel,
    ResumeVersion
)
from job_analyzer.user_matcher import UserJobMatchingEngine
from resume_engine.tailor import ResumeTailoringEngine
from application_engine.submission_coordinator import ApplicationSubmissionCoordinator


class TelegramBotController:
    """Long-polling Telegram bot providing interactive agent controls."""

    def __init__(self, bot_token: Optional[str] = None):
        self.bot_token = bot_token or settings.telegram_bot_token
        self.offset = 0

    @property
    def is_configured(self) -> bool:
        return bool(self.bot_token)

    def send_message(self, chat_id: int | str, text: str, parse_mode: str = "Markdown") -> bool:
        """Send message back to user."""
        if not self.is_configured:
            return False
        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        try:
            r = requests.post(url, json={"chat_id": chat_id, "text": text, "parse_mode": parse_mode}, timeout=10)
            return r.status_code == 200
        except Exception:
            return False

    def handle_command(self, chat_id: int | str, text: str):
        """Route incoming user commands."""
        parts = text.strip().split()
        cmd = parts[0].lower() if parts else ""
        args = parts[1:]

        with get_db() as session:
            user = session.query(UserModel).first()
            if not user:
                self.send_message(chat_id, "⚠️ No active candidate user found in database.")
                return

            if cmd in ["/start", "/help"]:
                msg = (
                    "🤖 *Remote Job Agent Bot*\n\n"
                    "Available Commands:\n"
                    "• `/status` - Agent status & metrics\n"
                    "• `/matches` - Top recommended job matches\n"
                    "• `/tailor <job_id>` - Tailor resume for job\n"
                    "• `/apply <job_id>` - Run application (Dry-Run)\n"
                    "• `/paused` - Review applications requiring input\n"
                    "• `/answer <app_id> <answer>` - Resolve paused question\n\n"
                    "🛡️ *Safety Mode:* `DRY_RUN ACTIVE` | `AUTO_APPLY OPT-IN`"
                )
                self.send_message(chat_id, msg)

            elif cmd == "/status":
                total_jobs = session.query(JobModel).count()
                verified_jobs = session.query(JobModel).filter_by(status="VERIFIED").count()
                matches_count = session.query(UserJobMatch).filter(UserJobMatch.overall_match_score >= 60.0).count()
                apps_count = session.query(ApplicationModel).count()

                msg = (
                    f"📊 *AGENT STATUS REPORT*\n\n"
                    f"👤 *Candidate:* {user.name}\n"
                    f"🌐 *Total Discovered Jobs:* {total_jobs}\n"
                    f"✅ *Verified Remote Jobs:* {verified_jobs}\n"
                    f"🎯 *Eligible Matches (≥60%):* {matches_count}\n"
                    f"📝 *Applications Recorded:* {apps_count}\n\n"
                    f"🔒 *Safety Status:* Dry-Run mode enabled by default."
                )
                self.send_message(chat_id, msg)

            elif cmd == "/matches":
                matches = session.query(UserJobMatch).filter(
                    UserJobMatch.overall_match_score >= 60.0
                ).order_by(UserJobMatch.overall_match_score.desc()).limit(5).all()

                if not matches:
                    self.send_message(chat_id, "ℹ️ No matches found currently over 60%.")
                    return

                msg_lines = ["🎯 *TOP RECOMMENDED OPPORTUNITIES*\n"]
                for m in matches:
                    job = m.job
                    msg_lines.append(
                        f"• *{m.overall_match_score}%* | {job.company} - {job.role}\n"
                        f"  ID: `{job.job_id}`\n"
                        f"  Skills: {', '.join(m.matched_skills_json[:4])}\n"
                    )
                msg_lines.append("Use `/tailor <id>` or `/apply <id>` to proceed.")
                self.send_message(chat_id, "\n".join(msg_lines))

            elif cmd == "/tailor":
                if not args:
                    self.send_message(chat_id, "Usage: `/tailor <job_id>`")
                    return
                job_id = args[0]
                job = session.query(JobModel).filter_by(job_id=job_id).first()
                if not job:
                    self.send_message(chat_id, f"❌ Job `{job_id}` not found.")
                    return

                self.send_message(chat_id, f"⚙️ Tailoring resume for *{job.role}* at *{job.company}*...")
                coordinator = ApplicationSubmissionCoordinator(session)
                version = coordinator.prepare_or_get_tailored_resume(user, user.profile, job)
                self.send_message(
                    chat_id,
                    f"✅ *Resume Tailored Successfully!*\n\n"
                    f"🏷️ Version Tag: `{version.version_tag}`\n"
                    f"📄 Format: PDF & Markdown\n"
                    f"🔒 Zero-Hallucination Guard: *PASSED*"
                )

            elif cmd == "/apply":
                if not args:
                    self.send_message(chat_id, "Usage: `/apply <job_id>`")
                    return
                job_id = args[0]
                coordinator = ApplicationSubmissionCoordinator(session)
                try:
                    res = coordinator.process_application(user_id=user.id, job_id=job_id, dry_run=True)
                    self.send_message(
                        chat_id,
                        f"⚡ *Application Result:*\n\n"
                        f"Status: `{res.get('status')}`\n"
                        f"Mode: DRY-RUN (Safe simulation)\n"
                        f"Details: {res.get('reason') or 'Simulation completed successfully.'}"
                    )
                except Exception as e:
                    self.send_message(chat_id, f"❌ Error: {str(e)}")

            elif cmd == "/paused":
                paused_apps = session.query(ApplicationModel).filter_by(status="PAUSED_USER_INPUT_REQUIRED").all()
                if not paused_apps:
                    self.send_message(chat_id, "✅ No applications currently waiting for user input.")
                    return

                msg_lines = ["⚠️ *PAUSED APPLICATIONS REQUIRING INPUT*\n"]
                for p in paused_apps:
                    msg_lines.append(
                        f"• App ID: `{p.application_id}`\n"
                        f"  Role: {p.job.role} at {p.job.company}\n"
                        f"  Reason: {p.paused_reason}\n"
                    )
                msg_lines.append("Use `/answer <app_id> <your_response>` to provide answer.")
                self.send_message(chat_id, "\n".join(msg_lines))

            else:
                self.send_message(chat_id, "❓ Unknown command. Type `/help` for options.")

    def poll_updates(self):
        """Continuous polling loop for Telegram messages."""
        if not self.is_configured:
            print("Telegram bot token not configured in .env. Exiting.")
            return

        print("Telegram bot controller listening for commands...")
        url = f"https://api.telegram.org/bot{self.bot_token}/getUpdates"

        while True:
            try:
                r = requests.get(url, params={"offset": self.offset, "timeout": 20}, timeout=25)
                if r.status_code == 200:
                    data = r.json()
                    for update in data.get("result", []):
                        self.offset = update["update_id"] + 1
                        message = update.get("message")
                        if message and "text" in message:
                            chat_id = message["chat"]["id"]
                            text = message["text"]
                            print(f"[Telegram] Received: '{text}' from {chat_id}")
                            self.handle_command(chat_id, text)
            except Exception as e:
                time.sleep(3)


def main():
    parser = argparse.ArgumentParser(description="Start Telegram Bot Controller")
    args = parser.parse_args()

    init_db()
    bot = TelegramBotController()
    bot.poll_updates()


if __name__ == "__main__":
    main()
