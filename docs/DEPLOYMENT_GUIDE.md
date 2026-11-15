# Remote Job Agent: Production Deployment & Infrastructure Guide

This document defines the deployment architecture, service topology, cost structure, persistent storage configuration, and disaster recovery procedures for the **Autonomous Remote Job Search and Application Agent** (Phase H).

---

## 1. System Architecture & Topology

### A. Local Development Environment
```text
Developer PC
├── Docker Compose
│   ├── PostgreSQL (Port 5432, local persistent volume)
│   ├── Agent Backend (FastAPI, Port 8000, persistent user resume storage)
│   └── n8n Automation Engine (Port 5678, persistent workflow definitions)
├── Ollama LLM Service (Port 11434 on host, accessed via host.docker.internal)
├── Browser Agent (Playwright / Chromium worker on demand)
└── Antigravity IDE / Local Terminal
```

### B. Production Multi-User Cloud Architecture
```text
User Browser
     │
     │ HTTPS
     ▼
Vercel Edge CDN (Frontend SPA / Dashboard)
     │
     │ HTTPS (/api/ rewrite proxy or direct CORS)
     ▼
Render Cloud Service (FastAPI Backend Agent)
     ├── Render Managed PostgreSQL (Relational Data & Foreign Keys)
     ├── Persistent Disk Mount (/app/data/storage for private user resumes)
     ├── Authenticated n8n Integration (API Key / JWT protected endpoints)
     └── Telegram Bot Interface (Multi-user token & chat_id routing)
```

---

## 2. Component Hosting & 24/7 Availability Analysis

| Component | Recommended Host | Free Tier Limitations | Production Recommendation |
|---|---|---|---|
| **Frontend Dashboard** | Vercel | Unlimited static hosting, global Edge CDN | Vercel Hobby / Pro |
| **Agent Backend** | Render | Free instances spin down after 15 min of inactivity; 500 MB RAM | Render Starter ($7/mo) ensures 24/7 continuous uptime and persistent disk support |
| **Relational Database** | Render / Neon / Supabase | Render Free PostgreSQL expires after 30 days | Render Starter Database ($7/mo) or Supabase Free Tier |
| **File Storage** | Render Persistent Disk | Ephemeral disks lose files on container redeploy | 1 GB persistent disk ($0.25/mo) mounted at `/app/data/storage` |
| **Workflow Engine (n8n)** | Docker on VPS (Hetzner / DigitalOcean) | Self-hosted has no workflow execution fees | Docker on $5/mo VPS or run locally during development |
| **Local AI Inference (Ollama)** | Local Developer PC / GPU Instance | Running 7B/8B models on cloud GPUs costs $25-$50/mo | Run Ollama locally during active hours, with automatic fallback to deterministic rule engine when offline |
| **Browser Automation Worker** | Dedicated VM / Local Host | Cloud headless browsers consume ~1 GB RAM per active session | Trigger ad-hoc browser workers on demand; pause on CAPTCHA / sensitive prompts |

> [!WARNING]
> **Continuous Automation Disclaimer**:
> A locally running n8n, Ollama, or browser worker becomes unavailable when the developer's computer is powered down or sleeping. Do not promise 24/7 autonomous scheduling to end users while execution depends on personal desktop hardware. For round-the-clock discovery, host n8n on a dedicated Linux VPS.

---

## 3. Frontend Deployment (Vercel)

The user dashboard in `dashboard/index.html` is an HTML5/Tailwind/ES6 SPA that requires zero build steps.

