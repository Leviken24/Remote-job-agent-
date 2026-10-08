# Remote Job Search & Application Agent

A privacy-focused, production-grade autonomous agent system designed to discover legitimate, fully remote engineering, AI/ML, and cybersecurity positions, strictly verify company authenticity and remote certainty, tailor resumes based on real experiences from a grounded Master Profile, and manage the application lifecycle.

## 🚀 Key Architectural Pillars

* **Legitimacy First**: No application is submitted unless verified across DNS, corporate domains, and anti-scam heuristics.
* **Remote Hard-Gate**: Absolute distinction between `FULLY_REMOTE` and hybrid/onsite roles. Unclear remote status is rejected immediately.
* **Master Profile Ground Truth**: Resumes and applications are strictly grounded in user-verified profile data. Zero hallucinated metrics, skills, or companies.
* **Sensitive Questions Safety**: Applications asking for legal declarations, visa status, or sensitive information not explicitly provided in the profile pause automatically for human review.
* **Configurable Allowlist**: Rejects generic job boards (LinkedIn, Indeed, Naukri, aggregators) in favor of high-signal sources like Y Combinator and verified company career pages.

---

## 📁 Modular Directory Structure

```text
remote-job-agent/
├── agent/            # Antigravity agent decision loops & Telegram handlers
├── backend/          # REST service & API integrations
├── browser-agent/    # Browser automation agent for form handling & resume uploads
├── config/           # Application settings, sources allowlist & blacklists
├── dashboard/        # Frontend monitoring dashboard
├── database/         # SQLAlchemy ORM models, migrations & connection manager
├── data/             # Resumes (original/tailored), local SQLite DB, browser profiles
├── docs/             # Architecture diagrams, specifications & phase roadmaps
├── job-analyzer/     # Matching engine, remote gate & legitimacy verification
├── n8n/              # Automation workflow templates
├── resume-engine/    # PDF/DOC/DOCX ingestion, parsing & ATS tailoring engine
└── tests/            # Automated test suite
```

---

## 🛠️ Technology Stack & Environment

* **Python 3.14**: SQLAlchemy, Pydantic v2, PyPDF, python-docx, ReportLab.
* **Local LLM**: Ollama (`llama3.2:latest`) with deterministic fallback heuristics.
* **Automation Layer**: n8n (v2.13.4).
* **Database**: Dual-engine SQLAlchemy (SQLite for local zero-config, PostgreSQL/Supabase for production).
* **Notification Interface**: Telegram Bot API.

---

## ⚡ System Architecture & Phased Roadmap

