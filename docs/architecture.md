Architecture Guide — Step by Step
==================================

This document explains the complete architecture of the Project Health Reporting
Agent, from file upload to report delivery.


1. Overview
-----------

The system is a client-server web application that:

  - Reads project plans (CSV / XLSX) through a Streamlit frontend or CLI
  - Analyzes 5 dimensions: Schedule, Budget, Milestones, Blockers, Sentiment
  - Assigns weighted Red/Amber/Green status scores (0-100)
  - Generates color-coded Excel reports + executive PPT summaries
  - Delivers via Email or Slack (optional)

Architecture layers:

  Layer            Tech              Port      Role
  --------------   ---------------   ----      -------------------------------
  Frontend         Streamlit         8501      Web UI, charts, file upload
  Backend API      FastAPI           8000      REST endpoints, analysis
  Core Domain      Pure Python       --        Parsing, scoring, generation
  Delivery         smtplib/requests  --        Email + Slack notifications
  Scheduling       Cron / Airflow    --        Automated weekly runs


2. Step-by-Step Flow
--------------------

  Step 1:  User uploads CSV/XLSX via Streamlit (or CLI)
  Step 2:  Frontend sends file bytes to backend /analyze endpoint
  Step 3:  Backend saves to temp file, calls parse_projects()
  Step 4:  csv_parser.py detects format (summary vs MS Project vs XLSX)
  Step 5:  Parsed ProjectRow objects passed to run_batch_analysis()
  Step 6:  weekly_rag_agent.py scores each project on 5 dimensions
  Step 7:  Weighted score computed, status determined (GREEN/AMBER/RED)
  Step 8:  Results saved as JSON, returned to frontend
  Step 9:  User can download Excel (openpyxl) or PPT (python-pptx)
  Step 10: Optional delivery via Email (SMTP) or Slack (webhook)


3. Layer Details
----------------


3.1 Entry Point — main.py
--------------------------

  File: main.py

  Single CLI entry point for all modes:

    python main.py backend       # FastAPI on :8000
    python main.py frontend      # Streamlit on :8501
    python main.py all           # Both (default)
    python main.py weekly --csv  # Headless batch analysis
    python main.py monthly       # Generate monthly PPT
    python main.py run           # Weekly + monthly combined

  Uses argparse for CLI parsing and subprocess for running backend/frontend
  concurrently in 'all' mode.


3.2 Frontend — frontend/app.py
-------------------------------

  File: frontend/app.py

  Streamlit single-page app with:

  - Hero header with gradient background + stat cards
  - File uploader: accept_multiple_files=True (CSV + XLSX)
  - combine_files() merges multiple uploads into one combined CSV buffer
  - session_state stores file_bytes/file_name across reruns (avoids 400 errors)
  - "Run Analysis" button calls POST /analyze via requests
  - Results displayed in 3 tabs:
      Tab 1: Dashboard — pie chart + heatmap
      Tab 2: Project Details — color-filled status table
      Tab 3: Reasoning — emoji + score bars + recommendations
  - Download buttons for Excel (.xlsx) and PPT (.pptx)

  API helpers:

    api_analyze(file_bytes, filename)  -> POST /analyze
    api_excel(file_bytes, filename)    -> POST /excel
    api_monthly(file_bytes, filename)  -> POST /monthly


3.3 Backend API — backend/server.py
------------------------------------

  File: backend/server.py

  FastAPI application with CORS enabled. Endpoints:

    GET  /health                     -> {"status": "ok", "provider": "local"}
    POST /analyze                    -> Upload file, parse, score, return JSON
    POST /excel                      -> Upload file, parse, score, return .xlsx
    POST /monthly                    -> Upload file, parse, score, return .pptx
    GET  /results                    -> List recent weekly_*.json files
    GET  /results/{filename}         -> Retrieve saved JSON results

  Each POST endpoint:
    1. Saves uploaded file to temp
    2. Calls parse_projects(tmp_path)
    3. Calls run_batch_analysis(projects)
    4. Returns result (JSON / Excel bytes / PPT bytes)
    5. Cleans up temp file in finally block


