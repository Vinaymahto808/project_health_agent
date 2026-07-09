import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

from src.csv_parser import ProjectRow
from src.llm_client import LLMClient
from src import strip_markdown_in_dict

try:
    from src.rag_pipeline import VectorStore, build_rag_context
    _HAS_RAG = True
except ImportError:
    _HAS_RAG = False
    VectorStore = None
    build_rag_context = None

STATUS_SCORE = {"GREEN": 100, "AMBER": 70, "RED": 30, "NOT_AVAILABLE": 70}

DIM_WEIGHTS = {
    "schedule_status": 0.25,
    "budget_status": 0.25,
    "milestone_status": 0.20,
    "blocker_status": 0.15,
    "sentiment_status": 0.15,
}

SCORE_RANGES = {"GREEN": (85, 100), "AMBER": (60, 84), "RED": (0, 59)}


def score_to_status(score: float) -> str:
    if score >= 85:
        return "GREEN"
    if score >= 60:
        return "AMBER"
    return "RED"


SYSTEM_PROMPT = """You are an AI Project Management Assistant. Evaluate project health using RAG (Red/Amber/Green).

RULES:
1. SCHEDULE (Weight 25%):
   - Green: On track or <5% delay.
   - Amber: 5% to 15% delay.
   - Red: >15% delay OR critical milestone missed twice.

2. BUDGET (Weight 25%):
   - Green: Burn rate matches completion rate (±10%).
   - Amber: Burn rate 10-20% higher than completion.
   - Red: >20% higher, OR 90%+ spent at <70% work.

3. MILESTONES (Weight 20%):
   - Green: All milestones on track, 0 overdue.
   - Amber: 1-2 milestones overdue or at risk.
   - Red: 3+ milestones overdue, or critical path blocked.

4. BLOCKERS & RISKS (Weight 15%):
   - Green: No blockers or minor with workaround.
   - Amber: Blockers with ETA.
   - Red: Critical blockers NO ETA, or stalled.

5. STAKEHOLDER SENTIMENT (Weight 15%):
   - Green: Score 4-5 | Amber: Score 3 | Red: Score 1-2

HANDLING MISSING DATA:
If a dimension's data is unavailable, set its status to "NOT_AVAILABLE".
It will default to Amber (score 70) in the weighted calculation.

OUTPUT FORMAT: Return valid JSON only. No extra text.
{
  "project_name": "string",
  "overall_status": "RED/AMBER/GREEN",
  "overall_score": 0-100,
  "schedule_status": "RED/AMBER/GREEN/NOT_AVAILABLE",
  "budget_status": "RED/AMBER/GREEN/NOT_AVAILABLE",
  "milestone_status": "RED/AMBER/GREEN/NOT_AVAILABLE",
  "blocker_status": "RED/AMBER/GREEN/NOT_AVAILABLE",
  "sentiment_status": "RED/AMBER/GREEN/NOT_AVAILABLE",
  "reasoning": "3-4 bullet points with specific numbers. Explain why each dimension got its status.",
  "recommendation": "One actionable sentence to improve this status immediately."
}"""


def build_user_prompt(project: ProjectRow) -> str:
    parts = [f"Project Name: {project.project_display}"]

    if project.has_schedule_data:
        parts.append(f"Planned End Date: {project.planned_end_date}")
        parts.append(f"Current Estimated End Date: {project.current_end_date}")
    else:
        parts.append("Schedule Data: NOT AVAILABLE")

    if project.has_budget_data:
        parts.append(f"Total Budget: {project.total_budget}")
        parts.append(f"Budget Spent: {project.budget_spent}")
    else:
        parts.append("Budget Data: NOT AVAILABLE")

    parts.append(f"Percentage Work Completed: {project.pct_work_completed or 'NOT AVAILABLE'}")

    if project.completed_milestones or project.pending_milestones:
        parts.append(f"Completed Milestones: {project.completed_milestones or 'None reported'}")
        parts.append(f"Pending/Overdue Milestones: {project.pending_milestones or 'None reported'}")
    else:
        parts.append("Milestone Data: NOT AVAILABLE")

    if project.has_blockers:
        parts.append(f"Active Blockers: {project.active_blockers}")
    else:
        parts.append("Blocker Data: NOT AVAILABLE")

    if project.has_sentiment:
        parts.append(f"Stakeholder Feedback Score (1-5): {project.stakeholder_score}")
    else:
        parts.append("Stakeholder Sentiment: NOT AVAILABLE")

    parts.append("\nGenerate the JSON output now.")
    return "\n".join(parts)


