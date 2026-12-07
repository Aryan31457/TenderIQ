# 🎯 TenderIQ — ConsInt Tender Intelligence Platform

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Streamlit](https://img.shields.io/badge/Streamlit-Web%20UI-FF4B4B.svg)](https://streamlit.io/)
[![Playwright](https://img.shields.io/badge/Playwright-Chromium-2EAD33.svg)](https://playwright.dev/python/)
[![SQLite](https://img.shields.io/badge/SQLite-WAL%20Mode-003B57.svg)](https://www.sqlite.org/)
[![Docker Ready](https://img.shields.io/badge/Docker-Ready-2496ED.svg)](./Dockerfile)

An automated, fault-tolerant tender discovery, AI-powered CAPTCHA solving, fuzzy keyword-matching, and opportunity management suite covering **53 Indian Central, State, and PSU e-Procurement Portals** from [`master/India_Tender_Portals.xlsx`](./master/India_Tender_Portals.xlsx).

---

## 📌 Table of Contents

- [Architecture & Portal Coverage](#-architecture--portal-coverage)
- [Application Use Cases](#-application-use-cases)
- [Web Dashboards & Features](#-web-dashboards--features)
- [Local Setup](#-local-setup)
- [Usage Guide (UI, CLI & Scheduled Cron)](#-usage-guide-ui-cli--scheduled-cron)
- [Free Cloud & Docker Deployment](#-free-cloud--docker-deployment)
- [Project Structure](#-project-structure)

---

## 🏗️ Architecture & Portal Coverage

```mermaid
flowchart LR
    A["master/ Catalog (53 Portals & 438+ Rules)"] --> B["MasterScraper Orchestrator"]
    B --> C1["NIC GePNIC Adapter (39 Portals)"]
    B --> C2["Nextenders / C1 / Vayamtech (4 Portals)"]
    B --> C3["Karnataka KPPP REST API (1 Portal)"]
    B --> C4["GeM BidPlus XHR Adapter (1 Portal)"]
    B --> C5["IREPS & PSU Custom Adapters (8 Portals)"]
    C1 & C2 & C3 & C4 & C5 --> D["AI Vision CAPTCHA Solver (Gemini / Qwen vLLM)"]
    D --> E["3-Layer RapidFuzz & Acronym Matcher"]
    E --> F[("SQLite DB (consint_tenders.db) & Exports")]
    F --> G1["consint_app.py (Opportunities Marketplace)"]
    F --> G2["app.py (Portal Scraper Hub)"]
    F --> G3["master_cli.py & cron_daily_pipeline.py"]
```

| Architectural Pattern | Portals | Coverage | Core Mechanism | Examples |
| :--- | :---: | :---: | :--- | :--- |
| **1. NIC GePNIC** | **39** | **73.6%** | Playwright + AI Vision CAPTCHA solver + deep spec parser | Central CPPP, Defence, Coal India, IOCL, NTPC, BHEL, BEL, 31 States/UTs |
| **2. C1 India / Nextenders / Vayamtech** | **4** | **7.5%** | Playwright JS-rendered portal extraction | Andhra Pradesh, Telangana, Bihar eProc 2.0, Gujarat nProcure |
| **3. State Digital Platform (KPPP)** | **1** | **1.9%** | Spring Boot JSON REST API (`SERVICES`, `GOODS`, `WORKS`) | Karnataka (`kppp.karnataka.gov.in`) |
| **4. Central Marketplace (GeM)** | **1** | **1.9%** | Playwright `/all-bids-data` XHR interception + CSRF fallback | Government e-Marketplace (`gem.gov.in`) |
| **5. Indian Railways (IREPS)** | **1** | **1.9%** | Zone/department active tender listing parser | Indian Railways (`ireps.gov.in`) |
| **6. Specialized PSU Portals** | **7** | **13.2%** | Targeted HTML & session-aware table parsers | ISRO, NHPC, BSNL, GAIL, ONGC, PowerGrid, MSTC, SAIL |

---

## 💡 Application Use Cases

1. **Automated Multi-Portal Tender Discovery (`53` Portals in One Place)**
   - Eliminates manually checking dozens of Central, State, and PSU procurement sites by unifying extraction behind a single manual refresh trigger or scheduled daily pipeline.
2. **Product-Fit Qualification for Pre-Sales & Bid Teams**
   - Scores every tender against a 3-layer Knowledge Base (**Layer 1:** Central/State/UT Authorities, **Layer 2:** RFP/EOI/GeM/Lifecycle Signals, **Layer 3:** Scope & Product Mapping) across **CIPHR** (Healthcare IT), **ConsintIQ** (Claims AI), **ConsintRisk** (Fraud & Risk), **DocInsight** (Document AI), and **Cross-cutting** solutions using case-sensitive acronym checks and `RapidFuzz` similarity scoring.
3. **Target Pipeline CRM & Team Collaboration**
   - Bookmark qualified opportunities into the **⭐ Target Pipeline**, assign deal stages (`Target Lead` → `Evaluating Scope` → `Bid in Preparation` → `Bid Submitted` → `On Hold / Dropped`), save internal strategy notes, and copy formatted **Quick Pitch** snippets for Slack/Teams.
4. **Expired Link Resurrection & Document Extraction**
   - Government portal detail links (`session=T`) expire in ~15–20 minutes. Use **🔄 Refresh Session** to re-search by Tender ID, solve CAPTCHA automatically, pull fresh 12-block deep specifications, and browse attached NIT/BOQ files.
5. **Budget, Urgency & Outdated Tender Hygiene**
   - Segment opportunities by budget tier (`Micro < ₹25L` up to `Mega > ₹5 Cr`), inspect deals closing within 7 days, and purge expired closing-date records with **🗑️ Remove Expired** (while optionally protecting bookmarked Target Pipeline items).
6. **Custom Keyword Governance & Retroactive Scoring**
   - Add custom scope keywords, authority aliases, or Boolean search queries directly in the UI and re-score all stored tenders against updated rules with one click.

---

## 🖥️ Web Dashboards & Features

### 1. Consint Opportunities Marketplace (`consint_app.py`)
- **🛍️ Opportunities Marketplace**: Segmented feed (`All Opportunities`, `🎯 High Match`, `🔍 Potential Leads`, `⭐ Target Pipeline`), multi-facet filters (Solution, Budget Bracket, Portal, Search), 6 sort modes, paginated cards with Tender Value/EMD/Fee/Countdown badges, and on-demand CSV/Excel/JSON export.
- **⭐ Target Pipeline**: CRM stage counters, notes/stage editor, and pipeline export.
- **🔥 Closing Soon (< 7 Days)**: Time-sensitive tenders sorted by nearest deadline.
- **📑 Segregation & Explorer (Tender247)**: Budget bracket metrics, sector/product charts, and top buyer/portal breakdowns.
- **🌐 Portals & Health**: Live pass/fail audit metrics, failure reason breakdown, and one-click retry for failed portals.
- **🏷️ Keyword Knowledge Base**: Live editor for Layer 1/2/3 terms, Boolean queries, **Re-evaluate Existing Tenders**, and 8-sheet Excel Master generator.
- **Sidebar Controls**:
  - **🔄 Manual Portal Refresh**: On-demand `🚀 Refresh / Sync Portals` (no blocking cold refresh on startup), live progress bar, `🔄 Refresh`, and `⏹️ Stop`.
  - **🧹 Outdated Tenders**: Live expired count + `🗑️ Remove Expired` button (protects Target Pipeline tenders by default).

### 2. India Tender Portals Hub (`app.py`)
- **🌐 Portal Directory**: Search and filter all 53 portals by pattern and type.
- **⚡ Active Master Scraper**: Interactive single-portal or batch-pattern extraction with live log streaming, optional deep specifications, document downloads, and CSV/XLSX/JSON exports.
- **📊 Tender Database**: Inspect past export JSON runs and deep dossiers.
- **📁 Documents Library**: Browse downloaded NIT PDFs and BOQ packages in `downloads/`.

---

## 🛠️ Local Setup

### Prerequisites
- **Python 3.10+**
- **Google Gemini API Key** and/or an **OpenAI-compatible Vision LLM endpoint** (for GePNIC CAPTCHA solving)

### 1. Create Virtual Environment & Install Dependencies

**Windows (PowerShell):**
```powershell
cd C:\Users\user\Desktop\Work\Automation\Master_Scraper
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
python -m playwright install chromium
```

**Linux / macOS:**
```bash
cd Master_Scraper
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

### 2. Configure Environment Variables
```powershell
Copy-Item .env.example .env
```
Edit `.env` and set your keys (`AI_PROVIDER`, `GEMINI_API_KEY`, optional `VLM_*` / `QWEN_*`, and optional SMTP/Webhook alert settings). Default paths already resolve relative to `Master_Scraper/`.

### 3. Verify Installation
```powershell
.\venv\Scripts\python.exe healthcheck.py
.\venv\Scripts\python.exe -m unittest tests\test_core_smoke.py
```
Expected output:
```text
Healthcheck PASS: DB ok (... tenders), Matcher ok (438 rules), Registry ok (53 portals), AI Provider: ...
```

---

## 🚀 Usage Guide (UI, CLI & Scheduled Cron)

### 1. Run the Web Dashboards
```powershell
# Primary Intelligence Platform (Recommended)
.\venv\Scripts\python.exe -m streamlit run consint_app.py

# Raw Multi-Portal Scraper Hub (separate port if running both)
.\venv\Scripts\python.exe -m streamlit run app.py --server.port 8502
```
Or on Windows, use the interactive control center:
```powershell
.\start_platform.bat
```
- **Manual Refresh:** Click **🚀 Refresh / Sync Portals** in the sidebar to scan all 53 portals in the background, **🔄 Refresh** to update progress, or **⏹️ Stop** to cancel. Logs are written to `logs/background_sync_worker.log`.
- **Clean Expired Tenders:** Check the **🧹 Outdated Tenders** section in the sidebar and click **🗑️ Remove Expired** to delete past-due tenders from `consint_tenders.db`.

### 2. Command-Line Interface (`master_cli.py`)
```powershell
# List all 53 cataloged portals
.\venv\Scripts\python.exe master_cli.py list

# Show portal counts by architectural pattern
.\venv\Scripts\python.exe master_cli.py patterns

# Search portals by state or organisation
.\venv\Scripts\python.exe master_cli.py search maharashtra

# Scrape 10 tenders from a single portal (add --deep or --download-docs as needed)
.\venv\Scripts\python.exe master_cli.py scrape --portal state_maharashtra --limit 10 --deep

# Batch scrape across an architectural pattern
.\venv\Scripts\python.exe master_cli.py batch --pattern NIC_GePNIC --max-portals 3 --limit 5
```

### 3. Daily Automated Pipeline (`cron_daily_pipeline.py`)
Run manually:
```powershell
.\venv\Scripts\python.exe cron_daily_pipeline.py
```
Or register a daily 06:00 AM Windows Task Scheduler job:
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\windows\register_task_scheduler.ps1
```

---

## ☁️ Free Cloud & Docker Deployment

`Master_Scraper/` is self-contained with bundled `./master/` catalogs, `packages.txt`, `requirements.txt`, `.streamlit/config.toml`, `.gitignore`, `Dockerfile`, `docker-compose.yml`, and `render.yaml`.

### Option 1: Streamlit Community Cloud (Free, Direct from GitHub)
1. Push `Master_Scraper/` to a GitHub repository (`.gitignore` excludes `venv/`, `.env`, `.streamlit/secrets.toml`, `logs/`, `downloads/`, and `exports/` while keeping `consint_tenders.db` seedable).
   ```powershell
   git init
   git add .
   git commit -m "Initial commit: TenderIQ Master_Scraper"
   git remote add origin <your-github-repo-url>
   git push -u origin main
   ```
2. Open [share.streamlit.io](https://share.streamlit.io/) → **Create app** → select your repository and branch.
3. Set **Main file path** to `consint_app.py` (or `app.py`) and **Python version** to `3.10` or `3.11`.
4. Under **Advanced settings → Secrets**, paste the template from [`.streamlit/secrets.toml.example`](./.streamlit/secrets.toml.example) with your real `GEMINI_API_KEY` / `VLM_KEY`.
5. Click **Deploy**. `packages.txt` installs Chromium and fonts automatically, and [`core/browser.py`](./core/browser.py) handles headless Chromium launch in the container.

### Option 2: Render Free Tier (Docker Blueprint)
1. Push `Master_Scraper/` to GitHub ([`render.yaml`](./render.yaml) is included at root).
2. In Render, select **New → Blueprint**, connect your repository, and set `GEMINI_API_KEY` / `VLM_KEY`.

### Option 3: Docker Compose (Self-Hosted Web UI + 24h Cron)
```bash
cp .env.example .env   # add your API keys
mkdir -p data
# Optional: seed existing DB into ./data/consint_tenders.db
docker compose up -d --build
```
Access the UI at `http://localhost:8501`.

> **Persistent Cloud + Local Sync (Recommended):** Add the same `DATABASE_URL = "postgresql://..."` (e.g., from free [Neon](https://neon.tech/) or [Supabase](https://supabase.com/)) to both your local `.env` and **Streamlit Cloud → Settings → Secrets**. Both environments will share the exact same live PostgreSQL database, and you can migrate existing local SQLite data anytime with `python scripts/migrate_sqlite_to_postgres.py`. Without `DATABASE_URL`, the app uses local SQLite (`consint_tenders.db`).

---

## 📁 Project Structure

```text
Master_Scraper/
├── consint_app.py               # Primary Streamlit Intelligence Marketplace UI
├── app.py                       # Multi-Portal Scraper Hub Streamlit UI
├── master_cli.py                # CLI for listing, searching & scraping portals
├── master_scraper.py            # Central multi-pattern orchestrator & exporter
├── cron_daily_pipeline.py       # Scheduled incremental scraper & alert pipeline
├── run_all_portals_audit.py     # Full 53-portal live audit runner
├── healthcheck.py               # DB, matcher, registry & AI config diagnostic
├── config.py                    # Env + Streamlit st.secrets configuration loader
├── requirements.txt             # Python dependencies
├── packages.txt                 # Debian/Ubuntu apt packages (Streamlit Cloud)
├── Dockerfile & docker-compose.yml
├── render.yaml                  # Render free-tier Docker blueprint
├── .streamlit/
│   ├── config.toml              # Server & browser defaults
│   └── secrets.toml.example     # Template for Streamlit Cloud Secrets
├── master/                      # Bundled portal catalog & keyword taxonomy
│   ├── India_Tender_Portals.xlsx
│   ├── consint_tender_keywords_titles.csv
│   └── ConsInt_PAN_India_Tender_Keyword_Master.xlsx
├── core/
│   ├── background_sync.py       # Non-blocking worker sync & Windows/POSIX PID guard
│   ├── browser.py               # Container-safe Chromium launcher & fallback
│   ├── captcha.py               # Gemini & Qwen vLLM CAPTCHA solver
│   ├── database.py              # SQLite WAL persistence, date parser & expired cleanup
│   ├── keyword_kb.py            # 3-layer Knowledge Base & 8-sheet Excel exporter
│   ├── matcher.py               # Fuzzy, hybrid & case-sensitive acronym matcher
│   ├── parser.py                # GePNIC list & 12-block deep spec HTML parser
│   ├── registry.py              # 53-portal loader & pattern detector
│   ├── session_reliever.py      # Expired tender session resurrection
│   ├── doc_downloader.py        # NIT PDF & BOQ zip packet downloader
│   ├── transient_reader.py      # In-memory transient document keyword scanner
│   └── models.py                # Standardized tender schema & flattener
├── adapters/
│   ├── base.py                  # Abstract base adapter
│   ├── gepnic.py                # 39 NIC GePNIC portals adapter
│   ├── nextenders.py            # AP, Telangana, Bihar, Gujarat adapter
│   ├── kppp.py                  # Karnataka KPPP REST adapter
│   ├── gem.py                   # GeM BidPlus adapter
│   └── psu.py                   # ISRO, NHPC, BSNL, GAIL, ONGC, PowerGrid, MSTC, SAIL
├── scripts/
│   ├── windows/                 # Windows .bat & Task Scheduler helper scripts
│   └── *.py                     # Maintenance, DB cleanup & batch-scrape utilities
├── tests/
│   ├── test_core_smoke.py       # Offline unit & smoke test suite
│   └── test_*.py                # Integration & matcher verification scripts
├── data/                        # Docker Compose persistent SQLite directory
├── downloads/                   # Downloaded tender documents (gitignored)
├── exports/                     # Timestamped CSV / XLSX / JSON exports (gitignored)
└── logs/                        # Sync status, cron & worker logs (gitignored)
```