### Deployment Steps:
1. Connect the GitHub repository to [Vercel](https://vercel.com).
2. Root directory: `./` (or `dashboard`).
3. Vercel automatically reads `vercel.json`:
   ```json
   {
     "$schema": "https://openapi.vercel.sh/vercel.json",
     "cleanUrls": true,
     "rewrites": [
       {
         "source": "/api/:path*",
         "destination": "https://<your-render-backend-url>.onrender.com/api/:path*"
       },
       {
         "source": "/(.*)",
         "destination": "/dashboard/index.html"
       }
     ]
   }
   ```
4. Deploy. The dashboard dynamically resolves `API_BASE` via relative `/api` rewrites or direct origin detection.

---

## 4. Backend & Database Deployment (Render)

The project includes an Infrastructure-as-Code Blueprint specification in [`render.yaml`](file:///d:/RESUME%20BUILDING%20PROJECTS/remote-job-agent/render.yaml).

### 1-Click Deployment via Render Blueprint:
1. Log in to [Render Dashboard](https://dashboard.render.com).
2. Click **New +** $\to$ **Blueprint**.
3. Select your repository. Render automatically provisions:
   - `rja-postgres`: PostgreSQL database with encrypted credentials.
   - `remote-job-agent-backend`: Python/FastAPI web service with auto-attached persistent disk.
4. Configure secret environment variables in the Render Dashboard:
   - `TELEGRAM_BOT_TOKEN`: Your bot token from @BotFather.
   - `TELEGRAM_CHAT_ID`: Your admin chat ID.
   - `N8N_API_KEY`: Shared secret key for incoming n8n triggers.

### Startup Health Probe:
Render continuously monitors `/api/health` with a 30-second interval:
- Returns HTTP 200 with `platform_status: "READY"` when database, private storage, and auth subsystems are active.
- Prometheus telemetry exposition is available at `/metrics` for Datadog, Prometheus, or Grafana scrapers.

---

## 5. Local Multi-Service Deployment (Docker Compose)

For local development or dedicated server hosting:

```bash
# 1. Clone & prepare environment
cd remote-job-agent
cp config/deploy.env.example .env

# 2. Launch PostgreSQL, FastAPI Backend, and n8n
docker compose up -d --build

# 3. Check health and services
docker compose ps
curl http://localhost:8000/api/health

# 4. View real-time logs
docker compose logs -f agent-backend
```

### Host Ollama Gateway:
In `docker-compose.yml`, the backend connects to Ollama on the host PC via:
- `OLLAMA_BASE_URL=http://host.docker.internal:11434`
- `extra_hosts: ["host.docker.internal:host-gateway"]`
Ensure Ollama is running on your host machine: `ollama run llama3.2`. If Ollama is offline or times out, the backend automatically falls back to deterministic rule-based tailoring.

---

## 6. Private File Storage & User Data Isolation

1. **Storage Path**: All user resumes are stored under:
   `/app/data/storage/users/{user_id}/`
2. **Security Rule**: Resumes are **NEVER** placed in a public static directory.
3. **Access Control**: Downloads require authenticated JWT Bearer headers:
   - `GET /api/matches/{job_id}/resume`: Only the owning user or authorized admin can retrieve a generated PDF.
   - Cross-user file access attempts return HTTP 403 / 404.

---

## 7. Service-to-Service Authentication

- **Frontend to Backend**: JWT Bearer token (`Authorization: Bearer <token>`) with 24-hour expiration (`ACCESS_TOKEN_EXPIRE_MINUTES=1440`).
- **n8n to Backend**: Authenticated via `X-API-KEY` or `X-N8N-API-KEY` header matching `settings.n8n_api_key`.
- **Telegram Webhook / Long Polling**: Verified via bot token; user chat IDs must be linked to authenticated candidate accounts via `/login` or `/link`.
- **CORS Protection**: Restricted to explicit domain allowlists (`settings.cors_origins`) and verified Vercel preview domains (`settings.cors_origin_regex`).

---

## 8. Backup, Recovery & Monitoring

### Automated Backups
```bash
# Generate SHA-256 verified backup of database and all candidate resumes
python remote_agent_cli.py backup

# Verify backup archive integrity
python remote_agent_cli.py verify-backup data/backups/backup_TIMESTAMP.zip

# Restore from backup with automatic pre-restore safety checkpoint
python remote_agent_cli.py restore data/backups/backup_TIMESTAMP.zip
```

### Subsystem Health Verification
```bash
# CLI Audit
python remote_agent_cli.py audit

# REST Health Check
curl -s http://localhost:8000/api/health | jq .
```