def _compute_weighted_score(result: dict) -> dict:
    total_score = 0.0
    for dim, weight in DIM_WEIGHTS.items():
        raw = result.get(dim, "NOT_AVAILABLE")
        if isinstance(raw, str):
            upper = raw.upper().strip()
        else:
            upper = "NOT_AVAILABLE"
        score = STATUS_SCORE.get(upper, 70)
        total_score += score * weight

    result["overall_score"] = round(total_score, 1)
    result["overall_status"] = score_to_status(total_score)

    for key in list(DIM_WEIGHTS.keys()) + ["overall_status"]:
        val = result.get(key, "")
        if isinstance(val, str):
            upper = val.upper().strip()
            allowed = {"RED", "AMBER", "GREEN", "NOT_AVAILABLE"}
            if upper in allowed:
                result[key] = upper
    return result


def _fallback_result(project: ProjectRow) -> dict:
    f = {
        "project_name": project.project_display,
        "overall_status": "AMBER",
        "overall_score": 50.0,
        "schedule_status": "AMBER" if project.has_schedule_data else "NOT_AVAILABLE",
        "budget_status": "AMBER" if project.has_budget_data else "NOT_AVAILABLE",
        "milestone_status": "AMBER" if (project.completed_milestones or project.pending_milestones) else "NOT_AVAILABLE",
        "blocker_status": "AMBER" if project.has_blockers else "NOT_AVAILABLE",
        "sentiment_status": "AMBER" if project.has_sentiment else "NOT_AVAILABLE",
        "reasoning": "LLM call failed. Using default assessment: all available dimensions defaulted to Amber.",
        "recommendation": "Retry analysis or switch to a faster/cheaper model.",
    }
    return _compute_weighted_score(f)


