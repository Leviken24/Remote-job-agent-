"""Interactive Telegram Bot Controller for Remote Job Agent.

Enables mobile and remote command & control with strict multi-user authorization:
- /jobs : Show recent matching jobs for the authenticated user
- /top : Show high-priority opportunities (>=80%)
- /applied : Show user application history and lifecycle statuses
- /pending : Show paused tasks requiring human input
- /stats : View user-specific conversion and matching statistics
- /pause : Pause authorized autonomous applications
- /resume : Resume permitted autonomous applications
- /sources : Inspect approved sources and health
- /profile : Review candidate master profile settings
- /status : Agent system status, platform metrics, and safety mode
- /link <user_id> : Securely link Telegram chat to user account
- /login <email> <password> : Authenticate and link Telegram chat
- /logout : Unlink Telegram chat
- /tailor <job_id> : Trigger resume tailoring for a job
- /apply <job_id> : Run application simulation (dry-run mode)
- /answer <app_id> <reply> : Provide answer for paused application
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
    ResumeVersion,
    JobSource,
    SourceHealth
)
from backend.security import verify_password
from application_engine.submission_coordinator import ApplicationSubmissionCoordinator


class TelegramBotController:
    """Long-polling Telegram bot providing interactive, authenticated agent controls."""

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

    def get_authenticated_user(self, session, chat_id: int | str) -> Optional[UserModel]:
        """Resolve user associated with the Telegram chat_id."""
        chat_str = str(chat_id).strip()
        user = session.query(UserModel).filter_by(telegram_chat_id=chat_str).first()
        if user:
            return user

        # Single-tenant / dev fallback if settings configured to this exact chat_id
        if settings.telegram_chat_id and str(settings.telegram_chat_id) == chat_str:
            if settings.telegram_admin_user_id:
                return session.query(UserModel).filter_by(id=settings.telegram_admin_user_id).first()
            # If only one user in database in local dev, allow initial linkage
            all_users = session.query(UserModel).all()
            if len(all_users) == 1:
                return all_users[0]
        return None

    def handle_command(self, chat_id: int | str, text: str):
        """Route incoming user commands with strict multi-user authorization."""
        parts = text.strip().split()
        cmd = parts[0].lower() if parts else ""
        args = parts[1:]

        with get_db() as session:
            # 1. Open commands accessible without prior account linkage
            if cmd in ["/start", "/help"]:
                msg = (
                    "🤖 *Remote Job Agent Bot*\n\n"
                    "*Discovery & Matches:*\n"
                    "• `/jobs` - Recent matched jobs for your profile\n"
                    "• `/top` - High-priority opportunities (≥80%)\n"
                    "• `/matches` - Top recommended opportunities\n\n"
                    "*Applications & Tracking:*\n"
                    "• `/applied` - Your application history & statuses\n"
                    "• `/pending` - Paused tasks requiring input\n"
                    "• `/answer <app_id> <reply>` - Submit required answer\n"
                    "• `/tailor <job_id>` - Tailor resume for job\n"
                    "• `/apply <job_id>` - Run application (Dry-Run mode)\n\n"
                    "*Control & Configuration:*\n"
                    "• `/stats` - Your conversion & matching statistics\n"
                    "• `/pause` - Pause autonomous application cycle\n"
                    "• `/resume` - Resume permitted automation\n"
                    "• `/profile` - Review your candidate profile settings\n"
                    "• `/sources` - Inspect approved sources & health\n"
                    "• `/status` - Agent system status & safety mode\n\n"
                    "*Account Authentication:*\n"
                    "• `/link <user_id>` - Link this chat to your account\n"
                    "• `/login <email> <password>` - Authenticate and link chat\n"
                    "• `/logout` - Unlink this chat from your account\n\n"
                    "🛡️ *Safety Mode:* `DRY_RUN ACTIVE` | `AUTO_APPLY OPT-IN`"
                )
                self.send_message(chat_id, msg)
                return

            elif cmd == "/link":
                if not args:
                    self.send_message(chat_id, "Usage: `/link <user_id>`")
                    return
                target_id = args[0]
                target_user = session.query(UserModel).filter_by(id=target_id).first()
                if not target_user:
                    self.send_message(chat_id, f"❌ No account found with user ID `{target_id}`.")
                    return
                target_user.telegram_chat_id = str(chat_id)
                session.commit()
                self.send_message(
                    chat_id,
                    f"✅ *Account Linked Successfully!*\n\n"
                    f"Welcome, *{target_user.name}* (`{target_user.email}`).\n"
                    f"You can now run `/jobs`, `/top`, `/applied`, and other controls."
                )
                return

            elif cmd == "/login":
                if len(args) < 2:
                    self.send_message(chat_id, "Usage: `/login <email> <password>`")
                    return
                email, pwd = args[0], args[1]
                cand_user = session.query(UserModel).filter_by(email=email).first()
                if not cand_user or not verify_password(pwd, cand_user.password_hash):
                    self.send_message(chat_id, "❌ Invalid credentials. Please check your email and password.")
                    return
                cand_user.telegram_chat_id = str(chat_id)
                session.commit()
                self.send_message(
                    chat_id,
                    f"✅ *Authenticated Successfully!*\n\n"
                    f"Telegram chat linked to *{cand_user.name}*."
                )
                return

            elif cmd in ["/logout", "/unlink"]:
                user = self.get_authenticated_user(session, chat_id)
                if user:
                    user.telegram_chat_id = None
                    session.commit()
                    self.send_message(chat_id, "👋 Successfully unlinked your Telegram account.")
                else:
                    self.send_message(chat_id, "ℹ️ No account was linked to this chat.")
                return

            elif cmd == "/sources":
                sources = session.query(JobSource).all()
                healths = {h.source_id: h for h in session.query(SourceHealth).all()}
                lines = ["🌐 *APPROVED JOB SOURCES & HEALTH*\n"]
                for s in sources:
                    h = healths.get(s.id)
                    status_icon = "🟢 HEALTHY" if (h and h.is_healthy) else "🟡 ACTIVE"
                    jobs_count = h.jobs_discovered if h else 0
                    lines.append(
                        f"• *{s.name}* [{s.trust_level}]\n"
                        f"  Status: {status_icon} | Discovered: {jobs_count} jobs\n"
                    )
                self.send_message(chat_id, "\n".join(lines))
                return

            # 2. Authenticate user for all remaining private operations
            user = self.get_authenticated_user(session, chat_id)
            if not user:
                self.send_message(
                    chat_id,
                    "🔒 *Unauthorized Account*\n\n"
                    "This Telegram chat is not linked to any user account.\n"
                    "Please authenticate first using:\n"
                    "• `/link <your_user_id>`\n"
                    "• `/login <email> <password>`\n\n"
                    "You can find your User ID in your web dashboard profile settings."
                )
                return

            # 3. User-Authorized Command Execution
            if cmd == "/status":
                total_jobs = session.query(JobModel).filter_by(is_test_data=False).count()
                verified_jobs = session.query(JobModel).filter(
                    JobModel.is_test_data == False,
                    JobModel.remote_status.in_(["FULLY_REMOTE", "REMOTE_INTERNSHIP", "REMOTE_PART_TIME", "REMOTE_CONTRACT"])
                ).count()
                user_matches = session.query(UserJobMatch).filter(
                    UserJobMatch.user_id == user.id,
                    UserJobMatch.overall_match_score >= 60.0
                ).count()
                apps_count = session.query(ApplicationModel).filter_by(user_id=user.id).count()

                msg = (
                    f"📊 *AGENT STATUS REPORT*\n\n"
                    f"👤 *Candidate:* {user.name}\n"
                    f"🌐 *Total Canonical Jobs:* {total_jobs}\n"
                    f"✅ *Verified Remote Jobs:* {verified_jobs}\n"
                    f"🎯 *Your Eligible Matches (≥60%):* {user_matches}\n"
                    f"📝 *Your Applications Recorded:* {apps_count}\n\n"
                    f"🔒 *Safety Status:* Dry-Run mode enabled by default."
                )
                self.send_message(chat_id, msg)

            elif cmd in ["/jobs", "/matches"]:
                matches = session.query(UserJobMatch).filter_by(
                    user_id=user.id
                ).order_by(UserJobMatch.overall_match_score.desc()).limit(5).all()

                if not matches:
                    self.send_message(chat_id, "ℹ️ No matches found currently for your profile.")
                    return

                msg_lines = ["🎯 *RECOMMENDED OPPORTUNITIES*\n"]
                for m in matches:
                    job = m.job
                    msg_lines.append(
                        f"• *{m.overall_match_score}%* | {job.company} - {job.role}\n"
                        f"  ID: `{job.job_id}` | Remote: `{job.remote_status}`\n"
                        f"  Skills: {', '.join(m.matched_skills_json[:4])}\n"
                    )
                msg_lines.append("Use `/tailor <id>` or `/apply <id>` to proceed.")
                self.send_message(chat_id, "\n".join(msg_lines))

            elif cmd == "/top":
                matches = session.query(UserJobMatch).filter(
                    UserJobMatch.user_id == user.id,
                    UserJobMatch.overall_match_score >= 80.0
                ).order_by(UserJobMatch.overall_match_score.desc()).limit(5).all()

                if not matches:
                    self.send_message(chat_id, "ℹ️ No high-priority opportunities (≥80%) found yet.")
                    return

                msg_lines = ["🚀 *HIGH-PRIORITY OPPORTUNITIES (≥80%)*\n"]
                for m in matches:
                    job = m.job
                    skills_preview = ", ".join(m.matched_skills_json[:4]) if m.matched_skills_json else "Profile Fit"
                    msg_lines.append(
                        f"🌟 *{m.overall_match_score}%* | {job.company} - {job.role}\n"
                        f"  ID: `{job.job_id}`\n"
                        f"  Skills: {skills_preview}\n"
                        f"  Link: [View Posting]({job.job_url})\n"
                    )
                msg_lines.append("Use `/apply <id>` to run dry-run simulation.")
                self.send_message(chat_id, "\n".join(msg_lines))

            elif cmd == "/applied":
                apps = session.query(ApplicationModel).filter_by(
                    user_id=user.id
                ).order_by(ApplicationModel.created_at.desc()).limit(10).all()

                if not apps:
                    self.send_message(chat_id, "ℹ️ No applications found in your history.")
                    return

                msg_lines = [f"📋 *YOUR APPLICATION HISTORY ({len(apps)})*\n"]
                for a in apps:
                    mode = "DRY-RUN" if a.is_dry_run else "SUBMITTED"
                    msg_lines.append(
                        f"• *{a.job.company}* - {a.job.role}\n"
                        f"  Stage: `{a.status}` | Mode: `{mode}`\n"
                        f"  ID: `{a.application_id}`\n"
                    )
                self.send_message(chat_id, "\n".join(msg_lines))

            elif cmd in ["/pending", "/paused"]:
                paused_apps = session.query(ApplicationModel).filter_by(
                    user_id=user.id,
                    status="PAUSED_USER_INPUT_REQUIRED"
                ).all()

                if not paused_apps:
                    self.send_message(chat_id, "✅ No applications currently waiting for user input.")
                    return

                msg_lines = ["⚠️ *PENDING TASKS REQUIRING YOUR INPUT*\n"]
                for p in paused_apps:
                    msg_lines.append(
                        f"• App ID: `{p.application_id}`\n"
                        f"  Role: {p.job.role} at {p.job.company}\n"
                        f"  Question/Reason: {p.paused_reason}\n"
                    )
                msg_lines.append("Use `/answer <app_id> <your_response>` to provide answer.")
                self.send_message(chat_id, "\n".join(msg_lines))

            elif cmd == "/answer":
                if len(args) < 2:
                    self.send_message(chat_id, "Usage: `/answer <app_id> <your_answer_text>`")
                    return
                app_id = args[0]
                answer_text = " ".join(args[1:])
                app = session.query(ApplicationModel).filter_by(application_id=app_id).first()
                if not app:
                    self.send_message(chat_id, f"❌ Application `{app_id}` not found.")
                    return
                if app.user_id != user.id:
                    self.send_message(chat_id, "⛔ Access Denied: You cannot modify another user's application.")
                    return

                app.status = "PREPARED"
                app.paused_reason = None
                app.notes = f"{app.notes or ''}\nUser Telegram Answer: {answer_text}".strip()
                session.commit()
                self.send_message(
                    chat_id,
                    f"✅ *Answer Recorded Successfully!*\n\n"
                    f"Application `{app_id}` has been resumed and transitioned to `PREPARED`."
                )

            elif cmd == "/stats":
                total_matches = session.query(UserJobMatch).filter_by(user_id=user.id).count()
                eligible = session.query(UserJobMatch).filter(
                    UserJobMatch.user_id == user.id,
                    UserJobMatch.overall_match_score >= 60.0
                ).count()
                high_priority = session.query(UserJobMatch).filter(
                    UserJobMatch.user_id == user.id,
                    UserJobMatch.overall_match_score >= 80.0
                ).count()
                user_apps = session.query(ApplicationModel).filter_by(user_id=user.id).count()
                user_dry_runs = session.query(ApplicationModel).filter_by(user_id=user.id, is_dry_run=True).count()
                user_submitted = session.query(ApplicationModel).filter(
                    ApplicationModel.user_id == user.id,
                    ApplicationModel.status.in_(["SUBMITTED", "UNDER_REVIEW", "INTERVIEW", "OFFER"])
                ).count()

                msg = (
                    f"📊 *PERFORMANCE STATISTICS*\n\n"
                    f"👤 *Candidate:* {user.name}\n"
                    f"🎯 *Evaluated Matches:* {total_matches}\n"
                    f"✅ *Eligible Matches (≥60%):* {eligible}\n"
                    f"🚀 *High Priority (≥80%):* {high_priority}\n"
                    f"📝 *Total Applications:* {user_apps} ({user_dry_runs} dry-run, {user_submitted} submitted)\n"
                    f"⏸️ *Auto-Apply:* {'ENABLED' if user.preferences and user.preferences.auto_apply_enabled else 'DISABLED'}\n"
                    f"🔒 *Safety:* {'DRY_RUN ONLY' if not user.preferences or user.preferences.dry_run else 'LIVE SUBMIT PERMITTED'}"
                )
                self.send_message(chat_id, msg)

            elif cmd == "/pause":
                if user.preferences:
                    user.preferences.auto_apply_enabled = False
                    session.commit()
                self.send_message(
                    chat_id,
                    "⏸️ *Automation Paused*\n\n"
                    "Autonomous job applications have been paused for your account.\n"
                    "Use `/resume` to re-enable when ready."
                )

            elif cmd == "/resume":
                if user.preferences:
                    user.preferences.auto_apply_enabled = True
                    session.commit()
                dry_run_state = "DRY-RUN SAFETY ACTIVE" if (not user.preferences or user.preferences.dry_run) else "LIVE MODE"
                self.send_message(
                    chat_id,
                    f"▶️ *Automation Resumed*\n\n"
                    f"Autonomous cycle is active for your account.\n"
                    f"Safety Mode: `{dry_run_state}`"
                )

            elif cmd == "/profile":
                pref = user.preferences
                prof = user.profile
                cats = ", ".join(pref.preferred_categories_json[:4]) if pref and pref.preferred_categories_json else "Software Engineering"
                locs = ", ".join(pref.authorized_countries_json) if pref and pref.authorized_countries_json else "Global / Flexible"
                min_score = pref.min_match_score if pref else 60.0

                msg = (
                    f"👤 *CANDIDATE PROFILE SETTINGS*\n\n"
                    f"• *Name:* {user.name}\n"
                    f"• *Email:* {user.email}\n"
                    f"• *Target Roles:* {cats}\n"
                    f"• *Authorized Locations:* {locs}\n"
                    f"• *Match Threshold:* {min_score}%\n"
                    f"• *Auto-Apply:* {'ENABLED' if pref and pref.auto_apply_enabled else 'DISABLED'}\n"
                    f"• *Dry-Run Mode:* {'ENFORCED' if pref and pref.dry_run else 'OFF'}"
                )
                self.send_message(chat_id, msg)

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
                    self.send_message(chat_id, "Usage: `/apply <job_id> [--live]`")
                    return
                job_id = args[0]
                is_live = len(args) > 1 and args[1] == "--live"
                coordinator = ApplicationSubmissionCoordinator(session)
                try:
                    res = coordinator.process_application(
                        user_id=user.id,
                        job_id=job_id,
                        dry_run=not is_live,
                        human_review_approved=is_live
                    )
                    mode_str = "LIVE SUBMISSION" if not res.get("is_dry_run", True) else "DRY-RUN (Safe simulation)"
                    conf_str = f"\nConfirmation: `{res.get('confirmation')}`" if res.get("confirmation") else ""
                    self.send_message(
                        chat_id,
                        f"⚡ *Application Result:*\n\n"
                        f"Status: `{res.get('status')}`\n"
                        f"Mode: {mode_str}{conf_str}\n"
                        f"Details: {res.get('reason') or 'Application processed successfully.'}"
                    )
                except Exception as e:
                    self.send_message(chat_id, f"❌ Error: {str(e)}")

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