3.4 CSV Parser — src/csv_parser.py
-----------------------------------

  File: src/csv_parser.py

  Handles 3 input formats:

  A. Summary CSV (standard)
     Columns mapped via aliases dict, e.g.:
       Project Name -> project_name
       Start Date   -> planned_start_date
       % Complete   -> pct_work_completed
     Uses _normalize_columns() to map any known alias to canonical name.

  B. MS Project CSV Export
     Detected by _detect_msproject_csv() via column name patterns.
     Parsed by _parse_msproject_csv():
       - Extracts task-level rows
       - Counts milestones by filtering Status column
       - Reads Schedule Health (Red/Yellow/Green -> RED/AMBER/GREEN)
       - Computes Pct Complete average
       - Builds a single ProjectRow per project with schedule_health attr

  C. Excel XLSX (Summary sheet)
     Reads key-value pairs from "Summary" sheet header.
     Falls back to first sheet if no "Summary" sheet.

  Core data structure:

    class ProjectRow:
        project_name: str
        planned_start_date, planned_end_date: Optional[datetime]
        current_start_date, current_end_date: Optional[datetime]
        total_budget: float (default 0)
        budget_spent: float (default 0)
        pct_work_completed: float (default 0)
        active_blockers: int (default 0)
        stakeholder_score: float (default 0)
        pending_milestones: int (default 0)
        + extra attributes stored dynamically (e.g. schedule_health)


3.5 Scoring Engine — src/weekly_rag_agent.py
---------------------------------------------

  File: src/weekly_rag_agent.py

  Two paths:

  A. Local Rule Engine (_local_analyze) — default, no API key needed
     Five dimension sub-scores computed in pure Python:

       1. Schedule (25%)
          - If current_end_date and planned_end_date: diff days -> threshold
          - Else if schedule_health attr: use PM assessment
          - Else: NOT_AVAILABLE (defaults to 70)

       2. Budget (25%)
          - If total_budget > 0: calculate burn ratio %
          - Compare budget_spent vs pct_work_completed
          - Else: NOT_AVAILABLE

       3. Milestones (20%)
          - Based on pending_milestones count
          - 0 -> GREEN, 1-2 -> AMBER, 3+ -> RED

       4. Blockers (15%)
          - Based on active_blockers count + presence of blocker text

       5. Sentiment (15%)
          - Based on stakeholder_score value

     Weighted overall score:
       score = sum(dimension_score * weight for each dimension)
       Missing dimensions default to 70 (Amber).

     Status mapping:
       GREEN  = score 85-100
       AMBER  = score 60-84
       RED    = score 0-59

  B. LLM Provider (optional)
     Uses LLMClient (src/llm_client.py) with retry + JSON repair.
     Supports groq, openai, huggingface backends.
     Parallel execution via ThreadPoolExecutor.
     Falls back to _fallback_result() if all retries fail.


3.6 LLM Client — src/llm_client.py
-----------------------------------

  File: src/llm_client.py

  Provider abstraction with retry logic:

    Provider      API Key Required    Default Model
    ----------    ----------------    ----------------------------
    local         No (rule engine)    N/A
    groq          Yes                 llama-3.3-70b-versatile
    openai        Yes                 gpt-4o-mini
    huggingface   Yes                 HuggingFaceH4/zephyr-7b-beta

  - Exponential backoff retry (3 attempts)
  - JSON response extraction with regex repair
  - Configurable via .env: LLM_PROVIDER, LLM_API_KEY, LLM_MODEL