def _local_analyze(project: ProjectRow, vector_store: Optional[VectorStore] = None) -> dict:
    from datetime import datetime

    sched = "NOT_AVAILABLE"
    budget = "NOT_AVAILABLE"
    milestone = "NOT_AVAILABLE"
    blocker = "NOT_AVAILABLE"
    sent = "NOT_AVAILABLE"
    reasons = []
    rag_infos = []

    # Schedule: compare planned vs current end date
    if project.has_schedule_data and project.planned_end_date and project.current_end_date:
        try:
            planned = datetime.strptime(project.planned_end_date, "%Y-%m-%d")
            current = datetime.strptime(project.current_end_date, "%Y-%m-%d")
            delay_days = (current - planned).days
            if delay_days <= 0:
                sched = "GREEN"
            elif delay_days <= 7:
                sched = "AMBER"
            else:
                sched = "RED"
            reasons.append(f"Schedule: planned {project.planned_end_date}, estimated {project.current_end_date} ({delay_days}d delay) -> {sched}")
        except (ValueError, TypeError):
            sched = "NOT_AVAILABLE"
    elif hasattr(project, "schedule_health") and project.schedule_health:
        sched = project.schedule_health
        reasons.append(f"Schedule: PM assessment -> {sched}")

    # Budget: burn rate vs completion
    pct_raw = project.pct_work_completed or ""
    pct = None
    if pct_raw:
        pct_str = pct_raw.replace("%", "").strip()
        try:
            pct = float(pct_str)
        except (ValueError, TypeError):
            pct = None
    if project.has_budget_data and pct is not None and project.total_budget:
        spent = float(re.sub(r"[^0-9.-]", "", str(project.budget_spent)))
        total = float(re.sub(r"[^0-9.-]", "", str(project.total_budget)))
        spent_pct = (spent / total) * 100
        diff = spent_pct - pct
        if diff < -10:
            budget = "GREEN"
        elif abs(diff) <= 10:
            budget = "GREEN"
        elif diff <= 20:
            budget = "AMBER"
        else:
            budget = "RED"
        reasons.append(f"Budget: spent {spent_pct:.0f}% ({spent:.0f}/{total:.0f}) vs {pct:.0f}% complete -> {budget}")

    # Milestones: count pending
    if project.pending_milestones:
        raw = project.pending_milestones
        try:
            pending_count = int(float(raw))
        except (ValueError, TypeError):
            pending_count = len([m for m in raw.split(",") if m.strip()])
        if pending_count == 0:
            milestone = "GREEN"
        elif pending_count <= 2:
            milestone = "AMBER"
        else:
            milestone = "RED"
        reasons.append(f"Milestones: {pending_count} pending ({raw}) -> {milestone}")

    # Blockers: keyword analysis
    if project.has_blockers and project.active_blockers:
        bl = project.active_blockers.lower()
        if "critical" in bl or "no eta" in bl or "stalled" in bl:
            blocker = "RED"
        elif "eta" in bl or "delayed" in bl:
            blocker = "AMBER"
        else:
            blocker = "GREEN"
        reasons.append(f"Blockers: {project.active_blockers} -> {blocker}")

    # Sentiment: numeric score
    if project.has_sentiment and project.stakeholder_score is not None:
        score = int(float(project.stakeholder_score))
        if score >= 4:
            sent = "GREEN"
        elif score == 3:
            sent = "AMBER"
        else:
            sent = "RED"
        reasons.append(f"Sentiment: Score {score}/5 -> {sent}")

    # RAG retrieval: find semantically relevant task-level context
    if _HAS_RAG and vector_store is not None:
        try:
            query = project.project_name
            chunks = vector_store.search(query, n_results=10)
            red_chunks = [c for c in chunks if "red" in c["text"].lower() or "critical" in c["text"].lower()]
            if red_chunks:
                rag_text = build_rag_context(red_chunks[:3], max_chars=500)
                rag_infos.append(f"RAG cross-ref: {rag_text}")
            elif chunks:
                rag_text = build_rag_context(chunks[:2], max_chars=300)
                rag_infos.append(f"RAG context: {rag_text}")
        except Exception:
            pass
    reasons.extend(rag_infos)

    dims = {"Schedule": sched, "Budget": budget, "Milestones": milestone, "Blockers": blocker, "Sentiment": sent}
    worst_dim = min(dims, key=lambda d: STATUS_SCORE.get(dims[d], 70))
    worst_score = STATUS_SCORE.get(dims[worst_dim], 70)
    if worst_score == 30:
        rec = f"Critical: {worst_dim} is RED. Immediate executive attention needed."
    elif worst_score <= 70:
        rec = f"Address {worst_dim} issues first to improve overall health."
    else:
        rec = ""

    result = {
        "project_name": project.project_display,
        "schedule_status": sched,
        "budget_status": budget,
        "milestone_status": milestone,
        "blocker_status": blocker,
        "sentiment_status": sent,
        "reasoning": reasons or ["No data available for rule-based assessment."],
        "recommendation": rec,
    }
    result = _compute_weighted_score(result)
    return result


def _llm_analyze(project: ProjectRow, llm: LLMClient, vector_store: Optional[VectorStore] = None) -> dict:
    prompt = build_user_prompt(project)
    if _HAS_RAG and vector_store is not None:
        try:
            chunks = vector_store.search(project.project_name, n_results=5)
            if chunks:
                ctx = build_rag_context(chunks, max_chars=1000)
                prompt += f"\n\nRelevant context from similar projects:\n{ctx}"
        except Exception:
            pass
    try:
        raw = llm.call(SYSTEM_PROMPT, prompt)
    except RuntimeError:
        return _fallback_result(project)

    result = llm.extract_json(raw)
    if result is None:
        return _fallback_result(project)
    if isinstance(result, list):
        result = result[0]
    result["project_name"] = project.project_display
    result = _compute_weighted_score(result)
    result = strip_markdown_in_dict(result)
    return result


def run_weekly_analysis(project: ProjectRow, llm: Optional[LLMClient] = None,
                        vector_store: Optional[VectorStore] = None) -> dict:
    if llm is None:
        llm = LLMClient()
    if llm.provider == "local":
        return _local_analyze(project, vector_store)
    return _llm_analyze(project, llm, vector_store)


def run_batch_analysis(projects: list[ProjectRow], llm: Optional[LLMClient] = None,
                       vector_store: Optional[VectorStore] = None) -> list[dict]:
    if llm is None:
        llm = LLMClient()

    if llm.provider == "local":
        return [_local_analyze(p, vector_store) for p in projects]

    n = len(projects)
    with ThreadPoolExecutor(max_workers=n) as pool:
        futures = {pool.submit(_llm_analyze, p, llm, vector_store): i for i, p in enumerate(projects)}
        results = [None] * n
        for future in as_completed(futures):
            idx = futures[future]
            results[idx] = future.result()
    return results
