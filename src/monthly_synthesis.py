import json
import os
from typing import Optional

from src.llm_client import LLMClient
from src import strip_markdown_in_dict


def _summarize(weekly_results: list[dict]) -> str:
    """Condense multi-week project data into a compact summary for the LLM."""
    projects: dict[str, list[dict]] = {}
    for r in weekly_results:
        name = r.get("project_name", "Unknown")
        projects.setdefault(name, []).append({
            "w": r.get("overall_status", "?")[0],
            "sched": r.get("schedule_status", "?")[0],
            "budg": r.get("budget_status", "?")[0],
            "blk": r.get("blocker_status", "?")[0],
            "sent": r.get("sentiment_status", "?")[0],
        })

    lines = [f"Month: {len(weekly_results)} total entries across {len(projects)} projects"]
    for pname, entries in projects.items():
        status_str = " ".join(f"W{i+1}={e['w']}" for i, e in enumerate(entries))
        sched_str = " ".join(f"W{i+1}={e['sched']}" for i, e in enumerate(entries))
        budg_str = " ".join(f"W{i+1}={e['budg']}" for i, e in enumerate(entries))
        blk_str = " ".join(f"W{i+1}={e['blk']}" for i, e in enumerate(entries))
        sent_str = " ".join(f"W{i+1}={e['sent']}" for i, e in enumerate(entries))
        lines.append(f"\n{pname}")
        lines.append(f"  Overall: {status_str}")
        lines.append(f"  Sched:   {sched_str}  Budget:  {budg_str}")
        lines.append(f"  Blocker: {blk_str}  Sent:    {sent_str}")
    return "\n".join(lines)


SYSTEM_PROMPT = """You are a Senior Strategic Advisor for Zycus. Analyze weekly RAG data and produce 7 executive slides.

RULES:
1. Find trends, don't summarize per-project.
2. Flag projects that deteriorated (Green->Amber/Red). These are 'Future Watchouts'.
3. Explain WHY (e.g., 'Delays across projects share a vendor API bottleneck').
4. Give data-backed strategic recommendations.

OUTPUT: Valid JSON array of exactly 7 objects:
{'slide_number': int, 'title': 'string', 'content': 'string with \\n for line breaks', 'visual_suggestion': 'string'}
No markdown fences, no extra text."""


def build_user_prompt(weekly_results: list[dict], month_label: str) -> str:
    summary = _summarize(weekly_results)
    return f"""Month: {month_label}

{summary}

Generate 7 slides:
1. Title
2. Portfolio Health Snapshot (current RAG distribution)
3. 4-Week RAG Trajectory (improving vs. deteriorating)
4. Budget vs. Schedule Heatmap (high burn + low progress outliers)
5. Top 3 Emerging Cross-Project Risks
6. Executive Recommendations
7. Q&A / Next Steps

Return JSON array."""


def _local_synthesize_slides(weekly_results: list[dict], month_label: str) -> list[dict]:
    """Pure Python slide builder — no LLM needed."""
    counts = {"GREEN": 0, "AMBER": 0, "RED": 0}
    dims = {"schedule": 0, "budget": 0, "milestone": 0, "blocker": 0, "sentiment": 0}
    names = set()

    for r in weekly_results:
        status = r.get("overall_status", "AMBER")
        counts[status] = counts.get(status, 0) + 1
        names.add(r.get("project_name", "?"))
        for d in dims:
            s = r.get(f"{d}_status", "")
            if s == "RED":
                dims[d] += 1

    total = len(weekly_results) or 1
    pct = {k: round(v / total * 100) for k, v in counts.items()}

    red_projects = [r for r in weekly_results if r.get("overall_status") == "RED"]
    red_names = [r.get("project_name", "?") for r in red_projects]
    worst_dim = max(dims, key=dims.get)

    return [
        {"slide_number": 1, "title": "Project Health Dashboard", "content": month_label, "visual_suggestion": "Title slide with date"},
        {"slide_number": 2, "title": "Portfolio Health Snapshot",
         "content": f"GREEN: {counts['GREEN']} ({pct['GREEN']}%) | AMBER: {counts['AMBER']} ({pct['AMBER']}%) | RED: {counts['RED']} ({pct['RED']}%)\n\n"
                    f"{total} projects analyzed across {len(names)} portfolios.",
         "visual_suggestion": "RAG pie chart"},
        {"slide_number": 3, "title": "RAG Trajectory — Key Movements",
         "content": f"Projects in RED: {', '.join(red_names) if red_names else 'None'}\n\n"
                    f"Most pressured dimension: {worst_dim.upper()} ({dims[worst_dim]} projects Red)\n\n"
                    "Recommended focus: Schedule and Milestone recovery.",
         "visual_suggestion": "Trajectory line chart"},
        {"slide_number": 4, "title": "Budget vs. Schedule Heatmap",
         "content": f"Budget Red flags: {dims['budget']} projects\n"
                    f"Schedule Red flags: {dims['schedule']} projects\n"
                    f"Blockers Red flags: {dims['blocker']} projects\n\n"
                    "Watch for projects with simultaneous Schedule + Budget pressure.",
         "visual_suggestion": "2x2 heatmap grid"},
        {"slide_number": 5, "title": "Top 3 Emerging Cross-Project Risks",
         "content": f"1. {worst_dim.title()} delays affecting {dims[worst_dim]}/{total} projects\n"
                    f"2. Blocker accumulation: {dims['blocker']} projects report active blockers\n"
                    f"3. Sentiment decline: {dims['sentiment']} projects show negative sentiment\n\n"
                    "These patterns suggest systemic issues, not isolated incidents.",
         "visual_suggestion": "Risk severity matrix"},
        {"slide_number": 6, "title": "Executive Recommendations",
         "content": f"1. Escalate {len(red_projects)} RED projects to weekly executive review\n"
                    f"2. Launch root-cause analysis for {worst_dim} failures\n"
                    f"3. Reallocate resources to unblock critical path items\n"
                    f"4. Schedule leadership pulse check for declining sentiment",
         "visual_suggestion": "Priority action items list"},
        {"slide_number": 7, "title": "Q&A / Next Steps",
         "content": "• Review RED project recovery plans this week\n"
                    "• Validate AMBER projects have 7-day recovery plans\n"
                    f"• Next review: Monthly synthesis for {(int(month_label.split()[1]) if month_label.split()[0].isdigit() else 2026) + 1 if month_label.split()[0].isdigit() else 'next'}",
         "visual_suggestion": "Calendar / roadmap view"},
    ]


def run_synthesis(weekly_results: list[dict], month_label: str = "", llm: Optional[LLMClient] = None) -> list[dict]:
    if llm is None:
        llm = LLMClient()

    if os.getenv("LLM_PROVIDER", "local") == "local":
        return _local_synthesize_slides(weekly_results, month_label or "")

    raw = llm.call(SYSTEM_PROMPT, build_user_prompt(weekly_results, month_label))
    result = llm.extract_json(raw)
    if result is None:
        return _local_synthesize_slides(weekly_results, month_label or "")
    if isinstance(result, dict):
        if "slides" in result:
            result = result["slides"]
        else:
            result = [result]
    if isinstance(result, list):
        result = [strip_markdown_in_dict(s) if isinstance(s, dict) else s for s in result]
    return result