3.7 Excel Export — src/xlsx_writer.py
--------------------------------------

  File: src/xlsx_writer.py

  Generates 3-sheet Excel workbook using openpyxl:

    Sheet 1: RAG Summary
      - Color-coded table (GREEN/AMBER/RED fills)
      - Columns: Project, Overall, Schedule, Budget, Milestones,
                 Blockers, Sentiment, Recommendation

    Sheet 2: Reasoning
      - Per-project reasoning bullets

    Sheet 3: Probability & Distribution  (new)
      - Overall Status Distribution table + Pie chart
      - Per-Dimension Status Distribution table + Grouped Bar chart
        (bars colored: green #2ecc71, amber #f1c40f, red #e74c3c, grey #95a5a6)
      - Score Distribution table (GREEN 85-100 / AMBER 60-84 / RED 0-59 buckets)
      - All probabilities shown as percentages (%)


3.8 PPT Generator — src/ppt_generator.py
-----------------------------------------

  File: src/ppt_generator.py

  Builds a 7-slide executive presentation using python-pptx:

    Slide 1: Cover — title, month, date
    Slide 2: Portfolio Snapshot — RAG pie chart
    Slide 3: Trajectory — status trend over weeks
    Slide 4: Key Insights — top risks and highlights
    Slide 5: Project Deep-Dive — per-project status table
    Slide 6: Top Recommendations — priority actions
    Slide 7: Appendix — raw data table


3.9 Monthly Synthesis — src/monthly_synthesis.py
-------------------------------------------------

  File: src/monthly_synthesis.py

  Aggregates multiple weekly_*.json files into a monthly summary.
  Contains _local_synthesize_slides() fallback for LLM_PROVIDER=local mode.
  Produces slide content dicts consumed by ppt_generator.


3.10 Chart Generator — src/chart_generator.py
----------------------------------------------

  File: src/chart_generator.py

  Matplotlib-based chart generation:

    chart_rag_pie(counts, path)   -> RAG distribution pie chart
    chart_trajectory(weeks, data, path) -> multi-week status trajectory


3.11 Delivery — src/delivery.py
--------------------------------

  File: src/delivery.py

  send_email(smtp_host, smtp_port, user, password, to, subject, body, attachment)
    - SMTP-based email with optional attachment
    - Configurable via .env: SMTP_HOST, SMTP_USER, SMTP_PASSWORD

  send_slack(webhook_url, message)
    - Slack webhook integration
    - Configurable via .env: SLACK_WEBHOOK_URL

  deliver_report(results, output_paths) -> sends combined report


3.12 Configuration — config/settings.py
----------------------------------------

  File: config/settings.py

  Loads .env with python-dotenv. Key settings:

    LLM_PROVIDER      = "local" (default) | "groq" | "openai" | "huggingface"
    LLM_API_KEY       = ""                (no key needed for local mode)
    LLM_MODEL         = provider default
    OUTPUT_DIR        = data/weekly_outputs
    PROJECTS_CSV      = data/sample_projects.csv
    SMTP_*            = email delivery settings
    SLACK_WEBHOOK_URL = Slack integration


3.13 Scheduling — scripts/ + dags/
-----------------------------------

  File: scripts/cron_weekly.sh
  File: dags/health_agent_dag.py

  Cron script runs Monday 9 AM:
    - Weekly analysis -> JSON
    - Monthly PPT generation
    - Email/Slack delivery

  Airflow DAG provides enterprise scheduling alternative.


4. Data Flow (Detailed)
-----------------------

  User upload (CSV/XLSX)
       |
       v
  [Streamlit] combine_files() -> BytesIO merged CSV
       |
       v  POST /analyze  (multipart/form-data)
  [FastAPI] tempfile -> parse_projects()
       |
       v
  [csv_parser.py] _detect_* -> _normalize_columns -> ProjectRow[]
       |
       v
  [weekly_rag_agent.py] _local_analyze() for each project
       |  - schedule score (25%)
       |  - budget score   (25%)
       |  - milestone score(20%)
       |  - blocker score  (15%)
       |  - sentiment score(15%)
       |  => weighted total (0-100)
       |  => overall_status (GREEN/AMBER/RED)
       |
       v
  JSON results saved to data/weekly_outputs/weekly_TIMESTAMP.json
       |
       v
  Returned to Streamlit -> display charts + tables
       |
       v
  User clicks "Download Excel" -> POST /excel -> openpyxl write
  User clicks "Download PPT"  -> POST /monthly -> ppt generator


5. Key Design Decisions
-----------------------

  Decision                          Rationale
  --------------------------------  ------------------------------------------
  LLM_PROVIDER=local default        Zero config, no API key required
  Weighted scoring (0-100)          Fine-grained health measurement
  NOT_AVAILABLE -> Amber (70)       Never crashes on missing data
  ThreadPoolExecutor for LLM        Parallel requests to external APIs
  session_state file_bytes          Avoids Streamlit widget 400 errors
  3-sheet Excel with charts         Self-contained reporting
  CORS allow all origins            Simpler dev setup, Docker-friendly
  CLI + API + Frontend              Three access modes for different users
  Architecture: /, backend/,        Clean separation of concerns
  frontend/, src/


6. File Map
-----------

  File                                Role
  ----------------------------------  ------------------------------------
  main.py                             CLI entry point
  backend/server.py                   FastAPI REST API
  frontend/app.py                     Streamlit web UI
  src/csv_parser.py                   CSV/XLSX parsing (3 formats)
  src/weekly_rag_agent.py             5-dim scoring engine
  src/monthly_synthesis.py            Multi-week aggregation -> slides
  src/llm_client.py                   LLM provider abstraction
  src/xlsx_writer.py                  Color-coded Excel + charts
  src/ppt_generator.py                7-slide PPT builder
  src/chart_generator.py              Matplotlib chart generation
  src/delivery.py                     Email + Slack delivery
  src/__init__.py                     strip_markdown utility
  config/settings.py                  .env configuration loader
  scripts/cron_weekly.sh              Monday 9 AM cron script
  scripts/schedule.py                 Schedule utilities
  dags/health_agent_dag.py            Airflow DAG
  data/sample_projects.csv            Sample data (5 projects)
  data/Project _PlanB.csv             Sample MS Project CSV export
  data/weekly_outputs/                Generated reports