| Phase | Milestone | Capabilities | Status |
|---|---|---|---|
| **Phase 1** | Foundation & Ingestion | DB Schema, Ingestion (PDF/DOCX), SHA-256 Checksums, Master Profile | **Completed** |
| **Phase 2** | Approved Discovery | Sourcing (YC, Direct Careers), Deduplication, Quality Filter | **Completed** |
| **Phase 2.5**| Multi-User SaaS | JWT Auth, Password Hashing, Private Candidate Storage, Shared Jobs | **Completed** |
| **Phase 3** | Legitimacy & Remote Gate | DNS/Domain Verification, >=85% Certainty Remote Hard-Gate | **Completed** |
| **Phase 4** | 5-Factor Scoring | Multi-dimensional Matching (<60% Reject, 60-80% Auto, >80% Review) | **Completed** |
| **Phase 5** | Zero-Hallucination Tailor | Strict Ground-Truth Tailoring, Vector ReportLab PDF Generator | **Completed** |
| **Phase 6** | Safety Gates | Human-in-the-Loop, Visa/Salary Question Interception, CAPTCHA Blocker | **Completed** |
| **Phase 7** | Orchestration & Dashboard | Master Autonomous Pipeline, Telegram Bot, Reactive Web UI | **Completed** |
| **Phase 8** | ATS Form Fillers & Kanban | Greenhouse/Lever/Ashby Connectors, 6-Stage Kanban Board | **Completed** |
| **Phase 9** | Deterministic E2E Suite | 19-Point Auditor (`e2e_verifier.py`), 10 Adversarial Integration Tests | **Completed** |
| **Phase 10**| Autonomous Scheduler | Background Daemon, Concurrency Locks, Exponential Backoff, Admin APIs | **Completed** |
| **Phase 11**| Containerization & n8n | Production Dockerfile, docker-compose (PG + Backend + n8n), n8n Workflows | **Completed** |
| **Phase 12**| CLI Ops & Disaster Recovery | Cryptographic Backups/Restores, Funnel Analytics, Runbook & Ops CLI | **Completed** |
| **Phase 13**| Playwright Browser Agent | Semantic Form Navigator, Anti-Bot Evasion, Dry-Run Visual Audits | **Completed** |
| **Phase 14**| Interview Prep & Mock Coach | Role Technical Q&A, Behavioral STAR Prompts, Reverse Questions, AI Coach | **Completed** |
| **Phase 15**| Salary Intelligence | Currency Normalization, Market Percentiles (P25-P90), Negotiation Anchors | **Completed** |
| **Phase 16**| Company Culture Radar | Burnout Red Flags, Async Green Flags, Remote Maturity & Runway Radar | **Completed** |
| **Phase 17**| Portfolio Deep-Scan | GitHub Project Relevance Scorer, Stack Alignment, Interview Talking Points | **Completed** |
| **Phase 18**| ATS Parsing Simulator | Emulated Greenhouse/Lever/Workday Parsers, Format & Delimiter Warnings | **Completed** |
| **Phase 19**| Cover Letter Generator | Zero-Fluff Concise Hiring Manager Letters (<180w) & Recruiter DMs (<100w) | **Completed** |
| **Phase 20**| Inbound Email Classifier | Recruiter Email Categorization (Interviews, Assessments, Rejections) | **Completed** |
| **Phase 21**| Take-Home Assessment | Prompt Decomposition, Scaffolding Recommendations, Grading Rubric | **Completed** |
| **Phase 22**| Offer & Term Sheet Analyzer | 4-Year Total Comp, Non-Compete/IP Assignment Warnings, Counter Strategy | **Completed** |
| **Phase 23**| Multi-Tenant RBAC & Teams | Candidate, Coach, and Admin Scopes, Org Tenancy, Coach Assignments | **Completed** |
| **Phase 24**| Telemetry & Multi-Region HA | Prometheus Exporter (`/metrics`), Failover Probes, Disaster Recovery Probes | **Completed** |

---

## 🚀 Quickstart & Usage

### 1. Local Development Setup

```bash
# Clone and enter workspace
cd remote-job-agent

# Configure environment
cp .env.example .env

# Run database migrations and setup wizard
python setup_wizard.py

# Ingest your master resume
python -m resume_engine.ingest --file "data/resumes/sample.pdf" --email "candidate@example.com"

# Start the SaaS backend server
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

Access the dashboard at `http://localhost:8000/dashboard` or `http://localhost:8000/app`.

---

### 2. Autonomous Cycle & Daemon Execution

```bash
# Run a single autonomous cycle in safe dry-run mode
python -m agent.pipeline_orchestrator --limit 10

# Launch the background autonomous scheduler daemon
python -m agent.scheduler --interval 3600
```

---

### 3. Production Deployment with Docker Compose

Deploy the complete enterprise stack (PostgreSQL + FastAPI Agent + n8n Workflow Automation):

```bash
# Copy and configure deployment credentials
cp config/deploy.env.example .env

# Build and start all services
docker compose up -d --build

# View container logs
docker compose logs -f agent-backend
```

Service endpoints:
* **Agent Dashboard & API**: `http://localhost:8000` (API Docs at `/docs`)
* **n8n Workflow Automation**: `http://localhost:5678`
* **PostgreSQL Database**: `localhost:5432`

---

## 🧪 Comprehensive Automated Test Suite

The system includes 106 automated unit, integration, and end-to-end tests covering every subsystem:

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

All 106 tests pass deterministically with a 100% pass rate.

