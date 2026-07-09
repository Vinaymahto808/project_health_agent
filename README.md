Project Health Reporting Agent
==============================

AI agent that reads project plans, evaluates 5 dimensions (Schedule, Budget,
Milestones, Blockers, Sentiment), assigns Red/Amber/Green status with
plain-English reasoning, and delivers Excel reports + executive PPT summaries.

Zero configuration required - works out of the box with no API key.


Architecture
------------

```mermaid
flowchart TB
    subgraph Frontend ["Frontend (Streamlit :8501)"]
        UI[app.py<br/>Streamlit UI]
        API[API Helpers<br/>requests to backend]
    end

    subgraph Backend ["Backend API (FastAPI :8000)"]
        REST[REST Endpoints<br/>/analyze /excel /monthly]
    end

    subgraph Core ["Core Domain Logic"]
        CP[src/csv_parser.py<br/>CSV/XLSX Parsing]
        RA[src/weekly_rag_agent.py<br/>5-Dim Scoring Engine]
        MS[src/monthly_synthesis.py<br/>Multi-Week Synthesis]
        LC[src/llm_client.py<br/>LLM Provider Abstraction]
    end

    subgraph Output ["Report Generators"]
        XW[src/xlsx_writer.py<br/>Color-Coded Excel]
        PP[src/ppt_generator.py<br/>7-Slide PPT]
        CG[src/chart_generator.py<br/>Matplotlib Charts]
    end

    subgraph Delivery ["Delivery"]
        DL[src/delivery.py<br/>Email / Slack]
    end

    subgraph Schedule ["Scheduling"]
        CR[scripts/cron_weekly.sh<br/>Cron - Mon 9 AM]
        AF[dags/health_agent_dag.py<br/>Airflow DAG]
    end

    User -- "Upload CSV/XLSX" --> UI
    UI -- "HTTP POST" --> REST
    REST --> CP
    CP --> RA
    RA --> MS
    RA --> LC
    RA --> XW
    MS --> PP
    RA --> CG
    CG --> PP
    XW --> DL
    PP --> DL
    CR --> REST
    AF --> REST
    REST -- "JSON Results" --> UI
    UI -- "Download" --> User
    DL -- "Email / Slack" --> User
```


Tech Stack
----------

| Layer              | Technology              | Purpose                              |
|--------------------|-------------------------|--------------------------------------|
| Language           | Python 3.10+            | Core development                     |
| Web Framework      | FastAPI                 | Backend REST API                     |
| Frontend           | Streamlit               | Interactive web UI                   |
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
-----------

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python main.py all
```

Open http://localhost:8501, upload data/sample_projects.csv, click Run Analysis.


Usage
-----

| Command                         | What It Does                          |
|---------------------------------|---------------------------------------|
| python main.py backend          | Start FastAPI on :8000                |
| python main.py frontend         | Start Streamlit on :8501              |
| python main.py all              | Start both (default)                  |
| python main.py weekly --csv ... | Headless weekly analysis              |
| python main.py monthly ...      | Headless monthly PPT                  |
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


Project Structure
-----------------

```
Health_agent/
├── main.py                 CLI entry point
├── backend/
│   └── server.py           FastAPI REST API
├── frontend/
│   └── app.py              Streamlit web UI
├── src/
│   ├── csv_parser.py       CSV/XLSX parsing with aliases
│   ├── weekly_rag_agent.py 5-dim scoring engine
│   ├── monthly_synthesis.py Multi-week aggregation
│   ├── llm_client.py       LLM provider abstraction
│   ├── xlsx_writer.py      Color-coded Excel export
│   ├── ppt_generator.py    7-slide PPT builder
│   ├── chart_generator.py  Matplotlib chart generation
│   ├── delivery.py         Email + Slack delivery
│   └── __init__.py         Utility functions
├── config/
│   └── settings.py         .env configuration loader
├── scripts/
│   ├── cron_weekly.sh      Monday 9 AM cron script
│   └── schedule.py
├── dags/
│   └── health_agent_dag.py Airflow DAG
├── data/
│   ├── sample_projects.csv Sample data (5 projects)
│   └── weekly_outputs/     Generated reports
├── .env                    Configuration
└── requirements.txt        Dependencies
```


Environment Variables (.env)
----------------------------

| Variable           | Default     | Description                     |
|--------------------|-------------|---------------------------------|
| LLM_PROVIDER       | local       | local / groq / openai / huggingface |
| LLM_API_KEY        | (empty)     | API key for LLM provider        |
| OUTPUT_DIR         | data/weekly_outputs | Report output directory  |
| SMTP_HOST          | (optional)  | SMTP server for email delivery  |
| SMTP_USER          | (optional)  | SMTP username                   |
| SMTP_PASSWORD      | (optional)  | SMTP password                   |
| SLACK_WEBHOOK_URL  | (optional)  | Slack webhook for notifications |


Deliverables
------------

- JSON report per project with per-dimension status, score, reasoning bullets
- Color-coded Excel (.xlsx) with Green/Amber/Red cell fills
- 7-slide executive PPT with portfolio snapshot, trajectory, risks, recommendations
- Email or Slack delivery (configurable)


Business Value
--------------

| Before (Manual)          | After (Agent)             |
|--------------------------|---------------------------|
| PMs disturbed weekly     | Auto-analysis runs itself |
| Inconsistent RAG labels  | Standardised 5-dim scoring|
| Late risk detection      | Real-time status alerts   |
| VP spends hours on data  | Ready-made executive PPT  |
| Missing data breaks report| Graceful Amber defaults   |
# project_health_agent
