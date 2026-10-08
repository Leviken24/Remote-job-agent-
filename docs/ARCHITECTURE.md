# Remote Job Search & Application Agent Architecture

## 1. System Overview

The **Remote Job Search & Application Agent** is a privacy-first, automated personal AI agent engineered to find legitimate, fully remote engineering, AI/ML, and cybersecurity positions, strictly verify company authenticity and remote certainty, tailor user resumes based on real experiences from a grounded Master Profile, and autonomously handle the application lifecycle.

```mermaid
flowchart TD
    subgraph Sourcing ["1. Sourcing Layer (config/sources.json)"]
        YC["Y Combinator Work at a Startup"]
        Careers["Verified Company Career Pages"]
        Whitelist["Approved Remote Sources"]
    end

    subgraph Gates ["2. Non-Negotiable Gates"]
        LegitimacyGate{"Legitimacy Verification Pipeline\n(Company, Domain, Scam Checks)"}
        RemoteGate{"Remote Hard-Gate\n(Fully Remote, Geo Eligible)"}
    end

    subgraph Matcher ["3. Matching & Tailoring"]
        MatchingEngine["Job Matching Engine\n(<60%: Reject | 60-80%: Auto-Apply | >80%: High Priority Alert)"]
        MasterProfile[("Master Profile\nGround Truth Database")]
        ResumeEngine["Resume Tailoring Engine\n(PDF/DOCX Generator, No Hallucinations)"]
    end

    subgraph Execution ["4. Application & Interface"]
        Telegram["Telegram Control Bot\n(Alerts, Commands, Sensitive Question Approvals)"]
        BrowserAgent["Antigravity Browser Agent\n(Form Fill, Upload, Pause if Uncertain)"]
        Dashboard["Monitoring Dashboard"]
    end

    Sourcing --> LegitimacyGate
    LegitimacyGate -- "VERIFIED" --> RemoteGate
    LegitimacyGate -- "SUSPICIOUS / REJECTED" --> DropJob["Reject / Skip"]
    RemoteGate -- "FULLY_REMOTE" --> MatchingEngine
    RemoteGate -- "HYBRID / ONSITE" --> DropJob

    MasterProfile --> MatchingEngine
    MatchingEngine -->|60% - 80%| ResumeEngine
    MatchingEngine -->|>80%| Telegram
    ResumeEngine --> BrowserAgent
    BrowserAgent --> Telegram
    BrowserAgent --> Dashboard
```

## 2. Component Directory Structure

* `/agent`: Core autonomous decision loops, Antigravity reasoning, and Telegram interaction handlers.
* `/n8n`: Workflow templates and definitions for scheduled discovery, verification triggers, and orchestration.
* `/backend`: FastAPI/supporting REST service exposing internal endpoints for dashboard and workflows.
* `/database`: SQLAlchemy ORM models, migration definitions, and dual-driver connection manager (SQLite local default, PostgreSQL/Supabase production).
* `/resume-engine`: PDF/DOC/DOCX parsers, cryptographic hash check, deterministic + LLM extractors, Master Profile manager, and ATS-tailoring generator.
* `/job-analyzer`: Deterministic matching engine, remote hard-gate evaluator, and legitimacy verification pipeline.
* `/browser-agent`: Browser automation for safe form filling, resume uploads, and sensitive-question halting.
* `/dashboard`: Clean web UI displaying discovered jobs, match metrics, applications, and logs.
* `/config`: Source allowlists, blacklists, thresholds, and Pydantic application settings.
* `/docs`: Architecture, phase roadmap, and technical references.

## 3. Data Integrity & Hallucination Prevention

1. **Master Profile as Absolute Ground Truth**: The resume tailor and browser agent are programmatically prohibited from fabricating skills, credentials, metrics, or previous companies.
2. **Deterministic Fallbacks**: If external LLMs (Ollama) or remote APIs are unreachable or slow, the agent relies on deterministic heuristic parsing and rule-based evaluation.
3. **Sensitive Application Question Halting**: Any question regarding work authorization, legal declarations, salary expectations, or items not explicitly declared in `MASTER_PROFILE` immediately pauses the application and notifies the user via Telegram.
