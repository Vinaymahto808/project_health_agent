Subject: Assignment Submission: Project Health Reporting Agent - Vinay Kumar

Hi Muskan,

Thank you for the opportunity. Please find my completed assignment submission below.

I have built the complete Project Health Reporting Agent system addressing all three phases. The solution is available at: https://github.com/vinaykumar/Health_agent

Additional links:
- GitHub Repository: https://github.com/vinaykumar/Health_agent
- README with design decisions and setup instructions: https://github.com/vinaykumar/Health_agent/blob/main/README.md
- Demo Video: [Insert Loom/YouTube link here]


Phase 1: RAG Methodology

The framework evaluates project health across 5 weighted dimensions:

- Schedule (25%): Compares planned end date vs current end date. Less than 5% delay is Green, 1-7 days is Amber, 8+ days is Red.
- Budget (25%): Compares spend percentage vs completion percentage. Within 5% is Green, 5-10% overspend is Amber, over 10% is Red.
- Milestones (20%): Based on count of pending milestones. 0 is Green, 1-2 is Amber, 3+ is Red.
- Blockers (15%): Checks for open blockers. None is Green, has ETA is Amber, critical or no ETA is Red.
- Stakeholder Sentiment (15%): Numeric scale. 4-5 is Green, 3 is Amber, 1-2 is Red.

Missing data defaults safely to Amber (score 70/100) to avoid false positives. Each dimension scores 0-100, and the weighted average determines overall RAG.


Phase 2: AI Agent

The Python-based agent:
- Reads project plans from CSV or Excel (supports 3 input formats)
- Calculates RAG status with plain-English reasoning explaining why each project is scored as it is
- Handles incomplete data gracefully by defaulting to Amber
- Can run via CLI, web UI (Streamlit), or REST API (FastAPI)
- Bonus: Supports weekly scheduling via Cron, built-in scheduler, and Airflow

The local rule engine requires zero API keys. An optional LLM layer (Groq, OpenAI, HuggingFace) can enhance reasoning quality.


Phase 3: Monthly Synthesis

The agent automatically aggregates weekly reports to generate a 7-slide executive PPT including:
- Portfolio Health Snapshot with RAG distribution
- 4-Week RAG Trend trajectory chart
- Budget and Schedule Risk Heatmap
- Top 3 Emerging Risks across projects
- Executive Recommendations
- Best Performer Spotlight
- Next Month Forecast

The presentation is VP and client-ready with minimal edits.


Sample Results (5 test projects):
- Zycus-Procure-1: 74/100 - AMBER (schedule delay, pending milestones)
- Zycus-Spend-1: 40/100 - RED (14d delay, budget overrun, critical blocker)
- Zycus-Contract-1: 89.5/100 - GREEN (on track)
- Zycus-Supplier-1: 53.5/100 - RED (delay, stalled on external data)
- Zycus-Analytics-1: 58/100 - RED (delay, data pipeline issues)


Deliverables included:
1. One-page RAG methodology doc
2. Complete Python source code
3. Sample weekly output reports
4. Automated PPT generation script
5. Comprehensive README with design decisions and setup instructions

I am available to walk through the solution in a quick call if needed.

Regards,

Vinay Kumar
[Your Phone Number]
[Your Email Address]
