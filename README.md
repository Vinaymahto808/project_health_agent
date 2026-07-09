Project Health Reporting Agent
==============================

AI agent that reads project plans, evaluates 5 dimensions (Schedule, Budget,
Milestones, Blockers, Sentiment), assigns Red/Amber/Green status with
plain-English reasoning, and delivers Excel reports + executive PPT summaries.

Zero configuration required - works out of the box with no API key.


Architecture
------------

See [docs/architecture.md](docs/architecture.md) for the complete step-by-step
architecture guide.

High-level flow:

    User uploads CSV/XLSX
          |
          v
    Streamlit UI (frontend/app.py :8501)
          |
          v  HTTP POST
    FastAPI Backend (backend/server.py :8000)
          |
          v
    src/csv_parser.py -- parse + normalize
          |
          v
    src/rag_pipeline.py -- index into ChromaDB (RAG)
          |
          v
    src/weekly_rag_agent.py -- 5-dim scoring engine + RAG cross-ref
          |
          v
     JSON results --> src/xlsx_writer.py (Excel)
                   --> src/ppt_generator.py (PPT)
                   --> src/chart_generator.py (Charts)
                   --> src/report_generator.py (Enhanced weekly JSON + email body)
                   --> src/monthly_synthesis.py (Multi-week aggregation)
                   --> src/delivery.py (Email/Slack)


Tech Stack
----------

| Layer              | Technology              | Purpose                              |
|--------------------|-------------------------|--------------------------------------|
| Language           | Python 3.10+            | Core development                     |
| Web Framework      | FastAPI                 | Backend REST API                     |
| Frontend           | Streamlit               | Interactive web UI                   |
| Vector Search      | ChromaDB                | RAG index + semantic retrieval       |
| Data Processing    | Pandas                  | CSV/XLSX parsing, data manipulation  |
| Scoring Engine     | Pure Python (rule-based)| 5-dim weighted RAG scoring           |
| LLM Abstraction    | Custom LLMClient        | Supports local/groq/openai/huggingface |
| Excel Export       | openpyxl                | Color-coded Excel reports            |
| PPT Export         | python-pptx             | 7-slide executive presentations      |
| Charts             | Matplotlib + NumPy      | Pie charts, heatmaps, trajectory     |
| Scheduling         | Cron + Airflow          | Weekly auto-run (Mon 9 AM)           |
| Delivery           | smtplib + requests      | Email (SMTP) + Slack webhook         |
| Deployment         | Docker                  | Containerized deployment             |


Quick Start
----------

    python3 -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    python main.py all

Open http://localhost:8501, upload data/sample_projects.csv, click Run Analysis.


Usage
-----

| Command                         | What It Does                          |
|---------------------------------|---------------------------------------|
| python main.py backend          | Start FastAPI on :8000                |
| python main.py frontend         | Start Streamlit on :8501              |
| python main.py all              | Start both (default)                  |
| python main.py weekly --csv ... | Headless weekly analysis + email body |
| python main.py monthly ...      | Headless monthly PPT synthesis        |
| python main.py run              | Weekly + monthly combined             |


Scoring Framework
-----------------

| Dimension   | Weight | GREEN (85-100)    | AMBER (60-84)     | RED (0-59)       |
|-------------|--------|-------------------|-------------------|------------------|
| Schedule    | 25%    | On time           | 1-7 day delay     | 8+ day delay     |
| Budget      | 25%    | Burn on track     | 5-10% overspend   | 10%+ overspend   |
| Milestones  | 20%    | 0 pending         | 1-2 pending       | 3+ pending       |
| Blockers    | 15%    | None              | Has ETA           | Critical / no ETA|
| Sentiment   | 15%    | Positive (4-5)    | Neutral (3)       | Negative (1-2)   |

Missing data defaults to Amber (70 score) - never crashes.

RAG cross-references from ChromaDB (semantically similar tasks/projects)
are injected into the reasoning output for richer context.


Project Structure
-----------------

    Health_agent/
    |-- main.py                 CLI entry point
    |-- backend/
    |   +-- server.py           FastAPI REST API
    |-- frontend/
    |   +-- app.py              Streamlit web UI
    |-- src/
    |   |-- csv_parser.py           CSV/XLSX parsing with aliases
    |   |-- rag_pipeline.py         ChromaDB RAG indexing + search
    |   |-- weekly_rag_agent.py     5-dim scoring engine + RAG cross-ref
    |   |-- monthly_synthesis.py    Multi-week aggregation
    |   |-- report_generator.py     Enhanced weekly JSON + monthly PPT builder
    |   |-- llm_client.py           LLM provider abstraction
    |   |-- xlsx_writer.py          Color-coded Excel export
    |   |-- ppt_generator.py        7-slide PPT builder
    |   |-- chart_generator.py      Matplotlib chart generation
    |   |-- delivery.py             Email + Slack delivery
    |   +-- __init__.py             Markdown stripping utility
    |-- config/
    |   +-- settings.py         .env configuration loader
    |-- scripts/
    |   |-- cron_weekly.sh      Monday 9 AM cron script
    |   +-- schedule.py
    |-- dags/
    |   +-- health_agent_dag.py  Airflow DAG
    |-- data/
    |   |-- sample_projects.csv  Sample data (5 projects)
    |   +-- weekly_outputs/     Generated reports
    |-- .env                    Configuration
    +-- requirements.txt        Dependencies


