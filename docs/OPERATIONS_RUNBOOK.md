# Remote Job Agent: Production Operations & Runbook

This runbook serves as the definitive administrative and operational guide for maintaining, monitoring, deploying, and troubleshooting the **Remote Job Search & Application Agent**.

---

## 🏛️ System Architecture Overview

```mermaid
flowchart TD
    subgraph Sourcing ["Approved Sourcing Layer"]
        YC["Y Combinator Work at a Startup"]
        DC["Verified Direct Company Portals"]
    end

    subgraph Verification ["Deterministic Gateways"]
        DNS["Domain & DNS Legitimacy"]
        RHG["Remote Hard-Gate (>=85%)"]
    end

    subgraph Processing ["Application & Tailoring Core"]
        MP["Candidate Master Profile"]
        ZH["Zero-Hallucination Tailor Engine"]
        RL["ReportLab Vector PDF + SHA-256"]
    end

    subgraph SafetyGates ["Safety & Interception Gates"]
        SQ["Sensitive Questions (Visa/Salary)"]
        CAP["Anti-Bot / CAPTCHA Halts"]
        DR["Mandatory Dry-Run Enforcer"]
    end

    subgraph Dispatch ["Execution & Notification"]
        ATS["ATS Form Fillers (Greenhouse/Lever/Ashby)"]
        TG["Telegram Bot & Human Approvals"]
        DASH["FastAPI REST & Kanban Dashboard"]
    end

    YC --> DNS
    DC --> DNS
    DNS --> RHG
    RHG --> MP
    MP --> ZH
    ZH --> RL
    RL --> SafetyGates
    SafetyGates --> ATS
    SafetyGates --> TG
    ATS --> DASH
```

---

## 🧰 Operator CLI Reference (`remote_agent_cli.py`)

The unified CLI provides operators with single-command controls for every subsystem:

```bash
# Display live system health, candidates, job counts, scheduler state, and backups
python remote_agent_cli.py status

# Run an ad-hoc autonomous cycle with limits
python remote_agent_cli.py cycle --limit 10

# Manage the autonomous background scheduler daemon
python remote_agent_cli.py scheduler status
python remote_agent_cli.py scheduler start
python remote_agent_cli.py scheduler stop
python remote_agent_cli.py scheduler trigger

# Create and verify cryptographic backups
python remote_agent_cli.py backup
python remote_agent_cli.py backup --list
python remote_agent_cli.py verify-backup data/backups/backup_YYYYMMDD_HHMMSS.zip

# Disaster recovery restore (creates safety pre-backup by default)
python remote_agent_cli.py restore data/backups/backup_YYYYMMDD_HHMMSS.zip

# Execute 19-point deterministic system verification
python remote_agent_cli.py audit

# Generate and export hiring funnel conversion analytics
python remote_agent_cli.py analytics
python remote_agent_cli.py analytics --export json --output data/funnel.json
python remote_agent_cli.py analytics --export csv --output data/funnel.csv
```

---

## 🛡️ Disaster Recovery & Backup Protocol

### Creating Backups
1. Backups snapshot the database (SQLite or PostgreSQL dump), the Candidate Master Profile (`data/master_profile.json`), and all original and tailored resumes (`data/resumes/`).
2. An internal `manifest.json` documents every file with its precise byte size and cryptographic SHA-256 checksum.
3. The resulting `.zip` archive is saved to `data/backups/` and its overall SHA-256 hash is logged.

### Restoring from Backup
```bash
python remote_agent_cli.py restore data/backups/backup_YYYYMMDD_HHMMSS.zip
```
- The restore process automatically:
  1. Validates the integrity of every archived file against `manifest.json`.
  2. Generates a pre-restoration safety snapshot (`pre_restore_safety_checkpoint.zip`) to protect current state.
  3. Safely extracts database and storage assets into position.

---

## 🐳 Docker Production Deployment

### 1. Environment Preparation
```bash
cp config/deploy.env.example .env
# Edit .env with your PRODUCTION secrets:
# - SECRET_KEY (use: openssl rand -hex 32)
# - POSTGRES_PASSWORD
# - TELEGRAM_BOT_TOKEN & TELEGRAM_CHAT_ID
```

### 2. Multi-Service Container Launch
```bash
docker compose up -d --build
```
This boots:
* **PostgreSQL Database** on `5432` with automatic schema provisioning.
* **FastAPI Backend Agent** on `8000` with container healthchecks.
* **n8n Workflow Engine** on `5678` with persistent workflows.

### 3. Verification & Log Inspection
```bash
# Check container status
docker compose ps

# View backend application logs
docker compose logs -f agent-backend

# Check health endpoint
curl http://localhost:8000/api/health
```

---

## 🛑 Handling Safety Gate Halts (`PAUSED_USER_INPUT_REQUIRED`)

When an ATS form asks questions regarding:
- Visa Sponsorship or Work Authorization
- Expected/Desired Base Salary or Target Compensation
- CAPTCHA Challenges (reCAPTCHA, hCaptcha, Cloudflare Turnstile)

The agent **immediately suspends execution**:
1. Application status transitions to `PAUSED_USER_INPUT_REQUIRED`.
2. A Telegram notification is dispatched detailing the exact question asked.
3. The Kanban board highlights the card in the **Paused / Review** column.
4. **Resolution**: The candidate or operator provides the authorized answer via Telegram bot reply or updates their Master Profile preferences, then advances the application.

---

## 🚨 Troubleshooting & Common Incidents

| Symptom | Probable Cause | Remediation Step |
|---|---|---|
| Telegram bot exits immediately | Missing `TELEGRAM_BOT_TOKEN` in `.env` | Add token from BotFather to `.env` or run in headless mode. |
| Tailoring dry-run shows 0 applications | No jobs exceeded match threshold (>=60%) | Check candidate skill taxonomy or run discovery with `--limit 20`. |
| Scheduler shows consecutive errors | Network timeout or rate limit on job portal | Scheduler automatically applies exponential backoff; check logs via `remote_agent_cli.py status`. |
| SQLite locking during concurrent tests | Multi-threaded test runner sharing connection | Use test-specific isolated DB or verify `connect_args={"check_same_thread": False}` is active. |