Environment Variables (.env)
---------------------------

| Variable           | Default     | Description                     |
|--------------------|-------------|---------------------------------|
| LLM_PROVIDER       | local       | local / groq / openai / huggingface |
| LLM_API_KEY        | (empty)     | API key for LLM provider        |
| OUTPUT_DIR         | data/weekly_outputs | Report output directory  |
| SMTP_HOST          | (optional)  | SMTP server for email delivery  |
| SMTP_USER          | (optional)  | SMTP username                   |
| SMTP_PASSWORD      | (optional)  | SMTP password                   |
| SLACK_WEBHOOK_URL  | (optional)  | Slack webhook for notifications |


Report Types
-----------

Weekly Report (for Project Managers)
Generated every Monday (manual or cron): JSON + formatted email body.

JSON format - per-project breakdown:

{
  "project_name": "Client A",
  "overall_rag": "AMBER",
  "overall_score": 72.5,
  "weekly_change": -8.0,
  "dimension_breakdown": {
    "schedule":  {"score": 65, "rag": "AMBER", "detail": "10% behind"},
    "budget":    {"score": 90, "rag": "GREEN",  "detail": "On track"},
    "milestones":{"score": 60, "rag": "AMBER", "detail": "UAT delayed 5d"},
    "blockers":  {"score": 70, "rag": "AMBER", "detail": "AWS pending"},
    "sentiment": {"score": 80, "rag": "GREEN",  "detail": "Cautiously optimistic"}
  },
  "top_3_risks": ["AWS access delayed", "Testing short 2 resources"],
  "recommended_actions": ["Escalate AWS access", "Hire 2 contract testers"],
  "pm_action_required": "Share recovery plan by EOD Wednesday"
}

Email body - plain text with RAG emoji per project, blocker alerts, action items.
All report outputs strip markdown characters (asterisks, hashes, backticks, triple quotes) automatically.

Monthly Report (for VP / Client Leadership)
Synthesises 4 weeks into a 6-8 slide executive PPT:

  Slide 1 - Portfolio Health Snapshot: RAG pie chart, key message
  Slide 2 - 4-Week RAG Trend: Trajectory line chart, trends
  Slide 3 - Budget & Schedule Heatmap: Scatter plot, danger zone
  Slide 4 - Top 3 Emerging Risks: Cross-project risk grouping
  Slide 5 - Executive Recommendations: Actionable VP-level items
  Slide 6 - Best Performer Spotlight: Project of the month (optional)
  Slide 7 - Next Month Forecast: Predictions if interventions applied (optional)

Each slide includes auto-generated charts (pie, trajectory, scatter) embedded in the PPT.

Download System (Date Filtered)
The Report Download tab in the Streamlit UI lets you browse and download historical reports:

1. Select a date range (start / end date)
2. Choose a filter type: All / Weekly (Mon-Sun) / Weekly (Mon-Fri) / Monthly
3. Click Search Reports - shows matching reports with G/A/R counts
4. Click Download PPT - generates a PPT synthesising all reports in range

API endpoints:
- GET /reports/list?start_date=&end_date=&filter_type= - list available reports
- POST /reports/download - generate PPT from filtered date range


Deliverables
-----------

- JSON - weekly report with dimension breakdown, risks, actions, PM action items
- Email - formatted weekly snapshot with RAG emoji per project
- Excel (.xlsx) - color-coded with Green/Amber/Red fills, probability chart, score distribution
- PPT (.pptx) - 6-8 slide executive presentation with embedded charts
- Email / Slack - configurable delivery via SMTP and webhook


Scheduling
---------

Weekly reports run automatically via cron (Monday 9 AM):

```bash
# Linux/Mac cron
0 9 * * 1 /usr/bin/python3 /path/to/main.py weekly

# Monthly on 1st
0 10 1 * * /usr/bin/python3 /path/to/main.py monthly
```

Or use the built-in scheduler:
```bash
python scripts/schedule.py run-now     # Run immediately
python scripts/schedule.py dry-run     # Show next run time
python scripts/schedule.py daemon      # Loop mode (checks every hour)
```

Airflow DAG also available at `dags/health_agent_dag.py`.


Business Value
--------------

| Before (Manual)          | After (Agent)             |
|--------------------------|---------------------------|
| PMs disturbed weekly     | Auto-analysis runs itself |
| Inconsistent RAG labels  | Standardised 5-dim scoring|
| Late risk detection      | Real-time status alerts   |
| VP spends hours on data  | Ready-made executive PPT  |
| Missing data breaks report| Graceful Amber defaults   |
